from django.core.exceptions import ValidationError

from core.models import ResourceFormRole

VM_FIELDS = {
    ResourceFormRole.VM_CPU: "vcpu",
    ResourceFormRole.VM_RAM: "ram",
    ResourceFormRole.VM_HDD: "hdd",
}


def configuration_after(machine, deltas, *, release):
    if release and (machine is None or not machine.vcpu):
        raise ValidationError("Выберите действующую ВМ своего подразделения.")
    if machine is not None and not machine.vcpu:
        raise ValidationError("Эта ВМ уже освобождена.")
    values = {}
    for role, field in VM_FIELDS.items():
        current = getattr(machine, field) if machine is not None else 0
        delta = deltas.get(role, 0)
        values[field] = current - delta if release else current + delta
    if not (
        all(0 < value < 10**14 for value in values.values())
        or (release and all(value == 0 for value in values.values()))
    ):
        raise ValidationError(
            "Итоговые CPU, RAM и HDD должны быть положительными; "
            "при полном освобождении все три равны нулю."
        )
    return values
