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

ACCOUNT_UNAVAILABLE = "Логин уже занят или недоступен. Выберите другой."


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


class ResourceSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, **kwargs):
        option = super().create_option(name, value, label, selected, index, **kwargs)
        if value and value.instance.category.code.upper() in {"A", "А"}:
            option["attrs"]["data-equipment"] = ""
        return option


class ComponentForm(forms.Form):
    resource = forms.ModelChoiceField(
        label="Ресурс",
        queryset=Resource.objects.filter(is_active=True).select_related("category"),
        widget=ResourceSelect,
    )
    quantity = forms.DecimalField(
        label="Количество", min_value=0, max_digits=18, decimal_places=4
    )
    basis = forms.ChoiceField(label="Смысл количества", choices=QuantityBasis.choices)
    recipients = forms.ModelMultipleChoiceField(
        label="Получатели оборудования",
        queryset=Employee.objects.none(),
        required=False,
        help_text="Необязательно. Выберите сотрудников своего подразделения.",
    )

    def __init__(self, *args, department_id, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["recipients"].queryset = Employee.objects.filter(
            department_id=department_id
        )

    def clean(self):
        data = super().clean()
        resource = data.get("resource")
        quantity = data.get("quantity")
        basis = data.get("basis")
        if (
            resource
            and data.get("recipients")
            and resource.category.code.upper() not in {"A", "А"}
        ):
            self.add_error(
                "recipients", "Получатели указываются только для оборудования."
            )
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
    revision = forms.IntegerField(required=False, min_value=1, widget=forms.HiddenInput)
    creation_token = forms.UUIDField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Employee
        fields = ("full_name", "account")
        error_messages = {
            "account": {
                "unique": ACCOUNT_UNAVAILABLE,
                "invalid_choice": ACCOUNT_UNAVAILABLE,
            }
        }

    def __init__(self, *args, department_id, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["revision"].required = bool(self.instance.pk)
        self.fields["account"].empty_label = (
            "Не изменять связь" if self.instance.pk else "Без привязки"
        )
        self.initial["account"] = None
        self.fields["account"].queryset = AppUser.objects.filter(
            department_id=department_id,
        ).filter(
            Q(employee__isnull=True, is_active=True) | Q(pk=self.instance.account_id)
        )
        self.fields["account"].label_from_instance = lambda account: account.username

    def clean_account(self):
        account = self.cleaned_data["account"]
        if account is None and self.instance.account_id:
            return self.instance.account
        return account
