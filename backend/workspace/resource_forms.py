from itertools import groupby

from django import forms
from django.core.validators import RegexValidator
from django.forms.models import ModelChoiceIterator
from django.utils import timezone

from core.models import Resource, Tariff, VirtualMachine
from core.services.department_state import snapshot_resources
from core.services.virtual_machines import VM_FIELDS


class CatalogResourceForm(forms.ModelForm):
    class Meta:
        model = Resource
        fields = ("category", "name", "unit", "has_variants")
        labels = {"has_variants": "У объекта есть варианты"}

    def __init__(self, *args, parent=None, **kwargs):
        super().__init__(*args, **kwargs)
        if "category" in self.fields:
            self.fields["category"].label_from_instance = lambda category: (
                "Разовые обязательные обновления"
                if category.code.upper() == "VIPNET" else category.name
            )
        self.fields["unit"].widget.attrs["list"] = "catalog-unit-suggestions"
        self.unit_suggestions = list(Resource.objects.exclude(unit="").values_list(
            "unit", flat=True).distinct().order_by("unit"))
        self.previous_category = self.instance.category_id
        self.previous_unit = self.instance.unit
        if parent is not None:
            self.instance.parent = parent
            self.instance.category = parent.category
            if not self.instance.pk:
                self.instance.quantity_basis_rule = parent.quantity_basis_rule
                self.instance.check_free_balance = parent.check_free_balance
                self.instance.release_allowed = parent.release_allowed
            del self.fields["category"]
            del self.fields["has_variants"]

    def clean(self):
        data = super().clean()
        if not self.instance.pk:
            return data
        used = (
            self.instance.form_role
            or self.instance.tariffs.exists()
            or self.instance.allocations.exists()
            or self.instance.annual_limits.exists()
            or self.instance.request_components.exists()
            or self.instance.resourcehistory_set.exists()
            or hasattr(self.instance, "balance")
        )
        if used and data.get("unit", self.previous_unit) != self.previous_unit:
            self.add_error("unit", "У используемого ресурса единица уже зафиксирована.")
        category = data.get("category")
        if used and category and category.pk != self.previous_category:
            self.add_error(
                "category", "У используемого ресурса категория зафиксирована."
            )
        return data


class CatalogTariffForm(forms.ModelForm):
    rate = forms.DecimalField(
        label="Ставка",
        min_value=0,
        max_digits=18,
        decimal_places=4,
        required=False,
        localize=True,
        widget=forms.TextInput(attrs={"inputmode": "decimal"}),
    )
    currency = forms.CharField(
        label="Валюта",
        max_length=3,
        validators=[
            RegexValidator(r"\A[A-Z]{3}\Z", "Укажите код из трёх букв, например RUB.")
        ],
        initial="RUB",
        required=False,
    )
    billing_period = forms.ChoiceField(
        label="Период",
        choices=(
            ("", "Выберите период"),
            ("once", "Разово"),
            ("year", "За год"),
            ("month", "За месяц"),
        ),
        required=False,
    )
    source_ref = forms.CharField(label="Основание", max_length=255)

    class Meta:
        model = Tariff
        fields = (
            "rate",
            "currency",
            "billing_period",
            "valid_from",
            "valid_to",
            "source_ref",
        )
        widgets = {
            "valid_from": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "valid_to": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def clean(self):
        data = super().clean()
        start, end = data.get("valid_from"), data.get("valid_to")
        if start and start < timezone.localdate():
            self.add_error(
                "valid_from", "Новая версия не может вступить в силу задним числом."
            )
        if start and end and end < start:
            self.add_error("valid_to", "Конец действия не может предшествовать началу.")
        if "rate" in data and data["rate"] is not None:
            for field in ("currency", "billing_period"):
                if data.get(field) == "":
                    self.add_error(field, "Укажите значение для новой ставки.")
        elif end:
            self.add_error(
                "valid_to", "Для прекращения действия укажите только дату начала."
            )
        return data


class SnapshotForm(forms.Form):
    revision = forms.CharField(widget=forms.HiddenInput, max_length=64)
    snapshot_date = forms.DateField(
        label="Дата состояния",
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    reason = forms.CharField(label="Основание", max_length=255)

    def clean_snapshot_date(self):
        value = self.cleaned_data["snapshot_date"]
        if value != timezone.localdate():
            raise forms.ValidationError("Для ручного ввода укажите сегодняшнюю дату.")
        return value


class SnapshotResourceChoice(forms.ModelChoiceField):
    class CategoryChoices(ModelChoiceIterator):
        def __iter__(self):
            if self.field.empty_label is not None:
                yield "", self.field.empty_label
            for category, resources in groupby(self.queryset, lambda row: row.category):
                yield category.name, [self.choice(resource) for resource in resources]

    iterator = CategoryChoices

    def label_from_instance(self, resource):
        parent = f"{resource.parent.name} → " if resource.parent_id else ""
        return f"{parent}{resource.name} ({resource.unit})"


def quantity_field(label):
    return forms.DecimalField(
        label=label,
        min_value=0,
        max_digits=18,
        decimal_places=4,
        required=False,
        localize=True,
        widget=forms.TextInput(attrs={"inputmode": "decimal"}),
    )


class SnapshotRowForm(forms.Form):
    resource = SnapshotResourceChoice(
        Resource.objects.none(), label="Категория / объект / вариант"
    )
    quantity = quantity_field("Количество")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["resource"].queryset = snapshot_resources()

    def clean(self):
        data = super().clean()
        resource, quantity = data.get("resource"), data.get("quantity")
        if (
            resource
            and quantity is not None
            and resource.unit.casefold().rstrip(".")
            in {
                "шт",
                "штука",
                "штук",
                "комплект",
                "лицензия",
                "сотрудник",
                "публикация",
            }
            and quantity != quantity.to_integral_value()
        ):
            self.add_error("quantity", "Для этой единицы укажите целое количество.")
        return data


class SnapshotMachineForm(forms.Form):
    machine = forms.ModelChoiceField(
        VirtualMachine.objects.none(),
        label="Существующая ВМ",
        required=False,
        empty_label="Новая ВМ",
    )
    name = forms.CharField(label="Имя новой ВМ", required=False, max_length=160)
    vcpu = quantity_field("vCPU")
    ram = quantity_field("RAM, ГБ")
    hdd = quantity_field("HDD, ГБ")

    def __init__(self, *args, department, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["machine"].queryset = VirtualMachine.objects.filter(
            department=department
        )

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        machine = data["machine"]
        if not (machine or data["name"]):
            self.add_error("name", "Выберите существующую ВМ или укажите имя новой.")
        if machine and data["name"]:
            self.add_error("name", "Имя здесь указывается только для новой ВМ.")
        values = [data[field] for field in VM_FIELDS.values()]
        if all(value is None for value in values):
            return data
        if None in values or (0 in values and any(values)):
            raise forms.ValidationError(
                "Для ВМ укажите все три параметра: положительные или все нули."
            )
        return data


SnapshotRows = forms.formset_factory(
    SnapshotRowForm, can_delete=True, max_num=200, validate_max=True
)
SnapshotMachines = forms.formset_factory(
    SnapshotMachineForm, can_delete=True, max_num=200, validate_max=True
)
