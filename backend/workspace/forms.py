import re
from decimal import Decimal, InvalidOperation

from django import forms

from workspace.demo import DEPARTMENTS, OBJECTS

PRICE_RE = re.compile(r"^\d{1,12}([.,]\d{1,2})?$")


class NewRequestForm(forms.Form):
    request_type = forms.ChoiceField(
        label="Тип обращения",
        choices=[
            ("provide", "Предоставление"),
            ("release", "Освобождение"),
            ("annual", "Годовой план"),
        ],
        initial="provide",
    )
    title = forms.CharField(label="Название заявки", max_length=160)
    dept = forms.ChoiceField(
        label="Подразделение",
        choices=[(dept, dept) for dept in DEPARTMENTS],
    )
    contact = forms.CharField(label="Контактное лицо", max_length=120)
    year = forms.IntegerField(label="Год планирования", min_value=2026, max_value=2100)
    desired_date = forms.DateField(
        label="Желаемая дата исполнения",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    why = forms.CharField(
        label="Обоснование",
        max_length=2500,
        widget=forms.Textarea(attrs={"rows": 4}),
    )
    comment = forms.CharField(
        label="Комментарий согласующему",
        max_length=1500,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )


class SnapshotAllocationForm(forms.Form):
    current = forms.IntegerField(label="Выделено", min_value=0)
    approved = forms.IntegerField(label="Согласовано на год", min_value=0)


class SnapshotPoolForm(forms.Form):
    free_vcpu = forms.IntegerField(label="vCPU", min_value=0)
    free_ram = forms.IntegerField(label="RAM, Gb*", min_value=0)
    free_hdd = forms.IntegerField(label="HDD, Gb*", min_value=0)


class PriceVariantForm(forms.Form):
    object_index = forms.IntegerField(min_value=0, max_value=len(OBJECTS) - 1)
    variant_index = forms.IntegerField(required=False, min_value=0)
    name = forms.CharField(label="Название варианта", max_length=120)
    price = forms.CharField(label="Цена", required=False, max_length=32)

    def clean_price(self):
        raw = self.cleaned_data["price"].strip().replace(",", ".")
        if raw == "":
            return ""
        if not PRICE_RE.match(raw):
            raise forms.ValidationError(
                "Введите неотрицательное число, не более 2 знаков после запятой."
            )
        return raw


def parse_request_rows(post, request_type):
    rows = []
    errors = []
    for index in range(50):
        object_key = f"object_{index}"
        if object_key not in post:
            continue
        try:
            object_index = int(post[object_key])
        except (TypeError, ValueError):
            errors.append(f"Позиция {index + 1}: выберите ресурс.")
            continue
        if object_index < 0 or object_index >= len(OBJECTS):
            errors.append(f"Позиция {index + 1}: неизвестный ресурс.")
            continue

        try:
            qty = int(post.get(f"qty_{index}", ""))
        except (TypeError, ValueError):
            errors.append(f"Позиция {index + 1}: количество должно быть целым числом.")
            continue
        if qty < 0:
            errors.append(
                f"Позиция {index + 1}: количество не может быть отрицательным."
            )
            continue

        basis = post.get(f"basis_{index}", "add")
        if basis not in {"add", "total"}:
            basis = "add"
        if request_type != "annual":
            basis = "add"
        if qty == 0 and not (request_type == "annual" and basis == "total"):
            errors.append(f"Позиция {index + 1}: количество должно быть больше нуля.")
            continue

        price_raw = post.get(f"price_{index}", "").strip().replace(",", ".")
        pending = f"pending_{index}" in post
        if pending or price_raw == "":
            price = None
        else:
            if not PRICE_RE.match(price_raw):
                errors.append(
                    f"Позиция {index + 1}: цена должна быть неотрицательным числом "
                    "не более чем с двумя знаками после запятой."
                )
                continue
            try:
                price = Decimal(price_raw)
            except InvalidOperation:
                errors.append(f"Позиция {index + 1}: не удалось разобрать цену.")
                continue

        category, name, unit = OBJECTS[object_index]
        if price is None:
            cost = None
        elif object_index in (18, 19):
            cost = price
        else:
            cost = price * qty

        if request_type == "annual" and basis == "total":
            basis_label = "Общий"
        elif request_type == "release":
            basis_label = "Освобождение"
        else:
            basis_label = "Дополнительный"

        rows.append(
            {
                "category": category,
                "resource": name,
                "object_index": object_index,
                "unit": unit,
                "qty": qty,
                "basis": basis_label,
                "price": None if price is None else str(price),
                "cost": None if cost is None else str(cost),
            }
        )

    if not rows and not errors:
        errors.append("Добавьте хотя бы одну позицию.")
    return rows, errors
