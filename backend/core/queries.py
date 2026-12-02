from django.core.exceptions import PermissionDenied
from django.db.models import Exists, F, OuterRef, Prefetch, Q, Subquery

from core.access import (
    APPLICANT,
    DEPARTMENT_MANAGER,
    corporate_access,
    DIT,
    has_role,
    is_administrator,
    workflow_visible_requests,
)
from core.models import (
    Allocation,
    AnnualLimit,
    Department,
    RequestAction,
    RequestComponent,
    RequestEvent,
    RequestItem,
    RequestKind,
    RequestStatus,
    Resource,
    ResourceOperation,
)


def department_resources(actor, year, department=None):
    if corporate_access(actor):
        teams = Department.objects.filter(pk=department.pk) if department else Department.objects.all()
    elif has_role(actor, APPLICANT) or has_role(actor, DEPARTMENT_MANAGER):
        if department and department.pk != actor.department_id:
            raise PermissionDenied
        teams = Department.objects.filter(pk=actor.department_id)
    else:
        raise PermissionDenied
    return [row for team in teams for row in _department_resources(team, year)]


def _department_resources(department, year, resource_ids=None):
    allocations = Allocation.objects.filter(department=department)
    annual_limits = AnnualLimit.objects.filter(department=department, year=year)
    if resource_ids is not None:
        allocations = allocations.filter(resource_id__in=resource_ids)
        annual_limits = annual_limits.filter(resource_id__in=resource_ids)
    allocations = {
        row.resource_id: row for row in allocations.select_related("state_import")
    }
    annual_limits = {row.resource_id: row for row in annual_limits}
    # A known zero is useful to resource validation, but is not ownership.
    # Assigned request components restrict access; they do not prove allocation.
    supported_ids = {
        key for key, row in allocations.items() if row.quantity > 0
    } | {key for key, row in annual_limits.items() if row.approved_qty > 0}
    resources = Resource.objects.filter(pk__in=supported_ids)
    return [
        {
            "resource": resource,
            "department": department,
            "allocation": allocations.get(resource.pk),
            "annual": annual_limits.get(resource.pk),
            "balance": getattr(resource, "balance", None)
            if resource.check_free_balance
            else None,
        }
        for resource in resources.select_related("category", "balance__state_import")
    ]


def _current_items():
    return RequestItem.objects.filter(
        submission_version=F("request__version"),
    ).select_related("category")


def with_current_items(requests):
    items = (
        _current_items()
        .select_related("virtual_machine")
        .prefetch_related("components__resource__parent", "recipients")
    )
    return requests.prefetch_related(
        Prefetch("items", queryset=items, to_attr="current_items"),
    )


def request_list_rows(entries):
    entries = entries.select_related("department").prefetch_related(
        Prefetch("items", queryset=_current_items(), to_attr="current_items"),
    )
    return [
        {
            "entry": entry,
            "categories": tuple(
                {
                    item.category_id: item.category for item in entry.current_items
                }.values()
            ),
            "status_label": entry.get_status_display()
            if entry.status in RequestStatus.values
            else "—",
        }
        for entry in entries
    ]


def dashboard_requests(entries, year, *, future):
    entries = entries.filter(year=year, kind__in=RequestKind.values)
    return entries.filter(kind=RequestKind.ANNUAL) if future else entries


def submitted_for_summary(entries):
    latest = (
        RequestEvent.objects.filter(
            request_id=OuterRef("pk"),
            action=RequestAction.SUBMITTED,
        )
        .order_by("-pk")
        .values("after_data")[:1]
    )
    return (
        entries.exclude(
            status__in=(
                RequestStatus.DRAFT,
                RequestStatus.REJECTED,
                RequestStatus.CANCELLED,
            ),
        )
        .annotate(submission=Subquery(latest))
        .prefetch_related(
            Prefetch(
                "events",
                queryset=RequestEvent.objects.filter(
                    action=RequestAction.PRICE_ESTIMATED,
                ).order_by("pk"),
                to_attr="price_revisions",
            ),
        )
    )


def dashboard_allocations(actor, year):
    administrator = is_administrator(actor)
    applicant, dit = has_role(actor, APPLICANT), has_role(actor, DIT)
    if not (applicant or dit):
        return []
    scope = workflow_visible_requests(actor)
    access = Q()
    if not administrator:
        access = Q(department_id=actor.department_id) if applicant else Q(pk__in=())
    if dit and not administrator:
        assigned = scope.filter(
            Q(reviewer_id=actor.pk) | Q(executor_id=actor.pk),
            year=year,
        )
        access |= Q(
            Exists(
                RequestComponent.objects.filter(
                    item__request__in=assigned,
                    item__request__department_id=OuterRef("department_id"),
                    item__submission_version=F("item__request__version"),
                    resource_id=OuterRef("resource_id"),
                )
            )
        )
    last_operation = ResourceOperation.objects.filter(
        component__item__request__in=scope
    )
    return list(
        _allocations_with_provenance(
            Allocation.objects.filter(access), last_operation
        ).filter(
            Q(state_import__snapshot_at__year=year) | Q(last_operation_at__year=year)
        )
    )


def company_dashboard_allocations(as_of):
    """У текущего выделения может быть прошлогодняя дата основания."""
    return list(
        _allocations_with_provenance(
            Allocation.objects.filter(
                Q(state_import__isnull=True) | Q(state_import__snapshot_at__lte=as_of)
            ),
            ResourceOperation.objects.filter(occurred_at__lte=as_of),
        ).filter(Q(state_import__isnull=False) | Q(last_operation_at__isnull=False))
    )


def _allocations_with_provenance(allocations, operations):
    last_operation = operations.filter(
        component__item__request__department_id=OuterRef("department_id"),
        component__resource_id=OuterRef("resource_id"),
    ).order_by("-occurred_at", "-pk")
    return allocations.select_related(
        "department", "resource__category", "state_import"
    ).annotate(last_operation_at=Subquery(last_operation.values("occurred_at")[:1]))
