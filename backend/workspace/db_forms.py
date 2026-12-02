from unicodedata import category

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.forms.models import ModelChoiceIterator
from django.utils import timezone

from core.models import (
    AppUser,
    Category,
    Employee,
    QuantityBasis,
    QuantityBasisRule,
    RequestKind,
    Resource,
    ResourceFormRole,
    ResourceHistory,
    VirtualMachine,
)
from core.services.requests import retained_position, target_year
from core.services.virtual_machines import VM_FIELDS, configuration_after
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
    title = forms.CharField(label="Название заявки (обязательно)", max_length=160)
    contact = forms.ModelChoiceField(
        label="Контактное лицо",
        queryset=Employee.objects.none(),
        empty_label="Выберите сотрудника",
        required=False,
        help_text="Можно выбрать другого сотрудника своего подразделения.",
        error_messages={"invalid_choice": "Выберите сотрудника своего подразделения."},
    )
    desired_date = forms.DateField(
        label="Желаемая дата исполнения",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        help_text="Плановая дата. Она не определяет период оплаты.",
        required=False,
    )
    reason = forms.CharField(
        label="Обоснование", max_length=2500, widget=forms.Textarea(attrs={"rows": 3})
    )
    action = forms.ChoiceField(
        choices=[
            ("draft", "Черновик"),
            ("submit", "Подать"),
            ("preview", "Проверить перед отправкой"),
            ("totals", "Обновить итог"),
        ],
    )
    revision = forms.IntegerField(required=False, min_value=1, widget=forms.HiddenInput)
    exclusion_reason = forms.CharField(
        label="Причина исключения позиций",
        max_length=2500,
        required=False,
    )

    def __init__(self, *args, department_id, **kwargs):
        super().__init__(*args, **kwargs)
        if self.is_bound and self.data.get("action") == "totals":
            self.fields["title"].required = False
        self.fields["contact"].queryset = Employee.objects.filter(
            department_id=department_id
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


class MachineChoices(ModelChoiceIterator):
    def __iter__(self):
        yield from super().__iter__()
        yield "new", "Новая"


class MachineChoiceField(forms.ModelChoiceField):
    iterator = MachineChoices

    def to_python(self, value):
        return value if value == "new" else super().to_python(value)


class ComponentForm(forms.Form):
    category = forms.ModelChoiceField(
        label="Категория",
        queryset=Category.objects.all(),
        required=False,
        empty_label="Выберите категорию",
    )
    object = forms.ModelChoiceField(
        label="Объект / ресурс",
        queryset=Resource.objects.filter(is_active=True, parent__isnull=True),
        required=False,
        empty_label="Выберите объект",
    )
    resource = forms.ModelChoiceField(
        label="Ресурс",
        empty_label="Выберите объект или вариант",
        queryset=Resource.objects.filter(
            Q(parent__isnull=True) | Q(parent__is_active=True), is_active=True
        ).select_related("category", "parent"),
    )
    quantity = forms.DecimalField(
        label="Количество", min_value=0, max_digits=18, decimal_places=4, required=False
    )
    basis = forms.ChoiceField(
        choices=QuantityBasis.choices, required=False, widget=forms.HiddenInput
    )
    alternative = forms.CharField(
        label="Опишите, что нужно купить",
        max_length=2500,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    quarter = forms.ChoiceField(
        label="Предполагаемый квартал закупки",
        required=False,
        error_messages={
            "invalid_choice": "Выберите квартал, который ещё не закончился."
        },
    )
    virtual_machine = MachineChoiceField(
        label="Виртуальная машина",
        queryset=VirtualMachine.objects.none(),
        required=False,
        empty_label="Выберите ВМ",
    )
    vm_name = forms.CharField(label="Имя новой ВМ", max_length=160, required=False)
    vcpu = forms.DecimalField(
        label="vCPU", min_value=0, max_digits=18, decimal_places=4, required=False
    )
    ram = forms.DecimalField(
        label="RAM, ГБ", min_value=0, max_digits=18, decimal_places=4, required=False
    )
    hdd = forms.DecimalField(
        label="HDD, ГБ", min_value=0, max_digits=18, decimal_places=4, required=False
    )
    llm_users = forms.IntegerField(
        label="Число сотрудников",
        min_value=1,
        max_value=10**14 - 1,
        required=False,
    )
    llm_tokens = forms.IntegerField(
        label="Токенов в день на сотрудника",
        min_value=1,
        max_value=10**14 - 1,
        required=False,
    )
    scenario = forms.CharField(
        label="Сценарий использования / ожидаемая экономия",
        max_length=2500,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    recipients = forms.ModelMultipleChoiceField(
        label="Получатели оборудования",
        queryset=Employee.objects.none(),
        required=False,
        help_text=(
            "Если указываете получателей, выберите по одному сотруднику "
            "своего отдела на единицу."
        ),
        error_messages={"invalid_choice": "Выберите сотрудника своего подразделения."},
    )

    def __init__(
        self, *args, department_id, kind, validate_recipient_count=False, **kwargs
    ):
        super().__init__(*args, **kwargs)
        self.department_id = department_id
        self.kind = kind
        self.validate_recipient_count = validate_recipient_count
        today = timezone.localdate()
        year = today.year + (kind == RequestKind.ANNUAL)
        first_quarter = (today.month - 1) // 3 + 1 if year == today.year else 1
        quarter = self.fields["quarter"]
        allowed = set(range(first_quarter, 5))
        if self.initial.get("request_year") == year and self.initial.get("quarter"):
            previous = int(self.initial["quarter"])
            allowed.add(previous)
            quarter.widget.attrs.update(
                {"data-previous-year": year, "data-previous-quarter": previous}
            )
        quarter.choices = [("", "Не указан")] + [
            (str(q), f"{q} квартал" + (" (ранее выбран)" if q < first_quarter else ""))
            for q in sorted(allowed)
        ]
        self.fields["recipients"].queryset = Employee.objects.filter(
            department_id=department_id
        )
        self.fields["virtual_machine"].queryset = VirtualMachine.objects.filter(
            department_id=department_id, vcpu__gt=0
        )
        for name in ("quantity", "vcpu", "ram", "hdd", "llm_users", "llm_tokens"):
            field = self.fields[name]
            input_mode = (
                "decimal" if isinstance(field, forms.DecimalField) else "numeric"
            )
            field.widget = forms.TextInput(attrs={"inputmode": input_mode})
            field.localize = input_mode == "decimal"

    def _resource_components(self, values, category):
        resources = {
            resource.form_role: resource
            for resource in Resource.objects.filter(
                is_active=True, category=category, form_role__in=values
            )
        }
        if resources.keys() != values.keys():
            self.add_error("resource", "Не все параметры настроены в каталоге.")
            return []
        return [
            {
                "resource": resources[role],
                "quantity": quantity,
                "basis": QuantityBasis.ADDITIONAL,
            }
            for role, quantity in values.items()
            if quantity
        ]

    def _virtual_components(self, data, resource):
        if data.get("DELETE"):
            return []
        release = self.kind == RequestKind.RELEASE
        machine = data.get("virtual_machine")
        new = machine == "new"
        name = data.get("vm_name")
        if new:
            data["virtual_machine"] = machine = None
        if (new and release) or (not new and not machine):
            self.add_error("virtual_machine", "Выберите существующую или новую ВМ.")
        if new and not name:
            self.add_error("vm_name", "Укажите имя новой ВМ.")
        if (
            new
            and name
            and VirtualMachine.objects.filter(
                department_id=self.department_id, name=name
            ).exists()
        ):
            self.add_error("vm_name", "В подразделении уже есть ВМ с таким именем.")
        deltas = {role: data.get(field) or 0 for role, field in VM_FIELDS.items()}
        if not any(deltas.values()):
            self.add_error(None, "Укажите изменение хотя бы одного параметра ВМ.")
        if not self.errors:
            try:
                configuration_after(machine, deltas, release=release)
            except ValidationError as error:
                self.add_error(None, error)
        data["form_data"] = {"vm_name": name} if new and name else {}
        return self._resource_components(deltas, resource.category)

    def _llm_components(self, data, resource):
        if self.kind == RequestKind.RELEASE:
            self.add_error("resource", "Этот ресурс нельзя освободить.")
        for field in ("llm_users", "llm_tokens"):
            if not data.get(field):
                self.add_error(field, "Введите положительное целое число.")
        data["form_data"] = {"scenario": data.get("scenario", "")}
        components = self._resource_components(
            {
                ResourceFormRole.LLM_USERS: data.get("llm_users"),
                ResourceFormRole.LLM_TOKENS: data.get("llm_tokens"),
            },
            resource.category,
        )
        if self.kind == RequestKind.ANNUAL:
            for component in components:
                component["basis"] = QuantityBasis.TOTAL
        return components

    def clean(self):
        if self.initial.get("locked_item"):
            return retained_position(self.initial["locked_item"])
        data = super().clean()
        resource = data.get("resource")
        quantity = data.get("quantity")
        basis = data.get("basis")
        if not resource or data.get("DELETE"):
            return data
        equipment = resource.category.code.upper() in {"A", "А"}
        recipients = data.get("recipients")
        if recipients and not equipment:
            self.add_error(
                "recipients", "Получатели указываются только для оборудования."
            )
        selected_category = data.get("category")
        selected_object = data.get("object")
        if (
            selected_category
            and selected_category.pk != resource.category_id
            or selected_object
            and selected_object.pk != (resource.parent_id or resource.pk)
        ):
            self.add_error(
                "resource", "Объект или вариант не относится к выбранной категории."
            )
        if resource.form_role in (ResourceFormRole.VM_CPU, ResourceFormRole.LLM_USERS):
            data["components"] = (
                self._virtual_components(data, resource)
                if resource.form_role == ResourceFormRole.VM_CPU
                else self._llm_components(data, resource)
            )
            return data
        if resource.form_role in (
            ResourceFormRole.VM_RAM,
            ResourceFormRole.VM_HDD,
            ResourceFormRole.LLM_TOKENS,
        ):
            self.add_error("resource", "Выберите объект через его категорию.")
            return data
        if data.get("virtual_machine"):
            self.add_error("resource", "Выбранный объект не является ВМ.")
        if resource.has_variants and (
            not data.get("alternative") or self.kind == RequestKind.RELEASE
        ):
            self.add_error(
                "alternative", "Выберите вариант или опишите, что нужно купить."
            )
        if resource.form_role == ResourceFormRole.VIPNET:
            quantity = 1
        if quantity is None and "quantity" not in self.errors:
            self.add_error("quantity", "Укажите количество.")
        if not basis:
            basis = (
                resource.quantity_basis_rule
                if resource.quantity_basis_rule in QuantityBasis.values
                else QuantityBasis.TOTAL
                if self.kind == RequestKind.ANNUAL
                else QuantityBasis.ADDITIONAL
            )
        data["quantity"] = quantity
        data["basis"] = basis
        data["form_data"] = {}
        if (
            data.get("quarter")
            and self.kind != RequestKind.RELEASE
            and (equipment or resource.category.code in {"SW", "G"})
        ):
            data["form_data"]["quarter"] = data["quarter"]
        if resource.has_variants and data.get("alternative"):
            data["form_data"]["alternative"] = data["alternative"]
        if resource.form_role == ResourceFormRole.WAF:
            history = ResourceHistory.objects.filter(
                department_id=self.department_id,
                resource=resource,
                year=target_year(self.kind) - 1,
            ).first()
            if history:
                data["form_data"]["waf_history"] = {
                    "year": history.year,
                    "quantity": history.quantity,
                }
        if (
            self.validate_recipient_count
            and equipment
            and recipients
            and quantity is not None
            and quantity > 0
            and quantity == quantity.to_integral_value()
            and len(recipients) != quantity
        ):
            self.add_error(
                "recipients",
                f"Указано единиц: {int(quantity)}. "
                f"Выбрано получателей: {len(recipients)}. "
                "Выберите по одному получателю на единицу или снимите выбор.",
            )
        if quantity == 0 and (equipment or resource.form_role == ResourceFormRole.WAF):
            self.add_error("quantity", "Введите положительное количество.")
        if (
            resource
            and quantity is not None
            and (
                equipment
                or resource.unit.casefold().rstrip(".")
                in {
                    "шт",
                    "лицензия",
                    "сервис",
                    "сотрудник",
                    "пользователь",
                }
            )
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
        if form.initial.get("locked_item"):
            form.fields.clear()

    def clean(self):
        super().clean()
        seen = set()
        for form in self:
            if form.errors or not form.cleaned_data or form.cleaned_data.get("DELETE"):
                continue
            data = form.cleaned_data
            if machine := data.get("virtual_machine"):
                identity = ("vm", machine.pk)
            elif name := data.get("form_data", {}).get("vm_name"):
                identity = ("new_vm", name)
            else:
                continue
            if identity in seen:
                form.add_error(
                    "virtual_machine" if "virtual_machine" in form.fields else None,
                    "Для одной ВМ допустима одна позиция.",
                )
            seen.add(identity)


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

    def __init__(self, *args, department_id, allow_account=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.allow_account = allow_account
        if not allow_account:
            self.fields["account"].widget = forms.HiddenInput()
        self.fields["revision"].required = bool(self.instance.pk)
        self.fields["account"].empty_label = (
            "Не изменять связь" if self.instance.pk else "Без привязки"
        )
        self.initial["account"] = None
        self.fields["account"].queryset = AppUser.objects.filter(
            department_id=department_id,
            employee__isnull=True,
            is_active=True,
        )
        self.fields["account"].label_from_instance = lambda account: account.username
        self.fields["account"].help_text = (
            "Созданные активные аккаунты подразделения, ещё не привязанные к сотрудникам."
        )

    def clean_full_name(self):
        name = " ".join(self.cleaned_data["full_name"].split())
        if not any(char.isalpha() for char in name) or any(
            not (category(char).startswith(("L", "M")) or char in " -‐‑'’.")
            for char in name
        ):
            raise ValidationError(
                "Укажите ФИО буквами, без цифр. Можно использовать дефис и апостроф.",
                code="invalid_name",
            )
        return name

    def clean_account(self):
        account = self.cleaned_data["account"]
        if not self.allow_account and account is not None:
            raise ValidationError("Привязка логина недоступна для вашей роли.")
        if account is None and self.instance.account_id:
            return self.instance.account
        return account
