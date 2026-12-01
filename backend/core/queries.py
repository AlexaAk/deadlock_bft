from django.db.models import F, OuterRef, Prefetch, Subquery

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


def with_current_items(requests):
    items = RequestItem.objects.filter(submission_version=F("request__version"))
    items = items.select_related("category").prefetch_related("components__resource")
    return requests.prefetch_related(
        Prefetch("items", queryset=items, to_attr="current_items"),
    )


def submitted_for_summary(actor, year):
    latest = (
        RequestEvent.objects.filter(
            request_id=OuterRef("pk"),
            action=RequestAction.SUBMITTED,
        )
        .order_by("-pk")
        .values("after_data")[:1]
    )
    return (
        visible_requests(actor)
        .exclude(status__in=(RequestStatus.REJECTED, RequestStatus.CANCELLED))
        .annotate(submission=Subquery(latest))
        .filter(submission__year=year)
        .exclude(submission__kind=RequestKind.RELEASE)
    )
