from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from core.access import require_applicant
from core.models import (
    Request,
    RequestAction,
    RequestComponent,
    RequestEvent,
    RequestItem,
    RequestKind,
    RequestStatus,
    Resource,
)
from core.services.estimates import estimate_component


class DraftConflict(Exception):
    pass


class InvalidRelease(Exception):
    def __init__(self, row_index, message):
        self.row_index = row_index
        super().__init__(message)


class UnavailableResource(Exception):
    def __init__(self, row_index):
        self.row_index = row_index
        super().__init__("Ресурс больше недоступен для заявки.")


def target_year(kind):
    return timezone.localdate().year + (kind == RequestKind.ANNUAL)


@transaction.atomic
def save_request(actor, data, rows, entry=None):
    require_applicant(actor)
    submitted = data["action"] == "submit"
    existing = entry is not None
    before = {"status": RequestStatus.DRAFT, "version": 0}
    rework = False
    excluded = []
    if existing:
        entry = Request.objects.select_for_update().get(pk=entry.pk)
        if entry.author_id != actor.pk or entry.department_id != actor.department_id:
            raise PermissionDenied
        if entry.year < target_year(RequestKind.OPERATIONAL):
            raise DraftConflict
        latest = entry.events.order_by("-pk").first()
        rework = entry.status == RequestStatus.REWORK and submitted
        if (entry.status != RequestStatus.DRAFT and not rework) or latest is None:
            raise DraftConflict
        if latest.pk != data["revision"]:
            raise DraftConflict
        if rework:
            if entry.kind != data["kind"] or entry.year != data["year"]:
                raise DraftConflict
            previous = (
                entry.events.filter(action=RequestAction.SUBMITTED)
                .order_by("-pk")
                .first()
            )
            if previous is None:
                raise DraftConflict
            before = {**previous.after_data, "status": RequestStatus.REWORK}
            new_resources = {row["resource"].pk for row in rows}
            excluded = list(
                entry.items.filter(submission_version=entry.version).exclude(
                    components__resource_id__in=new_resources
                )
            )
            if excluded and not data.get("exclusion_reason"):
                raise ValidationError("Укажите причину исключения позиций.")
        else:
            before = latest.after_data
    else:
        entry = Request(department_id=actor.department_id, author=actor)
    if not rows and not rework:
        raise DraftConflict

    entry.kind = data["kind"]
    entry.year = target_year(entry.kind)
    if data["year"] != entry.year:
        raise DraftConflict
    entry.contact = data["contact"]
    resources = {
        row.pk: row
        for row in Resource.objects.select_for_update()
        .filter(pk__in=[row["resource"].pk for row in rows], is_active=True)
        .order_by("pk")
    }
    checked_rows = []
    for index, row in enumerate(rows):
        resource = resources.get(row["resource"].pk)
        if resource is None:
            raise UnavailableResource(index)
        checked_rows.append({**row, "resource": resource})
    rows = checked_rows
    estimates = [
        estimate_component(entry.department_id, entry.kind, entry.year, row)
        for row in rows
    ]
    if submitted and entry.kind == RequestKind.RELEASE:
        for index, (row, estimate) in enumerate(zip(rows, estimates, strict=True)):
            if estimate.allocated is None or row["quantity"] > estimate.allocated:
                raise InvalidRelease(
                    index, "Нужно подтверждённое выделение такого объёма."
                )

    if submitted:
        entry.status = RequestStatus.ON_REVIEW
        entry.version += 1
    entry.save()
    if existing and not rework:
        entry.items.all().delete()
    snapshot = []
    for row, estimate in zip(rows, estimates, strict=True):
        resource = row["resource"]
        item = RequestItem.objects.create(
            request=entry,
            category_id=resource.category_id,
            reason=data["reason"],
            status=entry.status,
            submission_version=entry.version,
        )
        recipients = list(row.get("recipients", ()))
        if recipients:
            item.recipients.set(recipients)
        component = RequestComponent.objects.create(
            item=item,
            resource=resource,
            requested_qty=row["quantity"],
            quantity_basis=row["basis"],
            **estimate.component_fields(),
        )
        snapshot.append(
            {
                "resource_id": resource.pk,
                "component_id": component.pk,
                "quantity": str(row["quantity"]),
                "basis": row["basis"],
                "reason": item.reason,
                "recipients": [
                    {"id": person.pk, "name": person.full_name} for person in recipients
                ],
                "unit": resource.unit,
                "allocated": _decimal_snapshot(estimate.allocated),
                "annual": _decimal_snapshot(estimate.annual),
                "to_provide": _decimal_snapshot(estimate.to_provide),
                "additional": _decimal_snapshot(estimate.additional),
                "balance": _decimal_snapshot(estimate.balance),
                "deficit": _decimal_snapshot(estimate.deficit),
                "tariff_id": component.tariff_id,
                "tariff_rate": _decimal_snapshot(component.tariff_rate),
                "tariff_currency": component.tariff_currency,
                "tariff_period": component.tariff_period,
                "tariff_source": estimate.tariff.source_ref if estimate.tariff else "",
                "provided_cost": _decimal_snapshot(estimate.provided_cost),
                "additional_cost": _decimal_snapshot(estimate.additional_cost),
            }
        )
    after = {
        "status": entry.status,
        "version": entry.version,
        "kind": entry.kind,
        "year": entry.year,
        "department_id": entry.department_id,
        "contact": entry.contact,
        "components": snapshot,
    }
    if not existing:
        RequestEvent.objects.create(
            request=entry,
            actor=actor,
            action=RequestAction.CREATED,
            after_data=before if submitted else after,
        )
    if submitted or existing:
        for item in excluded:
            RequestEvent.objects.create(
                request=entry,
                item=item,
                actor=actor,
                action=RequestAction.ITEM_EXCLUDED,
                comment=data["exclusion_reason"],
                before_data={
                    "status": before["status"],
                    "version": item.submission_version,
                },
                after_data={"status": entry.status, "version": entry.version},
            )
        RequestEvent.objects.create(
            request=entry,
            actor=actor,
            action=RequestAction.SUBMITTED if submitted else RequestAction.EDITED,
            before_data=before,
            after_data=after,
        )
    return entry


def _decimal_snapshot(value):
    return str(value) if value is not None else None
