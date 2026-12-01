from django.db.models import F, OuterRef, Prefetch, Q, Subquery

from core.access import require_applicant, visible_requests
from core.models import (
    Allocation,
    AnnualLimit,
    RequestAction,
    RequestEvent,
    RequestItem,
    RequestKind,
    RequestStatus,
    Resource,
    ResourceOperation,
    Tariff,
)


def department_resources(actor, year):
    require_applicant(actor)
    allocations = {
        row.resource_id: row
        for row in Allocation.objects.filter(
            department_id=actor.department_id
        ).select_related("state_import")
    }
    annual_limits = {
        row.resource_id: row
        for row in AnnualLimit.objects.filter(
            department_id=actor.department_id, year=year
        )
    }
    resources = Resource.objects.filter(
        pk__in=allocations.keys() | annual_limits.keys()
    )
    return [
        {
            "resource": resource,
            "allocation": allocations.get(resource.pk),
            "annual": annual_limits.get(resource.pk),
            "balance": getattr(resource, "balance", None)
            if resource.check_free_balance
            else None,
        }
        for resource in resources.select_related("category", "balance__state_import")
    ]


def catalog_tariffs(actor):
    require_applicant(actor)
    return Tariff.objects.filter(resource__is_active=True).select_related(
        "resource__category",
    )


def _current_items():
    return RequestItem.objects.filter(
        submission_version=F("request__version"),
    ).select_related("category")


def with_current_items(requests):
    items = _current_items().prefetch_related("components__resource")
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


def dashboard_requests(actor, year, *, future):
    entries = visible_requests(actor).filter(year=year, kind__in=RequestKind.values)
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
    require_applicant(actor)
    last_operation = ResourceOperation.objects.filter(
        component__item__request__department_id=actor.department_id,
        component__resource_id=OuterRef("resource_id"),
    ).order_by("-occurred_at", "-pk")
    return list(
        Allocation.objects.filter(department_id=actor.department_id)
        .select_related("resource__category", "state_import")
        .annotate(last_operation_at=Subquery(last_operation.values("occurred_at")[:1]))
        .filter(
            Q(state_import__snapshot_at__year=year) | Q(last_operation_at__year=year)
        )
    )
