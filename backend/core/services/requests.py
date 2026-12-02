from collections import Counter, defaultdict
from copy import copy
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from core.access import may_edit_request, require_applicant
from core.models import (
    Employee,
    Request,
    RequestAction,
    RequestComponent,
    RequestEvent,
    RequestItem,
    RequestKind,
    RequestStatus,
    Resource,
    VirtualMachine,
)
from core.services.estimates import ManualPrice, estimate_positions
from core.services.request_feedback import item_decisions, position_identity
from core.services.virtual_machines import configuration_after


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
    if entry is None:
        require_applicant(actor)
    submitted = data["action"] == "submit"
    existing = entry is not None
    before = {"status": RequestStatus.DRAFT, "version": 0}
    rework = False
    excluded = []
    locked = {}
    previous_items = {}
    if existing:
        entry = Request.objects.select_for_update().get(pk=entry.pk)
        if not may_edit_request(actor, entry):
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
            previous_items = {
                item.pk: item
                for item in entry.items.filter(submission_version=entry.version)
                .select_related("virtual_machine")
                .prefetch_related("components__resource", "recipients")
            }
            locked = {
                pk: previous_items[pk]
                for pk, decision in item_decisions(entry).items()
                if pk in previous_items
                and decision.action == RequestAction.ITEM_APPROVED
            }
            source_ids = Counter(row.get("source_item_id") for row in rows)
            if any(
                source_ids[pk] != 1 or pk in data.get("deleted_items", ())
                for pk in locked
            ):
                raise ValidationError("Согласованные позиции нельзя исключать.")
            rows = [
                retained_position(locked[row["source_item_id"]])
                if row.get("source_item_id") in locked
                else row
                for row in rows
            ]
            excluded = _excluded_positions(entry, rows, data.get("deleted_items", ()))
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
    entry.title = data.get("title", entry.title)
    entry.desired_date = data.get("desired_date", entry.desired_date)
    contact = data.get("contact")
    if isinstance(contact, Employee):
        if contact.department_id != entry.department_id:
            raise PermissionDenied
        entry.contact_employee = contact
        entry.contact = contact.full_name
    elif entry.contact_employee_id:
        entry.contact_employee = None
        entry.contact = ""
    elif isinstance(contact, str):
        entry.contact = contact
    component_rows = [
        (index, component)
        for index, row in enumerate(rows)
        for component in row.get("components", [row])
    ]
    resource_ids = {
        key
        for _, component in component_rows
        for key in (component["resource"].pk, component["resource"].parent_id)
        if key is not None
    }
    resources = {
        row.pk: row
        for row in Resource.objects.select_for_update()
        .filter(pk__in=resource_ids, is_active=True)
        .order_by("pk")
    }
    normalized = [[] for _ in rows]
    for index, component in component_rows:
        if rows[index].get("source_item_id") in locked:
            normalized[index].append(component)
            continue
        resource = resources.get(component["resource"].pk)
        if resource is None or (
            resource.parent_id and resource.parent_id not in resources
        ):
            raise UnavailableResource(index)
        normalized[index].append({**component, "resource": resource})
    manual_prices = previous_manual_prices(entry) if rework else {}
    estimates = list(
        estimate_request_positions(
            entry.department_id,
            entry.kind,
            entry.year,
            [
                {**row, "components": group}
                for row, group in zip(rows, normalized, strict=True)
            ],
            manual_prices=manual_prices,
        )
    )
    if submitted and entry.kind == RequestKind.RELEASE:
        requested = defaultdict(int)
        for index, (components, components_estimates) in enumerate(
            zip(normalized, estimates, strict=True)
        ):
            for component, estimate in zip(
                components, components_estimates, strict=True
            ):
                resource_id = component["resource"].pk
                requested[resource_id] += component["quantity"]
                if (
                    estimate.allocated is not None
                    and requested[resource_id] <= estimate.allocated
                ):
                    continue
                raise InvalidRelease(
                    index, "Нужно подтверждённое выделение такого объёма."
                )

    machine_ids = {
        row["virtual_machine"].pk for row in rows if row.get("virtual_machine")
    }
    machines = {
        machine.pk: machine
        for machine in VirtualMachine.objects.select_for_update()
        .filter(pk__in=machine_ids, department_id=entry.department_id)
        .order_by("pk")
    }
    if machines.keys() != machine_ids:
        raise PermissionDenied
    for index, row in enumerate(rows):
        if row.get("source_item_id") in locked:
            continue
        machine = row.get("virtual_machine")
        name = row.get("form_data", {}).get("vm_name")
        if machine or name:
            if machine:
                machine = machines[machine.pk]
            if (
                name
                and VirtualMachine.objects.filter(
                    department_id=entry.department_id, name=name
                ).exists()
            ):
                raise InvalidRelease(
                    index, "В подразделении уже есть ВМ с таким именем."
                )
            try:
                configuration_after(
                    machine,
                    {
                        component["resource"].form_role: component["quantity"]
                        for component in normalized[index]
                    },
                    release=entry.kind == RequestKind.RELEASE,
                )
            except ValidationError as error:
                raise InvalidRelease(index, error.messages[0]) from error

    if submitted:
        entry.status = RequestStatus.ON_REVIEW
        entry.version += 1
    entry.save()
    if existing and not rework:
        entry.items.all().delete()
    snapshot = []
    ancestry = {}
    previous_components = {
        row.get("component_id"): row for row in before.get("components", ())
    }
    for row, components, components_estimates in zip(
        rows, normalized, estimates, strict=True
    ):
        source_id = row.get("source_item_id")
        locked_item = locked.get(source_id)
        if locked_item:
            item = copy(locked_item)
            item.pk = None
            item.status = entry.status
            item.submission_version = entry.version
            item.save(force_insert=True)
        else:
            item = RequestItem.objects.create(
                request=entry,
                category_id=row["resource"].category_id,
                reason=data["reason"],
                status=entry.status,
                submission_version=entry.version,
                form_data=row.get("form_data", {}),
                virtual_machine=row.get("virtual_machine"),
            )
        recipients = list(row.get("recipients", ()))
        if recipients:
            item.recipients.set(recipients)
        if source_id in previous_items:
            previous_item = previous_items[source_id]
            old_identity = position_identity(
                previous_item.virtual_machine,
                previous_item.form_data,
                [component.resource_id for component in previous_item.components.all()],
            )
            if old_identity == position_identity(
                item.virtual_machine,
                item.form_data,
                [component["resource"].pk for component in components],
            ):
                ancestry[str(item.pk)] = source_id
        if locked_item:
            for previous_component in locked_item.components.all():
                component = copy(previous_component)
                component.pk = None
                component.item = item
                component.save(force_insert=True)
                prior_price = manual_prices.get((locked_item.pk, component.resource_id))
                rate = prior_price[1].rate if prior_price else component.tariff_rate
                snapshot.append(
                    {
                        **previous_components.get(previous_component.pk, {}),
                        "resource_id": component.resource_id,
                        "component_id": component.pk,
                        "quantity": str(component.requested_qty),
                        "unit": component.resource.unit,
                        "tariff_rate": _decimal_snapshot(rate),
                        "provided_cost": _decimal_snapshot(
                            component.provided_estimate_amount
                        ),
                        "additional_cost": _decimal_snapshot(
                            component.additional_estimate_amount
                        ),
                        "tariff_currency": component.provided_estimate_currency,
                        "tariff_period": component.provided_estimate_period,
                        "tariff_source": component.provided_estimate_source,
                        "manual_price": component.provided_estimate_stage
                        == "dit_estimated",
                    }
                )
            continue
        for component, estimate in zip(components, components_estimates, strict=True):
            snapshot.append(save_component(item, component, estimate, recipients))
    after = {
        "status": entry.status,
        "version": entry.version,
        "kind": entry.kind,
        "year": entry.year,
        "department_id": entry.department_id,
        "title": entry.title,
        "desired_date": entry.desired_date.isoformat() if entry.desired_date else None,
        "contact": entry.contact,
        "contact_employee_id": entry.contact_employee_id,
        "components": snapshot,
        "prior_items": ancestry,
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


def retained_position(item):
    components = [
        {
            "resource": component.resource,
            "quantity": component.requested_qty,
            "basis": component.quantity_basis,
        }
        for component in item.components.all()
    ]
    return {
        **components[0],
        "components": components,
        "source_item_id": item.pk,
        "virtual_machine": item.virtual_machine,
        "form_data": item.form_data,
        "recipients": item.recipients.all(),
    }


def _excluded_positions(entry, rows, deleted_items):
    previous = list(
        entry.items.filter(submission_version=entry.version)
        .select_related("virtual_machine")
        .prefetch_related("components")
        .order_by("pk")
    )
    identities = {
        item.pk: position_identity(
            item.virtual_machine,
            item.form_data,
            [component.resource_id for component in item.components.all()],
        )
        for item in previous
    }
    retained = set()
    unmatched = Counter()
    for row in rows:
        identity = position_identity(
            row.get("virtual_machine"),
            row.get("form_data", {}),
            [component["resource"].pk for component in row.get("components", [row])],
        )
        source_id = row.get("source_item_id")
        if source_id not in retained and identities.get(source_id) == identity:
            retained.add(source_id)
        else:
            unmatched[identity] += 1
    excluded = []
    for item in previous:
        if item.pk in deleted_items:
            excluded.append(item)
        elif item.pk not in retained:
            identity = identities[item.pk]
            if unmatched[identity]:
                unmatched[identity] -= 1
            else:
                excluded.append(item)
    return excluded


def previous_manual_prices(entry):
    events = entry.events.filter(after_data__version=entry.version).order_by("pk")
    prices = {}
    for event in events:
        if event.action == RequestAction.SUBMITTED:
            prices.update(
                (saved["component_id"], {**saved, "rate": saved["tariff_rate"]})
                for saved in event.after_data.get("components", ())
                if saved.get("manual_price")
            )
        elif event.action == RequestAction.PRICE_ESTIMATED:
            prices[event.after_data["component_id"]] = event.after_data
    if not prices:
        return {}
    components = RequestComponent.objects.filter(
        pk__in=prices, item__request=entry, item__submission_version=entry.version
    ).select_related("item")
    return {
        (component.item_id, component.resource_id): (
            component,
            ManualPrice(
                Decimal(prices[component.pk]["rate"]),
                prices[component.pk]["tariff_currency"],
                prices[component.pk]["tariff_period"],
                prices[component.pk]["tariff_source"],
            ),
        )
        for component in components
    }


def estimate_request_positions(department_id, kind, year, rows, *, manual_prices):
    positions = []
    for row in rows:
        components = []
        metadata = row.get("form_data", {})
        machine = row.get("virtual_machine")
        for component in row.get("components", [row]):
            prior = manual_prices.get(
                (row.get("source_item_id"), component["resource"].pk)
            )
            if prior:
                previous, price = prior
                if (
                    previous.quantity_basis == component["basis"]
                    and previous.item.virtual_machine_id
                    == (machine.pk if machine else None)
                    and all(
                        previous.item.form_data.get(key) == metadata.get(key)
                        for key in ("alternative", "vm_name")
                    )
                ):
                    component = {**component, "manual_price": price}
            components.append(component)
        positions.append({"components": components})
    return estimate_positions(department_id, kind, year, positions)


def save_component(item, row, estimate, recipients):
    resource = row["resource"]
    component = RequestComponent.objects.create(
        item=item,
        resource=resource,
        requested_qty=row["quantity"],
        quantity_basis=row["basis"],
        **estimate.component_fields(),
    )
    return {
        "resource_id": resource.pk,
        "component_id": component.pk,
        "quantity": str(row["quantity"]),
        "basis": row["basis"],
        "reason": item.reason,
        "form_data": item.form_data,
        "virtual_machine_id": item.virtual_machine_id,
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
        "manual_price": isinstance(estimate.tariff, ManualPrice),
        "provided_cost": _decimal_snapshot(estimate.provided_cost),
        "additional_cost": _decimal_snapshot(estimate.additional_cost),
    }


def _decimal_snapshot(value):
    return str(value) if value is not None else None
