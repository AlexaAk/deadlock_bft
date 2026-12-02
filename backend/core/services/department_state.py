import hashlib
import json
from collections import defaultdict
from decimal import Decimal
from uuid import uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

from core.access import DIT, can_edit_state
from core.models import (
    Allocation,
    Department,
    Resource,
    ResourceFormRole,
    ResourceOperation,
    Role,
    StateImport,
    VirtualMachine,
)
from core.services.virtual_machines import VM_FIELDS


class SnapshotConflict(Exception):
    pass


def snapshot_resources():
    excluded = Resource.objects.filter(
        Q(form_role__in=[*VM_FIELDS, ResourceFormRole.VIPNET])
        | Q(category__code__iexact="VIPNET")
        | Q(category__code__iexact="vm")
    ).values("category_id")
    return (
        Resource.objects.filter(
            Q(parent__isnull=True) | Q(parent__is_active=True),
            is_active=True,
            has_variants=False,
        )
        .exclude(category_id__in=excluded)
        .select_related("category", "parent")
    )


def _latest_operation(query):
    return query.aggregate(last=Max("operation_seq"))["last"] or 0


def snapshot_revision(department):
    allocations = department.allocations.order_by("resource_id").values_list(
        "resource_id", "quantity", "state_import_id"
    )
    machines = VirtualMachine.objects.filter(department=department).order_by("pk")
    data = [
        department.pk,
        list(allocations),
        list(machines.values_list("pk", "name", *VM_FIELDS.values())),
        department.state_imports.aggregate(last=Max("pk"))["last"],
        _latest_operation(
            ResourceOperation.objects.filter(
                component__item__request__department=department
            )
        ),
    ]
    return hashlib.sha256(json.dumps(data, cls=DjangoJSONEncoder).encode()).hexdigest()


def _machine_plan(department, rows, resources):
    if not rows:
        return [], {}
    existing = list(
        VirtualMachine.objects.select_for_update()
        .filter(department=department)
        .order_by("pk")
    )
    by_id = {machine.pk: machine for machine in existing}
    names = {machine.name for machine in existing}
    totals, deltas = defaultdict(Decimal), defaultdict(Decimal)
    for machine in existing:
        for field in VM_FIELDS.values():
            totals[field] += getattr(machine, field)
    changes, seen = [], set()
    for row in rows:
        selected = row["machine"]
        machine = by_id.get(selected.pk) if selected else None
        if selected and machine is None:
            raise SnapshotConflict("ВМ изменилась. Откройте актуальную форму.")
        name = machine.name if machine else row["name"]
        if name in seen or (machine is None and name in names):
            raise ValidationError(
                "Имя ВМ повторяется. Для обновления выберите существующую ВМ."
            )
        seen.add(name)
        if row["vcpu"] is None:
            continue
        after = {field: row[field] for field in VM_FIELDS.values()}
        before = (
            {field: getattr(machine, field) for field in after} if machine else None
        )
        if before == after:
            continue
        for field, value in after.items():
            deltas[field] += value - (before[field] if before else 0)
        changes.append((machine, name, before, after))
    amounts = {}
    if changes:
        if set(resources) != set(VM_FIELDS):
            raise ValidationError("Настройте все три ресурса виртуализации в каталоге.")
        allocations = dict(
            department.allocations.filter(
                resource_id__in=resources.values()
            ).values_list("resource_id", "quantity")
        )
        for role, field in VM_FIELDS.items():
            resource_id = resources[role]
            before = allocations.get(resource_id, totals[field])
            if before < totals[field]:
                raise ValidationError(
                    "Учтённый объём меньше суммы ВМ. Сначала сверьте исходные данные."
                )
            after = before + deltas[field]
            if not 0 <= after < Decimal("1e14"):
                raise ValidationError(
                    "Итоговый объём виртуализации вне допустимого диапазона."
                )
            amounts[resource_id] = after
    return changes, amounts


@transaction.atomic
def save_department_state(
    actor, department, *, revision, snapshot_date, reason, rows, machines
):
    if not can_edit_state(actor, department):
        raise PermissionDenied
    if snapshot_date != timezone.localdate():
        raise ValidationError("Для ручного ввода укажите сегодняшнюю дату.")
    resource_ids = [row["resource"].pk for row in rows]
    parent_ids = [
        row["resource"].parent_id for row in rows if row["resource"].parent_id
    ]
    if len(set(resource_ids)) != len(resource_ids):
        raise ValidationError("Один ресурс можно указать только один раз.")
    if machines:
        vm_candidates = list(
            Resource.objects.filter(form_role__in=VM_FIELDS).values_list(
                "pk", flat=True
            )
        )
    else:
        vm_candidates = []
    locked_resources = list(
        Resource.objects.select_for_update()
        .filter(pk__in=resource_ids + parent_ids + vm_candidates)
        .order_by("pk")
    )
    department = Department.objects.select_for_update(no_key=True).get(pk=department.pk)
    if snapshot_revision(department) != revision:
        raise SnapshotConflict("Текущее состояние изменилось. Откройте форму заново.")
    allowed = dict(
        snapshot_resources().filter(pk__in=resource_ids).values_list("pk", "unit")
    )
    if any(allowed.get(row["resource"].pk) != row["resource"].unit for row in rows):
        raise SnapshotConflict("Каталог изменился. Откройте форму заново.")
    vm_resources = {
        row.form_role: row.pk
        for row in locked_resources
        if row.pk in vm_candidates and row.is_active
    }
    machine_changes, quantities = _machine_plan(department, machines, vm_resources)
    quantities.update(
        (row["resource"].pk, row["quantity"])
        for row in rows
        if row["quantity"] is not None
    )
    existing = {
        row.resource_id: row
        for row in department.allocations.filter(resource_id__in=quantities)
    }
    allocation_changes = {
        pk: (existing[pk].quantity if pk in existing else None, value)
        for pk, value in quantities.items()
        if pk not in existing or existing[pk].quantity != value
    }
    if not allocation_changes and not machine_changes:
        raise ValidationError(
            "Нет изменений для сохранения. Пустые количества не меняют данные."
        )

    # Исполнение заявок блокирует ресурсы, ВМ и затем роль в том же порядке.
    Role.objects.select_for_update().filter(code=DIT).first()
    snapshot = StateImport(
        source_batch_key=f"workspace:{uuid4()}",
        source_ref="Ручной ввод в Workspace",
        snapshot_at=timezone.now(),
        covered_through_seq=_latest_operation(ResourceOperation.objects),
        actor=actor,
        department=department,
    )
    audit_machines = []
    for machine, name, before, after in machine_changes:
        if machine is None:
            machine = VirtualMachine.objects.create(
                department=department, name=name, **after
            )
        else:
            for field, value in after.items():
                setattr(machine, field, value)
            machine.save(update_fields=list(after))
        audit_machines.append(
            {"id": machine.pk, "name": name, "before": before, "after": after}
        )
    snapshot.audit = json.loads(
        json.dumps(
            {
                "reason": reason,
                "allocations": {
                    pk: {"before": before, "after": after}
                    for pk, (before, after) in allocation_changes.items()
                },
                "machines": audit_machines,
            },
            cls=DjangoJSONEncoder,
        )
    )
    snapshot.save()
    for resource_id, (_, quantity) in allocation_changes.items():
        Allocation.objects.update_or_create(
            department=department,
            resource_id=resource_id,
            defaults={"quantity": quantity, "state_import": snapshot},
        )
    return snapshot
