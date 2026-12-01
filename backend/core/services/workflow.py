from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max
from django.http import Http404

from core.access import APPLICANT, DIT, IT_DIRECTOR, has_role, workflow_visible_requests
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
)
from core.services.requests import target_year

S = RequestStatus
A = RequestAction
STAGES = {
    "return": (S.ON_REVIEW, S.ON_APPROVAL),
    "review": (S.ON_REVIEW,),
    "estimate": (S.ON_REVIEW,),
    "approve_item": (S.ON_APPROVAL,),
    "approve": (S.ON_APPROVAL,),
    "start": (S.APPROVED,),
    "fulfill": (S.IN_PROGRESS,),
    "close": (S.AWAITING_CONFIRMATION,),
}


class WorkflowConflict(Exception):
    pass


def _permitted(actor, entry, action):
    if action == "close":
        return actor.pk == entry.author_id and has_role(actor, APPLICANT)
    if actor.pk == entry.author_id:
        return False
    if action in ("approve", "approve_item") or (
        action == "return" and entry.status == S.ON_APPROVAL
    ):
        return actor.pk == entry.approver_id and has_role(actor, IT_DIRECTOR)
    assigned_id = (
        entry.executor_id if action in ("start", "fulfill") else entry.reviewer_id
    )
    return actor.pk == assigned_id and has_role(actor, DIT)


def available_actions(actor, entry):
    if entry.kind != RequestKind.OPERATIONAL or entry.year != target_year(entry.kind):
        return set()
    return {
        action
        for action, stages in STAGES.items()
        if entry.status in stages and _permitted(actor, entry, action)
    }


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
    if len({row.resource_id for row in components}) != len(components):
        raise WorkflowConflict("Объедините повторяющиеся ресурсы в одной позиции.")
    if any(row.item.category_id != row.resource.category_id for row in components):
        raise WorkflowConflict("Ресурс и категория позиции не совпадают.")
    submission = _version_events(entry, A.SUBMITTED).order_by("-pk").first()
    snapshot = {
        row["component_id"]: (
            row["resource_id"],
            Decimal(row["quantity"]),
            row["basis"],
        )
        for row in (submission.after_data.get("components", []) if submission else [])
        if "component_id" in row
    }
    if snapshot != {
        row.pk: (row.resource_id, row.requested_qty, row.quantity_basis)
        for row in components
    }:
        raise WorkflowConflict("Состав не совпадает с отправленной версией.")
    return components


def _resource_state(entry, components):
    list(
        Resource.objects.select_for_update()
        .filter(pk__in=[row.resource_id for row in components])
        .order_by("pk"),
    )
    result = []
    for row in components:
        allocation = Allocation.objects.filter(
            department_id=entry.department_id,
            resource_id=row.resource_id,
        ).first()
        if allocation is None:
            raise WorkflowConflict("Нет подтверждённого текущего выделения ресурса.")
        limit = AnnualLimit.objects.filter(
            department_id=entry.department_id,
            resource_id=row.resource_id,
            year=entry.year,
        ).first()
        held = limit.approved_qty if limit else Decimal(0)
        if row.quantity_basis not in QuantityBasis.values:
            raise WorkflowConflict("Не указан смысл количества ресурса.")
        requested = (
            row.requested_qty - allocation.quantity
            if row.quantity_basis == QuantityBasis.TOTAL
            else row.requested_qty
        )
        if requested <= 0:
            raise WorkflowConflict("К выдаче должен быть указан положительный объём.")
        extra = requested - min(requested, max(Decimal(0), held - allocation.quantity))
        result.append((row, allocation, limit, requested, extra))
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
                row.quantity_basis == QuantityBasis.TOTAL
                and row.base_allocated_qty != allocation.quantity
            )
        ):
            raise WorkflowConflict("Не все позиции оценены. Уточните стоимость в ДИТ.")


def _scope_snapshot(states):
    return {
        str(row.pk): [str(value) for value in (allocation.quantity, requested, extra)]
        for row, allocation, _, requested, extra in states
    }


def _approval(entry, actor, states, comment, *, financial):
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
    if financial:
        for row, allocation, limit, quantity, extra in states:
            if not extra:
                continue
            before = limit.approved_qty if limit else Decimal(0)
            after = allocation.quantity + quantity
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


def _check_execution(states):
    pools = {}
    for row, _, _, quantity, extra in states:
        if extra or row.approved_qty != quantity:
            raise WorkflowConflict("Объём изменился. Нужно актуальное согласование.")
        if not row.resource.check_free_balance:
            continue
        pool = ResourceBalance.objects.filter(resource_id=row.resource_id).first()
        if pool is None or pool.quantity < quantity:
            raise WorkflowConflict("Свободный остаток неизвестен или недостаточен.")
        pools[row.pk] = pool
    return pools


def _fulfill(entry, actor, states, pools, comment):
    decision = _version_events(entry, A.APPROVED).latest("pk")
    # Одна точка сериализации нумерации на СУБД с блокировками строк.
    # SQLite сериализует записи через BEGIN IMMEDIATE в настройках.
    Role.objects.select_for_update().get(code=DIT)
    sequence = (
        ResourceOperation.objects.aggregate(last=Max("operation_seq"))["last"] or 0
    )
    operations = []
    for row, allocation, _, quantity, _ in states:
        sequence += 1
        operation = ResourceOperation.objects.create(
            component=row,
            actor=actor,
            decision_event=decision,
            kind=OperationKind.ALLOCATE,
            execution_key=f"provide:{entry.pk}:{entry.version}:{row.pk}",
            operation_seq=sequence,
            quantity=quantity,
        )
        operations.append(operation.pk)
        allocation.quantity += quantity
        allocation.save(update_fields=["quantity"])
        if pool := pools.get(row.pk):
            pool.quantity -= quantity
            pool.save(update_fields=["quantity"])
        row.fulfillment_qty = quantity
        row.save(update_fields=["fulfillment_qty"])
    _event(
        entry,
        actor,
        A.FULFILLED,
        status=S.AWAITING_CONFIRMATION,
        comment=comment,
        operations=operations,
    )


def _price(entry, actor, states, fields):
    row, allocation, _, quantity, _ = next(
        (state for state in states if state[0].pk == fields.get("component")),
        (None,) * 5,
    )
    rate, period, source = (fields.get(key) for key in ("rate", "period", "source"))
    if row is None or rate is None or not source or period not in ("year", "once"):
        raise ValidationError("Укажите компонент, ставку, источник и период оценки.")
    amount = rate * quantity
    if amount >= Decimal("1e16") or amount != amount.quantize(Decimal("0.01")):
        raise ValidationError("Сумма должна помещаться в поле и быть точной до копеек.")
    previous = row.provided_estimate_amount
    row.provided_estimate_amount = amount
    row.provided_estimate_stage = "dit_estimated"
    row.provided_estimate_currency = "RUB"
    row.provided_estimate_period = period
    row.provided_estimate_source = source
    row.base_allocated_qty = allocation.quantity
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
        tariff_currency="RUB",
        tariff_period=period,
        tariff_source=source,
        rate=str(rate),
        unit=row.resource.unit,
    )


@transaction.atomic
def apply_workflow(actor, pk, fields):
    scope = workflow_visible_requests(actor).values("pk")
    entry = Request.objects.select_for_update().filter(pk=pk, pk__in=scope).first()
    if entry is None:
        raise Http404("Заявка не найдена или недоступна.")
    action = fields["action"]
    if not _permitted(actor, entry, action):
        raise PermissionDenied
    if entry.kind != RequestKind.OPERATIONAL or entry.year != target_year(entry.kind):
        raise WorkflowConflict("Действие доступно для предоставления текущего года.")
    if fields["version"] != entry.version:
        raise WorkflowConflict("Версия изменилась. Откройте актуальную карточку.")
    if action == "fulfill":
        fulfilled = _version_events(entry, A.FULFILLED).order_by("-pk").first()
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
    if action in ("return", "fulfill", "estimate") and not comment:
        raise ValidationError("Укажите причину или результат действия.")
    if action == "return":
        _event(entry, actor, A.RETURNED, status=S.REWORK, comment=comment)
        return entry
    if action == "close":
        fulfillment = _version_events(entry, A.FULFILLED).last()
        if fulfillment is None:
            raise WorkflowConflict("Подтверждённое исполнение отсутствует.")
        _event(entry, actor, A.CONFIRMED, status=S.CLOSED, fulfillment=fulfillment.pk)
        return entry

    components = _components(entry)
    states = _resource_state(entry, components)
    if action != "estimate":
        _check_price(entry, states)
    if action == "estimate":
        _price(entry, actor, states, fields)
    elif action == "review":
        if any(state[-1] for state in states):
            if entry.approver_id is None or not has_role(entry.approver, IT_DIRECTOR):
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
            _approval(entry, actor, states, comment, financial=False)
    elif action in ("approve", "approve_item"):
        review = _version_events(entry, A.SENT_TO_APPROVAL).last()
        if review is None or review.after_data.get("checked") != _scope_snapshot(
            states
        ):
            raise WorkflowConflict(
                "Текущие объёмы изменились. Верните заявку на проверку."
            )
        approved = set(
            _version_events(entry, A.ITEM_APPROVED).values_list("item_id", flat=True)
        )
        items = {row.item_id: row.item for row in components}
        if action == "approve_item":
            item_id = fields.get("item")
            if item_id not in items:
                raise ValidationError("Выберите позицию текущей версии.")
            if item_id not in approved:
                _event(
                    entry, actor, A.ITEM_APPROVED, item=items[item_id], comment=comment
                )
        else:
            if not set(items).issubset(approved):
                raise WorkflowConflict("Сначала согласуйте каждую позицию.")
            _approval(entry, actor, states, comment, financial=True)
    else:
        pools = _check_execution(states)
        if action == "start":
            if not _version_events(entry, A.APPROVED).exists():
                raise WorkflowConflict("Нет решения по актуальной версии.")
            _event(entry, actor, A.STARTED, status=S.IN_PROGRESS, comment=comment)
        else:
            _fulfill(entry, actor, states, pools, comment)
    return entry
