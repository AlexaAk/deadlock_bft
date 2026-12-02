from django.core.exceptions import PermissionDenied
from django.db.models import Exists, F, OuterRef, Prefetch, Q, Subquery

from core.access import (
    APPLICANT,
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
    if is_administrator(actor):
        if department is not None:
            return _department_resources(department, year)
        return [
            row
            for department in Department.objects.all()
            for row in _department_resources(department, year)
        ]
    applicant, dit = has_role(actor, APPLICANT), has_role(actor, DIT)
    if not (applicant or dit):
        raise PermissionDenied
    own_department = applicant and (
        department is None or department.pk == actor.department_id
    )
    result = _department_resources(actor.department, year) if own_department else []
    if not dit:
        return result
    assigned = workflow_visible_requests(actor).filter(
        Q(reviewer_id=actor.pk) | Q(executor_id=actor.pk),
        year=year,
    )
    if applicant:
        assigned = assigned.exclude(department_id=actor.department_id)
    if department is not None:
        assigned = assigned.filter(department=department)
    pairs = (
        RequestComponent.objects.filter(
            item__request__in=assigned,
            item__submission_version=F("item__request__version"),
        )
        .order_by()
        .values_list("item__request__department_id", "resource_id")
        .distinct()
    )
    by_department = {}
    for department_id, resource_id in pairs:
        by_department.setdefault(department_id, set()).add(resource_id)
    for assigned_department in Department.objects.filter(pk__in=by_department):
        result.extend(
            _department_resources(
                assigned_department, year, by_department[assigned_department.pk]
            )
        )
    if department is not None:
        visible_ids = {row["resource"].pk for row in result}
        allocations = department.allocations.filter(quantity__gt=0).exclude(
            resource_id__in=visible_ids
        )
        result.extend(
            {
                "resource": allocation.resource,
                "department": department,
                "allocation": allocation,
                "restricted": True,
            }
            for allocation in allocations.select_related(
                "resource__category", "state_import"
            )
        )
    return result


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
