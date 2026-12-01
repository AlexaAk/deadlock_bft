from django import forms
from django.db.models import Q

from core.models import (
    AppUser,
    Employee,
    QuantityBasis,
    QuantityBasisRule,
    RequestKind,
    Resource,
)
from core.services.requests import target_year
from core.services.workflow import STAGES


class RequestForm(forms.Form):
    kind = forms.ChoiceField(
        label="Тип обращения",
        choices=[
            ("provide", "Предоставление"),
            (RequestKind.ANNUAL, "Осенний бюджет"),
            (RequestKind.RELEASE, "Освобождение"),
        ],
    )
    year = forms.IntegerField(label="Год", required=False, widget=forms.HiddenInput)
    contact = forms.CharField(label="Контактное лицо", max_length=255, required=False)
    reason = forms.CharField(
        label="Обоснование", max_length=2500, widget=forms.Textarea
    )
    action = forms.ChoiceField(
        choices=[
            ("draft", "Черновик"),
            ("submit", "Подать"),
            ("preview", "Рассчитать"),
        ],
    )
    revision = forms.IntegerField(required=False, min_value=1, widget=forms.HiddenInput)
    exclusion_reason = forms.CharField(
        label="Причина исключения позиций",
        max_length=2500,
        required=False,
    )

    def clean_kind(self):
        kind = self.cleaned_data["kind"]
        return RequestKind.OPERATIONAL if kind == "provide" else kind

    def clean(self):
        data = super().clean()
        if "kind" in data and "year" in data:
            expected = target_year(data["kind"])
            if data["year"] not in (None, expected):
                self.add_error(
                    "year", f"Для этого вида заявки допустим только {expected} год."
                )
            else:
                data["year"] = expected
        return data


class ComponentForm(forms.Form):
    resource = forms.ModelChoiceField(
        label="Ресурс",
        queryset=Resource.objects.filter(is_active=True),
    )
    quantity = forms.DecimalField(
        label="Количество", min_value=0, max_digits=18, decimal_places=4
    )
    basis = forms.ChoiceField(label="Смысл количества", choices=QuantityBasis.choices)

    def clean(self):
        data = super().clean()
        resource = data.get("resource")
        quantity = data.get("quantity")
        basis = data.get("basis")
        if resource and quantity == 0 and resource.category.code.upper() in {"A", "А"}:
            self.add_error("quantity", "Введите положительное количество оборудования.")
        if (
            resource
            and quantity is not None
            and resource.unit.casefold().rstrip(".")
            in {
                "шт",
                "лицензия",
                "сервис",
                "сотрудник",
                "пользователь",
            }
            and quantity != quantity.to_integral_value()
        ):
            self.add_error("quantity", "Введите целое число для этой единицы.")
        if (
            resource
            and basis
            and resource.quantity_basis_rule
            in {
                QuantityBasisRule.TOTAL,
                QuantityBasisRule.ADDITIONAL,
            }
            and basis != resource.quantity_basis_rule
        ):
            self.add_error("basis", resource.get_quantity_basis_rule_display())
        return data


class ComponentFormSet(forms.BaseFormSet):
    def add_fields(self, form, index):
        super().add_fields(form, index)
        form.fields["DELETE"].label = "Исключить позицию"

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        seen = set()
        for form in self:
            if not form.cleaned_data or form.cleaned_data.get("DELETE"):
                continue
            resource = form.cleaned_data["resource"]
            if resource.pk in seen:
                form.add_error("resource", "Этот ресурс уже указан.")
            seen.add(resource.pk)


Components = forms.formset_factory(
    ComponentForm,
    formset=ComponentFormSet,
    extra=0,
    min_num=1,
    validate_min=True,
    max_num=50,
    validate_max=True,
    absolute_max=50,
    can_delete=True,
)


class WorkflowForm(forms.Form):
    action = forms.ChoiceField(choices=[(action, action) for action in STAGES])
    version = forms.IntegerField(min_value=1)
    revision = forms.IntegerField(min_value=1)
    comment = forms.CharField(max_length=2500, required=False, strip=True)
    item = forms.IntegerField(min_value=1, required=False)
    component = forms.IntegerField(min_value=1, required=False)
    rate = forms.DecimalField(
        min_value=0,
        max_digits=18,
        decimal_places=4,
        required=False,
    )
    period = forms.ChoiceField(
        choices=[("year", "Год"), ("once", "Разово")], required=False
    )
    source = forms.CharField(max_length=255, required=False, strip=True)


class EmployeeForm(forms.ModelForm):
    class Meta:
        model = Employee
        fields = ("full_name", "account")

    def __init__(self, *args, department_id, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["account"].queryset = AppUser.objects.filter(
            department_id=department_id,
        ).filter(Q(employee__isnull=True) | Q(pk=self.instance.account_id))
        self.fields["account"].label_from_instance = lambda account: account.username
