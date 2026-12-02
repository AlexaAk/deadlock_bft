from collections import defaultdict
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max

from core.access import (
    APPLICANT,
    DIT,
    IT_DIRECTOR,
    has_role,
    is_administrator,
    workflow_visible_requests,
)
from core.models import (
    Allocation,
    AnnualApprovalChange,
    AnnualLimit,
    OperationKind,
    QuantityBasis,
    Request,
    RequestAction,
    RequestComponent,
    RequestEvent,
    RequestKind,
    RequestStatus,
    Resource,
    ResourceBalance,
    ResourceOperation,
    Role,
    VirtualMachine,
)
from core.services.estimates import quantity_above_allocation
from core.services.request_feedback import item_decisions
from core.services.requests import target_year
from core.services.virtual_machines import VM_FIELDS, configuration_after

S = RequestStatus
A = RequestAction
ZERO = Decimal(0)
STAGES = {
    "return": (S.ON_REVIEW, S.ON_APPROVAL),
    "review": (S.ON_REVIEW,),
    "estimate": (S.ON_REVIEW,),
    "approve_item": (S.ON_APPROVAL,),
    "reject_item": (S.ON_APPROVAL,),
    "approve": (S.ON_APPROVAL,),
    "start": (S.APPROVED,),
    "fulfill": (S.IN_PROGRESS,),
    "close": (S.AWAITING_CONFIRMATION,),
    "note": (S.ON_REVIEW, S.ON_APPROVAL),
    "request_cancel": (S.ON_REVIEW, S.REWORK, S.ON_APPROVAL, S.APPROVED),
    "cancel": (S.OBSOLETE, S.ON_REVIEW, S.IN_PROGRESS),
}
COMMENT_LABELS = {
    "return": "Причина возврата",
    "fulfill": "Результат исполнения",
    "request_cancel": "Причина запроса на отмену",
    "cancel": "Причина отмены",
    "estimate": "Основание оценки",
    "note": "Замечание к позиции",
    "reject_item": "Замечание к отклонённой позиции",
}


class WorkflowConflict(Exception):
    pass


def _year_allows_workflow(entry):
    current_year = target_year(RequestKind.OPERATIONAL)
    if entry.kind == RequestKind.ANNUAL:
        return entry.year in (current_year, target_year(RequestKind.ANNUAL))
    return (
        entry.kind in (RequestKind.OPERATIONAL, RequestKind.RELEASE)
        and entry.year == current_year
    )


def _permitted(actor, entry, action):
    if is_administrator(actor):
        return True
    if action == "request_cancel" or (
        action == "close" and entry.kind != RequestKind.RELEASE
    ):
        return actor.pk == entry.author_id and has_role(actor, APPLICANT)
    if actor.pk == entry.author_id:
        return False
    if action in ("approve", "approve_item", "reject_item") or (
        action in ("return", "note") and entry.status == S.ON_APPROVAL
    ):
        return actor.pk == entry.approver_id and has_role(actor, IT_DIRECTOR)
    if action == "cancel" and entry.status == S.OBSOLETE:
        return actor.pk in (entry.reviewer_id, entry.executor_id) and has_role(
            actor, DIT
        )
    assigned_id = (
        entry.executor_id
        if (
            action in ("start", "fulfill", "close")
            or (action == "cancel" and entry.status == S.IN_PROGRESS)
        )
        else entry.reviewer_id
    )
    return actor.pk == assigned_id and has_role(actor, DIT)


def available_actions(actor, entry):
    if not _year_allows_workflow(entry) or not entry.version:
        return set()
    return {
        action
        for action, stages in STAGES.items()
        if entry.status in stages
        and not (action == "estimate" and entry.kind == RequestKind.RELEASE)
        and not (action == "close" and entry.kind == RequestKind.RELEASE)
        and _permitted(actor, entry, action)
    }


def _can_send_to_approval(actor, entry):
    return is_administrator(actor) or (
        entry.approver_id is not None and has_role(entry.approver, IT_DIRECTOR)
    )


def status_choices(entry, actions, approved_items, *, actor):
    targets = {
        S.REWORK: "return",
        S.APPROVED: "approve",
        S.IN_PROGRESS: "start",
        S.CLOSED: "fulfill" if entry.kind == RequestKind.RELEASE else "close",
        S.OBSOLETE: "request_cancel",
        S.CANCELLED: "cancel",
    }
    if entry.kind != RequestKind.RELEASE:
        targets[S.AWAITING_CONFIRMATION] = "fulfill"
    blockers = {}
    if actions.intersection({"review", "approve", "start", "fulfill"}):
        guarded = actions.intersection({"review", "approve", "start", "fulfill"})
        try:
            components = _components(entry)
            states = _resource_state(
                entry, components, lock=False, for_review="review" in guarded
            )
            if entry.kind != RequestKind.RELEASE:
                _check_price(entry, states)
            if "review" in guarded:
                financial = entry.kind == RequestKind.ANNUAL or any(
                    allocation is None or extra for _, allocation, _, _, extra in states
                )
                targets[S.ON_APPROVAL if financial else S.APPROVED] = "review"
                if financial and not _can_send_to_approval(actor, entry):
                    blockers["review"] = "Не назначен ИТ-директор."
            if "approve" in guarded:
                if {row.item_id for row in components} != approved_items:
                    blockers["approve"] = (
                        "Сначала согласуйте все позиции текущей версии."
                    )
                review = _version_events(entry, A.SENT_TO_APPROVAL).last()
                if review is None or review.after_data.get(
                    "checked"
                ) != _scope_snapshot(states):
                    blockers["approve"] = (
                        "Состав или объём требует повторной проверки ДИТ."
                    )
                if entry.kind == RequestKind.ANNUAL and any(
                    after < before
                    for _, _, before, after in _limit_changes(entry, states)
                ):
                    blockers["approve"] = (
                        "Не согласовано уменьшение годового основания."
                    )
            if guarded.intersection({"start", "fulfill"}):
                if not _version_events(entry, A.APPROVED).exists():
                    raise WorkflowConflict("Нет решения по актуальной версии.")
                _check_execution(entry, states)
        except WorkflowConflict as error:
            blockers.update(dict.fromkeys(guarded, str(error)))
            if "review" in guarded:
                target = (
                    S.APPROVED if entry.kind == RequestKind.RELEASE else S.ON_APPROVAL
                )
                targets[target] = "review"
    if "cancel" in actions:
        try:
            _check_cancellation(entry)
        except WorkflowConflict as error:
            blockers["cancel"] = str(error)
    if "close" in actions and not _version_events(entry, A.FULFILLED).exists():
        blockers["close"] = "Нет подтверждённого исполнения."
    choices = []
    for status, label in S.choices:
        action = targets.get(status)
        if status == entry.status:
            reason = "Текущий статус"
        elif action in actions:
            reason = blockers.get(action, "")
        elif status == S.REJECTED:
            reason = "Право окончательного отказа не определено"
        elif status == S.ON_REVIEW and entry.status in (S.DRAFT, S.REWORK):
            reason = "Отправка выполняется из формы заявки"
        else:
            reason = "Недоступно для вашей роли, вида или текущего этапа"
        choices.append((label, action, reason))
    return choices, blockers


def _event(entry, actor, action, *, status=None, item=None, comment="", **data):
    previous = entry.status
    if status is not None:
        entry.status = status
        entry.save(update_fields=["status"])
    return RequestEvent.objects.create(
        request=entry,
        actor=actor,
        item=item,
        action=action,
        comment=comment,
        before_data={"status": previous, "version": entry.version},
        after_data={"status": entry.status, "version": entry.version, **data},
    )


def _version_events(entry, action):
    return entry.events.filter(action=action, after_data__version=entry.version)


def workflow_comment_labels(entry, decisions=None):
    if entry.status == S.ON_APPROVAL:
        if decisions is None:
            decisions = item_decisions(entry)
        if any(event.action == A.ITEM_REJECTED for event in decisions.values()):
            return {
                action: label
                for action, label in COMMENT_LABELS.items()
                if action != "return"
            }
    return COMMENT_LABELS


def _check_cancellation(entry):
    if entry.status == S.ON_REVIEW:
        if entry.items.filter(submission_version=entry.version).exists():
            raise WorkflowConflict(
                "Для заявки с позициями нужен запрос автора на отмену."
            )
        if not _version_events(entry, A.ITEM_EXCLUDED).exists():
            raise WorkflowConflict("В истории нет исключения позиций автором.")
    if ResourceOperation.objects.filter(component__item__request=entry).exists():
        raise WorkflowConflict("Есть проведённые операции; нужна отдельная процедура.")


def _components(entry):
    components = list(
        RequestComponent.objects.filter(
            item__request=entry,
            item__submission_version=entry.version,
        )
        .select_related("item", "resource", "tariff")
        .order_by("resource_id", "pk"),
    )
    if {row.item_id for row in components} != set(
        entry.items.filter(submission_version=entry.version).values_list(
            "pk", flat=True
        )
    ) or not components:
        raise WorkflowConflict("В текущей версии есть позиции без ресурсов.")
    if any(row.item.category_id != row.resource.category_id for row in components):
        raise WorkflowConflict("Ресурс и категория позиции не совпадают.")
    submission = _version_events(entry, A.SUBMITTED).order_by("-pk").first()
    snapshot = {
        row["component_id"]: row
        for row in (submission.after_data.get("components", []) if submission else [])
        if "component_id" in row
    }
    if snapshot.keys() != {row.pk for row in components} or any(
        (
            snapshot[row.pk]["resource_id"],
            Decimal(snapshot[row.pk]["quantity"]),
            snapshot[row.pk]["basis"],
            snapshot[row.pk].get("virtual_machine_id"),
            snapshot[row.pk].get("form_data", row.item.form_data),
        )
        != (
            row.resource_id,
            row.requested_qty,
            row.quantity_basis,
            row.item.virtual_machine_id,
            row.item.form_data,
        )
        for row in components
    ):
        raise WorkflowConflict("Состав не совпадает с отправленной версией.")
    return components


def _has_vm(item):
    return item.virtual_machine_id or item.form_data.get("vm_name")


def _vm_changes(entry, components, *, lock):
    positions = {}
    for row in components:
        if _has_vm(row.item):
            item, deltas = positions.setdefault(row.item_id, (row.item, {}))
            role = row.resource.form_role
            if (
                role not in VM_FIELDS
                or role in deltas
                or row.quantity_basis != QuantityBasis.ADDITIONAL
                or row.requested_qty <= 0
            ):
                raise WorkflowConflict("Некорректный состав параметров ВМ.")
            deltas[role] = row.requested_qty
    ids = {
        item.virtual_machine_id
        for item, _ in positions.values()
        if item.virtual_machine_id
    }
    machines = VirtualMachine.objects.filter(
        department_id=entry.department_id, pk__in=ids
    )
    if lock:
        machines = machines.select_for_update()
    machines = {machine.pk: machine for machine in machines.order_by("pk")}
    changes = {}
    for item, deltas in positions.values():
        machine = machines.get(item.virtual_machine_id)
        name = item.form_data.get("vm_name")
        key = item.virtual_machine_id or name
        if key in changes:
            raise WorkflowConflict("Для одной ВМ допустима одна позиция.")
        if item.virtual_machine_id and machine is None:
            raise WorkflowConflict("ВМ недоступна в подразделении заявки.")
        if (
            name
            and VirtualMachine.objects.filter(
                department_id=entry.department_id, name=name
            ).exists()
        ):
            raise WorkflowConflict("В подразделении уже есть ВМ с таким именем.")
        try:
            values = configuration_after(
                machine, deltas, release=entry.kind == RequestKind.RELEASE
            )
        except ValidationError as error:
            raise WorkflowConflict(error.messages[0]) from error
        changes[key] = (machine, name, values)
    return changes.values()


def _resource_state(entry, components, *, lock=True, for_review=False):
    if lock:
        list(
            Resource.objects.select_for_update()
            .filter(pk__in=[row.resource_id for row in components])
            .order_by("pk"),
        )
    _vm_changes(entry, components, lock=lock)
    result = []
    resource_state = {}
    previous = defaultdict(lambda: ZERO)
    target_totals = defaultdict(lambda: ZERO)
    previous_totals = defaultdict(lambda: ZERO)
    for row in components:
        if (
            row.quantity_basis == QuantityBasis.TOTAL
            and entry.kind != RequestKind.RELEASE
        ):
            target_totals[row.resource_id] += row.requested_qty
    for row in components:
        if row.resource_id not in resource_state:
            allocation = Allocation.objects.filter(
                department_id=entry.department_id, resource_id=row.resource_id
            ).first()
            if allocation is None and (
                not for_review or entry.kind == RequestKind.RELEASE
            ):
                raise WorkflowConflict(
                    "Нет подтверждённого текущего выделения ресурса."
                )
            limit = AnnualLimit.objects.filter(
                department_id=entry.department_id,
                resource_id=row.resource_id,
                year=entry.year,
            ).first()
            resource_state[row.resource_id] = (allocation, limit)
        allocation, limit = resource_state[row.resource_id]
        if row.resource.form_role in VM_FIELDS and not _has_vm(row.item):
            raise WorkflowConflict(
                "Для изменения ВМ нужна выбранная машина и её конфигурация."
            )
        held = limit.approved_qty if limit else ZERO
        if row.quantity_basis not in QuantityBasis.values:
            raise WorkflowConflict("Не указан смысл количества ресурса.")
        if allocation is None:
            # Пока факт неизвестен, направляем на согласование без расчёта лимита.
            result.append((row, None, limit, None, None))
            continue
        already_requested = previous[row.resource_id]
        if entry.kind == RequestKind.RELEASE:
            if (
                not row.resource.release_allowed
                or not ZERO
                < row.requested_qty
                <= allocation.quantity - already_requested
            ):
                raise WorkflowConflict("Нет подтверждённого объёма для освобождения.")
            if not _has_vm(row.item) and (
                row.item.category.code.casefold() == "vm"
                or row.item.category.name.casefold().startswith("виртуал")
                or row.resource.unit.casefold() == "vcpu"
                or row.resource.name.casefold()
                in {"vcpu", "cpu", "ram", "hdd", "виртуальная машина"}
            ):
                raise WorkflowConflict(
                    "Для освобождения ВМ нужен её ID и конечная конфигурация."
                )
            requested, extra = row.requested_qty, ZERO
        else:
            if (
                entry.kind == RequestKind.ANNUAL
                and row.quantity_basis != QuantityBasis.TOTAL
                and not _has_vm(row.item)
            ):
                raise WorkflowConflict("Для годового бюджета нужен общий объём.")
            requested = row.requested_qty
            if row.quantity_basis == QuantityBasis.TOTAL:
                if target_totals[row.resource_id] < allocation.quantity:
                    raise WorkflowConflict(
                        "Уточните объём к выдаче; уменьшение оформляется освобождением."
                    )
                requested = quantity_above_allocation(
                    row.requested_qty,
                    allocation.quantity,
                    previous_totals[row.resource_id],
                )
                previous_totals[row.resource_id] += row.requested_qty
            projected = allocation.quantity + already_requested
            if projected + requested >= Decimal("1e14"):
                raise WorkflowConflict("Суммарный объём превышает допустимый диапазон.")
            extra = requested - min(requested, max(ZERO, held - projected))
        result.append((row, allocation, limit, requested, extra))
        previous[row.resource_id] += requested
    if entry.kind == RequestKind.OPERATIONAL and any(
        not quantity for quantity in previous.values()
    ):
        raise WorkflowConflict(
            "Уточните объём к выдаче; уменьшение оформляется освобождением."
        )
    return result


def _check_price(entry, states):
    submission = _version_events(entry, A.SUBMITTED).order_by("-pk").first()
    prices = {row["component_id"]: row for row in submission.after_data["components"]}
    prices.update(
        {
            event.after_data["component_id"]: event.after_data
            for event in _version_events(entry, A.PRICE_ESTIMATED).order_by("pk")
        }
    )
    for row, allocation, _, _, _ in states:
        recorded = prices[row.pk]
        if (
            recorded.get("provided_cost") is None
            or Decimal(recorded["provided_cost"]) != row.provided_estimate_amount
            or recorded.get("tariff_currency") != row.provided_estimate_currency
            or recorded.get("tariff_period") != row.provided_estimate_period
            or recorded.get("tariff_source") != row.provided_estimate_source
            or (
                entry.kind == RequestKind.OPERATIONAL
                and row.quantity_basis == QuantityBasis.TOTAL
                and (
                    allocation is None or row.base_allocated_qty != allocation.quantity
                )
            )
        ):
            raise WorkflowConflict("Не все позиции оценены. Уточните стоимость в ДИТ.")


def _scope_snapshot(states):
    return {
        str(row.pk): (
            None
            if allocation is None
            else [str(value) for value in (allocation.quantity, requested, extra)]
        )
        for row, allocation, _, requested, extra in states
    }


def _limit_changes(entry, states):
    totals = defaultdict(lambda: ZERO)
    changes = {}
    for row, allocation, limit, quantity, extra in states:
        totals[row.resource_id] += quantity
        if extra or entry.kind == RequestKind.ANNUAL:
            changes[row.resource_id] = (row, allocation, limit)
    for resource_id, (row, allocation, limit) in changes.items():
        before = limit.approved_qty if limit else ZERO
        yield row, limit, before, allocation.quantity + totals[resource_id]


def _approval(entry, actor, states, comment, *, financial):
    changes = list(_limit_changes(entry, states)) if financial else []
    if entry.kind == RequestKind.ANNUAL and any(
        after < before for _, _, before, after in changes
    ):
        raise WorkflowConflict(
            "Сначала согласуйте уменьшение действующего годового основания."
        )
    for row, _, _, quantity, extra in states:
        row.approved_qty = quantity
        row.additional_approval_qty = extra
        row.save(update_fields=["approved_qty", "additional_approval_qty"])
    decision = _event(
        entry,
        actor,
        A.APPROVED,
        status=S.APPROVED,
        comment=comment,
        financial=financial,
        quantities={str(row.pk): str(qty) for row, _, _, qty, _ in states},
    )
    for row, limit, before, after in changes:
        if limit is None:
            limit = AnnualLimit.objects.create(
                department_id=entry.department_id,
                resource_id=row.resource_id,
                year=entry.year,
                approved_qty=after,
            )
        else:
            limit.approved_qty = after
            limit.save(update_fields=["approved_qty"])
        AnnualApprovalChange.objects.create(
            annual_limit=limit,
            component=row,
            decision_event=decision,
            qty_before=before,
            qty_after=after,
        )


def _check_execution(entry, states):
    pools = {}
    by_resource = {}
    used = defaultdict(lambda: ZERO)
    for row, _, _, quantity, extra in states:
        if extra or row.approved_qty != quantity:
            raise WorkflowConflict("Объём изменился. Нужно актуальное согласование.")
        if not quantity:
            continue
        release = entry.kind == RequestKind.RELEASE
        if not row.resource.check_free_balance:
            continue
        if row.resource_id not in by_resource:
            by_resource[row.resource_id] = ResourceBalance.objects.filter(
                resource_id=row.resource_id
            ).first()
        pool = by_resource[row.resource_id]
        used[row.resource_id] += quantity
        if pool is None or (not release and pool.quantity < used[row.resource_id]):
            raise WorkflowConflict("Свободный остаток неизвестен или недостаточен.")
        if release and pool.quantity + used[row.resource_id] >= Decimal("1e14"):
            raise WorkflowConflict(
                "Остаток после освобождения превышает допустимый диапазон."
            )
        pools[row.pk] = pool
    return pools


def _fulfill(entry, actor, states, pools, comment):
    decision = _version_events(entry, A.APPROVED).order_by("-pk").first()
    if decision is None or not _version_events(entry, A.STARTED).exists():
        raise WorkflowConflict(
            "Нет решения и допуска к исполнению по актуальной версии."
        )
    release = entry.kind == RequestKind.RELEASE
    changes = _vm_changes(entry, (row for row, *_ in states), lock=True)
    execution_prefix = "release" if release else "provide"
    # Одна точка сериализации нумерации на СУБД с блокировками строк.
    # SQLite сериализует записи через BEGIN IMMEDIATE в настройках.
    Role.objects.select_for_update().get(code=DIT)
    sequence = (
        ResourceOperation.objects.aggregate(last=Max("operation_seq"))["last"] or 0
    )
    operations = []
    for row, allocation, _, quantity, _ in states:
        if not quantity:
            continue
        sequence += 1
        operation = ResourceOperation.objects.create(
            component=row,
            actor=actor,
            decision_event=decision,
            kind=OperationKind.RELEASE if release else OperationKind.ALLOCATE,
            execution_key=f"{execution_prefix}:{entry.pk}:{entry.version}:{row.pk}",
            operation_seq=sequence,
            quantity=quantity,
        )
        operations.append(operation.pk)
        allocation.quantity += -quantity if release else quantity
        allocation.save(update_fields=["quantity"])
        if pool := pools.get(row.pk):
            pool.quantity += quantity if release else -quantity
            pool.save(update_fields=["quantity"])
        row.fulfillment_qty = quantity
        row.save(update_fields=["fulfillment_qty"])
    machines = []
    for machine, name, values in changes:
        before = (
            {field: str(getattr(machine, field)) for field in values}
            if machine
            else None
        )
        if machine is None:
            machine = VirtualMachine.objects.create(
                department_id=entry.department_id, name=name, **values
            )
        else:
            for field, value in values.items():
                setattr(machine, field, value)
            machine.save(update_fields=list(values))
        machines.append(
            {
                "id": machine.pk,
                "name": machine.name,
                "before": before,
                "after": {field: str(value) for field, value in values.items()},
            }
        )
    _event(
        entry,
        actor,
        A.RELEASED if release else A.FULFILLED,
        status=S.CLOSED if release else S.AWAITING_CONFIRMATION,
        comment=comment,
        operations=operations,
        machines=machines,
    )


def _price(entry, actor, components, fields):
    row = next((row for row in components if row.pk == fields.get("component")), None)
    rate, period, source = (fields.get(key) for key in ("rate", "period", "source"))
    if (
        row is None
        or rate is None
        or rate < 0
        or not source
        or period not in ("year", "once")
    ):
        raise ValidationError("Укажите компонент, ставку, источник и период оценки.")
    decision = item_decisions(entry).get(row.item_id)
    if decision and decision.action == A.ITEM_APPROVED:
        raise WorkflowConflict("Согласованную позицию нельзя менять.")
    Resource.objects.select_for_update().get(pk=row.resource_id)
    allocated = (
        Allocation.objects.filter(
            department_id=entry.department_id, resource_id=row.resource_id
        )
        .values_list("quantity", flat=True)
        .first()
    )
    quantity = row.requested_qty
    if (
        entry.kind == RequestKind.OPERATIONAL
        and row.quantity_basis == QuantityBasis.TOTAL
    ):
        if allocated is None:
            raise WorkflowConflict("Для оценки общего объёма нужно текущее выделение.")
        previous_total = sum(
            component.requested_qty
            for component in components
            if component.resource_id == row.resource_id
            and component.quantity_basis == QuantityBasis.TOTAL
            and component.pk < row.pk
        )
        quantity = quantity_above_allocation(quantity, allocated, previous_total)
    amount = rate * quantity
    if amount >= Decimal("1e16") or amount != amount.quantize(Decimal("0.01")):
        raise ValidationError("Сумма должна помещаться в поле и быть точной до копеек.")
    previous = row.provided_estimate_amount
    previous_currency = row.provided_estimate_currency
    row.provided_estimate_amount = amount
    row.provided_estimate_stage = "dit_estimated"
    row.provided_estimate_currency = "RUB"
    row.provided_estimate_period = period
    row.provided_estimate_source = source
    row.base_allocated_qty = allocated
    row.save(
        update_fields=[
            "provided_estimate_amount",
            "provided_estimate_stage",
            "provided_estimate_currency",
            "provided_estimate_period",
            "provided_estimate_source",
            "base_allocated_qty",
        ]
    )
    _event(
        entry,
        actor,
        A.PRICE_ESTIMATED,
        item=row.item,
        comment=fields["comment"],
        component_id=row.pk,
        provided_cost=str(amount),
        previous_cost=str(previous) if previous is not None else None,
        previous_currency=previous_currency,
        tariff_currency="RUB",
        tariff_period=period,
        tariff_source=source,
        rate=str(rate),
        unit=row.resource.unit,
    )


@transaction.atomic
def apply_workflow(actor, pk, fields):
    scope = workflow_visible_requests(actor).values("pk")
    entry = Request.objects.select_for_update().get(pk=pk, pk__in=scope)
    action = fields["action"]
    if action not in STAGES:
        raise ValidationError("Неизвестное действие.")
    if not _permitted(actor, entry, action):
        raise PermissionDenied
    if not _year_allows_workflow(entry):
        raise WorkflowConflict("Маршрут недоступен для этого вида заявки и года.")
    if fields["version"] != entry.version:
        raise WorkflowConflict("Версия изменилась. Откройте актуальную карточку.")
    if action == "fulfill":
        fact = A.RELEASED if entry.kind == RequestKind.RELEASE else A.FULFILLED
        fulfilled = _version_events(entry, fact).order_by("-pk").first()
        if fulfilled is not None:
            if fulfilled.comment != fields.get("comment", ""):
                raise WorkflowConflict("Выдача уже зафиксирована с другим результатом.")
            return entry
    latest = entry.events.order_by("-pk").first()
    if (
        not latest
        or fields["revision"] != latest.pk
        or entry.status not in STAGES[action]
    ):
        raise WorkflowConflict("Этап уже изменился или действие не разрешено.")
    comment = fields.get("comment", "")
    if not comment and action in COMMENT_LABELS:
        if action != "return" or action in workflow_comment_labels(entry):
            raise ValidationError("Укажите причину или результат действия.")
        comment = "Проверьте замечания к отклонённым позициям."
    if action == "request_cancel":
        _event(
            entry, actor, A.CANCELLATION_REQUESTED, status=S.OBSOLETE, comment=comment
        )
        return entry
    if action == "cancel":
        _check_cancellation(entry)
        _event(entry, actor, A.CANCELLED, status=S.CANCELLED, comment=comment)
        return entry
    if action == "return":
        _event(entry, actor, A.RETURNED, status=S.REWORK, comment=comment)
        return entry
    if action in ("note", "approve_item", "reject_item"):
        item = entry.items.filter(
            pk=fields.get("item"), submission_version=entry.version
        ).first()
        if item is None:
            raise ValidationError("Выберите позицию текущей версии.")
        item_action = {
            "note": A.ITEM_NOTE,
            "approve_item": A.ITEM_APPROVED,
            "reject_item": A.ITEM_REJECTED,
        }[action]
        if action != "note":
            previous = item_decisions(entry).get(item.pk)
            if (
                previous
                and previous.action == A.ITEM_APPROVED
                and previous.item_id != item.pk
                and action == "reject_item"
            ):
                raise WorkflowConflict(
                    "Согласованное решение из прошлой версии сохраняется."
                )
            if (
                previous
                and previous.action == item_action
                and (not comment or comment == previous.comment)
            ):
                return entry
        _event(entry, actor, item_action, item=item, comment=comment)
        return entry
    if action == "close":
        if entry.kind == RequestKind.RELEASE:
            raise WorkflowConflict("Освобождение закрывается при фиксации факта ДИТ.")
        fulfillment = _version_events(entry, A.FULFILLED).last()
        if fulfillment is None:
            raise WorkflowConflict("Подтверждённое исполнение отсутствует.")
        _event(entry, actor, A.CONFIRMED, status=S.CLOSED, fulfillment=fulfillment.pk)
        return entry

    components = _components(entry)
    if action == "estimate":
        if entry.kind == RequestKind.RELEASE:
            raise WorkflowConflict("Для освобождения денежная оценка не требуется.")
        _price(entry, actor, components, fields)
        return entry
    states = _resource_state(entry, components, for_review=action == "review")
    if entry.kind != RequestKind.RELEASE:
        _check_price(entry, states)
    if action == "review":
        if entry.kind == RequestKind.ANNUAL or any(
            allocation is None or extra for _, allocation, _, _, extra in states
        ):
            if not _can_send_to_approval(actor, entry):
                raise WorkflowConflict("Не назначен ИТ-директор.")
            _event(
                entry,
                actor,
                A.SENT_TO_APPROVAL,
                status=S.ON_APPROVAL,
                comment=comment,
                checked=_scope_snapshot(states),
            )
        else:
            for item in {row.item_id: row.item for row in components}.values():
                _event(entry, actor, A.ITEM_APPROVED, item=item, comment=comment)
            _approval(entry, actor, states, comment, financial=False)
    elif action == "approve":
        review = _version_events(entry, A.SENT_TO_APPROVAL).last()
        if review is None or review.after_data.get("checked") != _scope_snapshot(
            states
        ):
            raise WorkflowConflict(
                "Текущие объёмы изменились. Верните заявку на проверку."
            )
        approved = {
            item_id
            for item_id, decision in item_decisions(entry).items()
            if decision.action == A.ITEM_APPROVED
        }
        if not {row.item_id for row in components}.issubset(approved):
            raise WorkflowConflict("Сначала согласуйте каждую позицию.")
        _approval(entry, actor, states, comment, financial=True)
    else:
        pools = _check_execution(entry, states)
        if action == "start":
            if not _version_events(entry, A.APPROVED).exists():
                raise WorkflowConflict("Нет решения по актуальной версии.")
            _event(entry, actor, A.STARTED, status=S.IN_PROGRESS, comment=comment)
        else:
            _fulfill(entry, actor, states, pools, comment)
    return entry
