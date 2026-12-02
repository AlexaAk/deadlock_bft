"""Доменные модели БФТ.

Схема соответствует логической модели данных, переданной 01.12.2026.
Бизнес-правила переходов, расчёта стоимости и резервирования здесь не
реализуются: модели хранят данные и целостность связей.
"""

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin, UserManager
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class RequestStatus(models.TextChoices):
    DRAFT = "draft", "Черновик"
    ON_REVIEW = "on_review", "На проверке"
    REWORK = "rework", "На доработке"
    ON_APPROVAL = "on_approval", "На согласовании"
    APPROVED = "approved", "Утверждена"
    IN_PROGRESS = "in_progress", "В исполнении"
    AWAITING_CONFIRMATION = "awaiting_confirmation", "Ожидает подтверждения"
    CLOSED = "closed", "Закрыта"
    REJECTED = "rejected", "Отклонена"
    OBSOLETE = "obsolete", "Утратила актуальность"
    CANCELLED = "cancelled", "Отменена"


class RequestKind(models.TextChoices):
    ANNUAL = "annual", "Годовая"
    OPERATIONAL = "operational", "Оперативная"
    RELEASE = "release", "Освобождение"


class QuantityBasis(models.TextChoices):
    TOTAL = "total", "Общий объём"
    ADDITIONAL = "additional", "Дополнительный объём"


class QuantityBasisRule(models.TextChoices):
    TOTAL = "total", "Только общий объём"
    ADDITIONAL = "additional", "Только дополнительный объём"
    CHOICE = "choice", "Выбор общего или дополнительного объёма"


class CostMethod(models.TextChoices):
    TARIFF = "tariff", "По тарифу"
    MANUAL = "manual", "Ручная оценка"


class OperationKind(models.TextChoices):
    ALLOCATE = "allocate", "Выделение"
    RELEASE = "release", "Освобождение"
    ADJUST = "adjust", "Корректировка"


class RequestAction(models.TextChoices):
    CREATED = "created", "Создана"
    EDITED = "edited", "Черновик изменён"
    SUBMITTED = "submitted", "Подана"
    RETURNED = "returned", "Возвращена на доработку"
    SENT_TO_APPROVAL = "sent_to_approval", "Направлена на согласование"
    APPROVED = "approved", "Согласована"
    REJECTED = "rejected", "Отклонена"
    STARTED = "started", "Передана в исполнение"
    FULFILLED = "fulfilled", "Факт зафиксирован"
    CONFIRMED = "confirmed", "Получение подтверждено"
    CLOSED = "closed", "Закрыта"
    CANCELLED = "cancelled", "Отменена"
    RELEASED = "released", "Освобождена"
    ITEM_APPROVED = "item_approved", "Позиция согласована"
    ITEM_REJECTED = "item_rejected", "Позиция отклонена"
    PRICE_ESTIMATED = "price_estimated", "Стоимость уточнена ДИТ"
    CANCELLATION_REQUESTED = "cancellation_requested", "Запрошена отмена"
    ITEM_NOTE = "item_note", "Замечание к позиции"
    ITEM_EXCLUDED = "item_excluded", "Позиция исключена автором"


class Department(models.Model):
    name = models.CharField("наименование", max_length=255)

    class Meta:
        db_table = "department"
        ordering = ["name"]
        verbose_name = "подразделение"
        verbose_name_plural = "подразделения"

    def __str__(self) -> str:
        return self.name


class Role(models.Model):
    code = models.CharField("код", max_length=50, unique=True)
    name = models.CharField("наименование", max_length=255)

    class Meta:
        db_table = "role"
        ordering = ["code"]
        verbose_name = "роль"
        verbose_name_plural = "роли"

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"


class AppUser(AbstractBaseUser, PermissionsMixin):
    """Пользователь приложения.

    Доменная модель app_user совмещает учётную запись и сотрудника.
    Служебные поля аутентификации добавляет Django.
    """

    username = models.CharField("логин", max_length=150, unique=True)
    email = models.EmailField("email", blank=True)
    display_name = models.CharField("отображаемое имя", max_length=255)
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="users",
        verbose_name="подразделение",
    )
    is_staff = models.BooleanField("доступ в админку", default=False)
    is_active = models.BooleanField("активен", default=True)
    date_joined = models.DateTimeField("дата регистрации", default=timezone.now)
    roles = models.ManyToManyField(
        Role,
        through="UserRole",
        related_name="users",
        verbose_name="роли",
    )

    objects = UserManager()

    EMAIL_FIELD = "email"
    USERNAME_FIELD = "username"
    REQUIRED_FIELDS = ["display_name", "department"]

    class Meta:
        db_table = "app_user"
        ordering = ["display_name"]
        verbose_name = "пользователь"
        verbose_name_plural = "пользователи"

    def __str__(self) -> str:
        return self.display_name

    def get_full_name(self) -> str:
        return self.display_name

    def get_short_name(self) -> str:
        return self.display_name


class UserRole(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="user_roles",
        verbose_name="пользователь",
    )
    role = models.ForeignKey(
        Role,
        on_delete=models.PROTECT,
        related_name="user_roles",
        verbose_name="роль",
    )

    class Meta:
        db_table = "user_role"
        verbose_name = "роль пользователя"
        verbose_name_plural = "роли пользователей"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "role"],
                name="uq_user_role_user_role",
            )
        ]

    def __str__(self) -> str:
        return f"{self.user} — {self.role}"


class Employee(models.Model):
    full_name = models.CharField("ФИО", max_length=255)
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    revision = models.PositiveIntegerField(default=1, editable=False)
    creation_token = models.UUIDField(null=True, unique=True, editable=False)
    account = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name="Логин",
    )

    class Meta:
        ordering = ["full_name", "pk"]

    def __str__(self):
        return self.full_name


class Category(models.Model):
    code = models.CharField("код", max_length=50, unique=True)
    name = models.CharField("наименование", max_length=255)

    class Meta:
        db_table = "category"
        ordering = ["code"]
        verbose_name = "категория"
        verbose_name_plural = "категории"

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"


class ResourceFormRole(models.TextChoices):
    VM_CPU = "vm_cpu", "vCPU"
    VM_RAM = "vm_ram", "RAM"
    VM_HDD = "vm_hdd", "HDD"
    WAF = "waf", "WAF"
    VIPNET = "vipnet", "VipNet"
    LLM_USERS = "llm_users", "Сотрудники LLM"
    LLM_TOKENS = "llm_tokens", "Токены LLM"


class Resource(models.Model):
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="resources",
        verbose_name="категория",
    )
    name = models.CharField("наименование", max_length=255)
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="variants",
        verbose_name="объект каталога",
    )
    has_variants = models.BooleanField("выбор варианта", default=False)
    form_role = models.CharField(
        "поле формы заявки", max_length=20, choices=ResourceFormRole.choices, blank=True
    )
    unit = models.CharField("единица измерения", max_length=50)
    quantity_basis_rule = models.CharField(
        "правило базиса количества",
        max_length=16,
        choices=QuantityBasisRule.choices,
        blank=True,
        default="",
    )
    check_free_balance = models.BooleanField(
        "проверять свободный остаток",
        default=True,
    )
    release_allowed = models.BooleanField("допускает освобождение", default=True)
    is_active = models.BooleanField("доступен для новых заявок", default=True)
    cost_method = models.CharField(
        "метод стоимости",
        max_length=16,
        choices=CostMethod.choices,
        default=CostMethod.TARIFF,
    )

    class Meta:
        db_table = "resource"
        ordering = ["category__code", "name"]
        verbose_name = "ресурс"
        verbose_name_plural = "ресурсы"
        constraints = [
            models.UniqueConstraint(
                fields=["form_role"],
                condition=~Q(form_role=""),
                name="uq_resource_form_role",
            )
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.unit})"

    def clean(self):
        super().clean()
        parent = (
            Resource.objects.filter(pk=self.parent_id).first()
            if self.parent_id
            else None
        )
        if parent and (
            parent.pk == self.pk
            or parent.parent_id
            or parent.category_id != self.category_id
            or not parent.has_variants
            or self.has_variants
        ):
            raise ValidationError(
                {"parent": "Вариант должен относиться к объекту своей категории."}
            )
        if self.pk and (
            self.variants.exclude(category_id=self.category_id).exists()
            or (not self.has_variants and self.variants.exists())
        ):
            raise ValidationError(
                "Прежде согласуйте категорию и состав вариантов объекта."
            )


class VirtualMachine(models.Model):
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    name = models.CharField("имя ВМ", max_length=160)
    vcpu = models.DecimalField(max_digits=18, decimal_places=4)
    ram = models.DecimalField(max_digits=18, decimal_places=4)
    hdd = models.DecimalField(max_digits=18, decimal_places=4)

    class Meta:
        ordering = ["name", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["department", "name"], name="uq_vm_department_name"
            ),
            models.CheckConstraint(
                condition=Q(vcpu__gt=0, ram__gt=0, hdd__gt=0) | Q(vcpu=0, ram=0, hdd=0),
                name="ck_vm_complete_configuration",
            ),
        ]

    def __str__(self):
        return self.name


class ResourceHistory(models.Model):
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    resource = models.ForeignKey(Resource, on_delete=models.PROTECT)
    year = models.PositiveSmallIntegerField()
    quantity = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["department", "resource", "year"],
                name="uq_resource_history_year",
            )
        ]

    def __str__(self):
        return f"{self.department} — {self.resource} ({self.year})"


class Tariff(models.Model):
    resource = models.ForeignKey(
        Resource,
        on_delete=models.PROTECT,
        related_name="tariffs",
        verbose_name="ресурс",
    )
    rate = models.DecimalField("ставка", max_digits=18, decimal_places=4)
    currency = models.CharField("валюта", max_length=3, default="RUB")
    billing_period = models.CharField("период тарификации", max_length=32)
    valid_from = models.DateField("действует с")
    valid_to = models.DateField("действует по", null=True, blank=True)
    superseded_at = models.DateTimeField("заменён", null=True, blank=True)
    source_ref = models.CharField("источник", max_length=255, blank=True)

    class Meta:
        db_table = "tariff"
        ordering = ["resource", "-valid_from"]
        verbose_name = "тариф"
        verbose_name_plural = "тарифы"
        constraints = [
            models.CheckConstraint(
                condition=Q(valid_to__isnull=True)
                | Q(valid_to__gte=models.F("valid_from")),
                name="ck_tariff_valid_period",
            ),
            models.CheckConstraint(
                condition=Q(rate__gte=0),
                name="ck_tariff_rate_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.resource}: {self.rate} {self.currency}/{self.billing_period}"


class StateImport(models.Model):
    source_batch_key = models.CharField(
        "ключ пакета источника", max_length=255, unique=True
    )
    source_ref = models.CharField("источник", max_length=255)
    snapshot_at = models.DateTimeField("момент снимка")
    covered_through_seq = models.BigIntegerField("покрыто по последовательности")
    loaded_at = models.DateTimeField("загружено", auto_now_add=True)
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="state_imports",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="state_imports",
    )
    audit = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "state_import"
        ordering = ["-snapshot_at"]
        verbose_name = "импорт состояния"
        verbose_name_plural = "импорты состояния"

    def __str__(self) -> str:
        return f"{self.source_batch_key} ({self.snapshot_at:%Y-%m-%d %H:%M})"


class AnnualLimit(models.Model):
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="annual_limits",
        verbose_name="подразделение",
    )
    resource = models.ForeignKey(
        Resource,
        on_delete=models.PROTECT,
        related_name="annual_limits",
        verbose_name="ресурс",
    )
    year = models.PositiveSmallIntegerField(
        "год",
        validators=[MinValueValidator(2000), MaxValueValidator(2100)],
    )
    approved_qty = models.DecimalField(
        "утверждённый объём", max_digits=18, decimal_places=4
    )

    class Meta:
        db_table = "annual_limit"
        ordering = ["year", "department", "resource"]
        verbose_name = "годовой лимит"
        verbose_name_plural = "годовые лимиты"
        constraints = [
            models.UniqueConstraint(
                fields=["department", "resource", "year"],
                name="uq_annual_limit_dept_resource_year",
            ),
            models.CheckConstraint(
                condition=Q(approved_qty__gte=0),
                name="ck_annual_limit_qty_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.department} / {self.resource} / {self.year}: {self.approved_qty}"


class Allocation(models.Model):
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="allocations",
        verbose_name="подразделение",
    )
    resource = models.ForeignKey(
        Resource,
        on_delete=models.PROTECT,
        related_name="allocations",
        verbose_name="ресурс",
    )
    quantity = models.DecimalField("количество", max_digits=18, decimal_places=4)
    state_import = models.ForeignKey(
        StateImport,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="allocations",
        verbose_name="импорт",
        db_column="import_id",
    )

    class Meta:
        db_table = "allocation"
        ordering = ["department", "resource"]
        verbose_name = "распределение"
        verbose_name_plural = "распределения"
        constraints = [
            models.UniqueConstraint(
                fields=["department", "resource"],
                name="uq_allocation_dept_resource",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=0),
                name="ck_allocation_qty_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.department} / {self.resource}: {self.quantity}"


class ResourceBalance(models.Model):
    resource = models.OneToOneField(
        Resource,
        on_delete=models.PROTECT,
        related_name="balance",
        verbose_name="ресурс",
    )
    quantity = models.DecimalField("количество", max_digits=18, decimal_places=4)
    state_import = models.ForeignKey(
        StateImport,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="balances",
        verbose_name="импорт",
        db_column="import_id",
    )

    class Meta:
        db_table = "resource_balance"
        ordering = ["resource"]
        verbose_name = "остаток ресурса"
        verbose_name_plural = "остатки ресурсов"
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gte=0),
                name="ck_resource_balance_qty_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.resource}: {self.quantity}"


class Request(models.Model):
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="requests",
        verbose_name="подразделение",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="authored_requests",
        verbose_name="автор",
    )
    kind = models.CharField(
        "вид обращения",
        max_length=16,
        choices=RequestKind.choices,
        default=RequestKind.ANNUAL,
    )
    year = models.PositiveSmallIntegerField(
        "год",
        validators=[MinValueValidator(2000), MaxValueValidator(2100)],
    )
    status = models.CharField(
        "статус",
        max_length=32,
        choices=RequestStatus.choices,
        default=RequestStatus.DRAFT,
    )
    created_at = models.DateTimeField("создана", auto_now_add=True)
    title = models.CharField("название заявки", max_length=160, blank=True)
    desired_date = models.DateField("желаемая дата исполнения", null=True, blank=True)
    contact = models.CharField("контактное лицо", max_length=255, blank=True)
    contact_employee = models.ForeignKey(
        Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    version = models.PositiveIntegerField("версия подачи", default=0)
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Проверяющий ДИТ",
    )
    approver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Согласующий ИТ-директор",
    )
    executor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Исполнитель ДИТ",
    )

    class Meta:
        db_table = "request"
        ordering = ["-created_at"]
        verbose_name = "заявка"
        verbose_name_plural = "заявки"
        indexes = [
            models.Index(fields=["status"], name="idx_request_status"),
            models.Index(fields=["department", "year"], name="idx_request_dept_year"),
        ]

    def __str__(self) -> str:
        return f"Заявка №{self.pk} от {self.department} ({self.year})"


class RequestItem(models.Model):
    request = models.ForeignKey(
        Request,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="заявка",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="request_items",
        verbose_name="категория",
    )
    status = models.CharField(
        "статус",
        max_length=32,
        choices=RequestStatus.choices,
        default=RequestStatus.DRAFT,
    )
    reason = models.TextField("основание")
    recipients = models.ManyToManyField(Employee, blank=True)
    virtual_machine = models.ForeignKey(
        VirtualMachine, on_delete=models.PROTECT, null=True, blank=True
    )
    submission_version = models.PositiveIntegerField("версия подачи", default=0)
    form_data = models.JSONField(
        "поля формы по категории",
        default=dict,
        blank=True,
        help_text=(
            "Категорийные сведения: получатели и квартал закупки, даты проекта, "
            "сценарии и оценка экономии, токены в день на сотрудника и т. п."
        ),
    )
    estimate_stage = models.CharField("стадия оценки", max_length=32, blank=True)
    estimate_amount = models.DecimalField(
        "сумма оценки",
        max_digits=18,
        decimal_places=2,
        null=True,
        blank=True,
    )
    estimate_currency = models.CharField("валюта оценки", max_length=3, blank=True)
    estimate_period = models.CharField("период оценки", max_length=32, blank=True)
    estimate_source = models.CharField("источник оценки", max_length=255, blank=True)
    manual_basis = models.TextField(
        "основание ручной оценки",
        blank=True,
        help_text="Заполняется, когда стоимость определена вручную.",
    )

    class Meta:
        db_table = "request_item"
        ordering = ["request", "pk"]
        verbose_name = "позиция заявки"
        verbose_name_plural = "позиции заявок"
        constraints = [
            models.CheckConstraint(
                condition=Q(estimate_amount__isnull=True) | Q(estimate_amount__gte=0),
                name="ck_request_item_estimate_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.request} / {self.category}"


class RequestComponent(models.Model):
    item = models.ForeignKey(
        RequestItem,
        on_delete=models.CASCADE,
        related_name="components",
        verbose_name="позиция",
    )
    resource = models.ForeignKey(
        Resource,
        on_delete=models.PROTECT,
        related_name="request_components",
        verbose_name="ресурс",
    )
    tariff = models.ForeignKey(
        Tariff,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="request_components",
        verbose_name="тариф",
    )
    requested_qty = models.DecimalField(
        "запрошенный объём", max_digits=18, decimal_places=4
    )
    quantity_basis = models.CharField(
        "базис количества",
        max_length=16,
        choices=QuantityBasis.choices,
        blank=True,
        default="",
    )
    base_allocated_qty = models.DecimalField(
        "базовый выделенный объём",
        max_digits=18,
        decimal_places=4,
        null=True,
        blank=True,
    )
    annual_qty_at_calc = models.DecimalField(
        "годовой объём на момент расчёта",
        max_digits=18,
        decimal_places=4,
        null=True,
        blank=True,
    )
    fulfillment_qty = models.DecimalField(
        "фактически предоставленный объём",
        max_digits=18,
        decimal_places=4,
        null=True,
        blank=True,
    )
    additional_approval_qty = models.DecimalField(
        "дополнительно согласуемый объём",
        max_digits=18,
        decimal_places=4,
        null=True,
        blank=True,
    )
    approved_qty = models.DecimalField(
        "согласованный объём",
        max_digits=18,
        decimal_places=4,
        null=True,
        blank=True,
    )

    provided_estimate_stage = models.CharField(
        "стадия оценки предоставления", max_length=32, blank=True
    )
    provided_estimate_amount = models.DecimalField(
        "сумма оценки предоставления",
        max_digits=18,
        decimal_places=2,
        null=True,
        blank=True,
    )
    provided_estimate_currency = models.CharField(
        "валюта оценки предоставления", max_length=3, blank=True
    )
    provided_estimate_period = models.CharField(
        "период оценки предоставления", max_length=32, blank=True
    )
    provided_estimate_source = models.CharField(
        "источник оценки предоставления", max_length=255, blank=True
    )

    additional_estimate_stage = models.CharField(
        "стадия оценки прироста", max_length=32, blank=True
    )
    additional_estimate_amount = models.DecimalField(
        "сумма оценки прироста",
        max_digits=18,
        decimal_places=2,
        null=True,
        blank=True,
    )
    additional_estimate_currency = models.CharField(
        "валюта оценки прироста", max_length=3, blank=True
    )
    additional_estimate_period = models.CharField(
        "период оценки прироста", max_length=32, blank=True
    )
    additional_estimate_source = models.CharField(
        "источник оценки прироста", max_length=255, blank=True
    )

    tariff_rate = models.DecimalField(
        "ставка на момент расчёта",
        max_digits=18,
        decimal_places=4,
        null=True,
        blank=True,
    )
    tariff_currency = models.CharField(
        "валюта тарифа на момент расчёта", max_length=3, blank=True
    )
    tariff_unit = models.CharField(
        "единица тарифа на момент расчёта", max_length=50, blank=True
    )
    tariff_period = models.CharField(
        "период тарифа на момент расчёта", max_length=32, blank=True
    )

    class Meta:
        db_table = "request_component"
        ordering = ["item", "pk"]
        verbose_name = "компонент заявки"
        verbose_name_plural = "компоненты заявок"
        constraints = [
            models.CheckConstraint(
                condition=Q(requested_qty__gte=0),
                name="ck_request_component_requested_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(base_allocated_qty__isnull=True)
                | Q(base_allocated_qty__gte=0),
                name="ck_request_component_base_qty_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(annual_qty_at_calc__isnull=True)
                | Q(annual_qty_at_calc__gte=0),
                name="ck_request_component_annual_qty_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(fulfillment_qty__isnull=True) | Q(fulfillment_qty__gte=0),
                name="ck_request_component_fulfillment_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(additional_approval_qty__isnull=True)
                | Q(additional_approval_qty__gte=0),
                name="ck_request_component_additional_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(approved_qty__isnull=True) | Q(approved_qty__gte=0),
                name="ck_request_component_approved_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(provided_estimate_amount__isnull=True)
                | Q(provided_estimate_amount__gte=0),
                name="ck_request_component_provided_estimate_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(additional_estimate_amount__isnull=True)
                | Q(additional_estimate_amount__gte=0),
                name="ck_request_component_additional_estimate_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(tariff_rate__isnull=True) | Q(tariff_rate__gte=0),
                name="ck_request_component_tariff_rate_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.item} / {self.resource}: {self.requested_qty}"


class RequestEvent(models.Model):
    request = models.ForeignKey(
        Request,
        on_delete=models.CASCADE,
        related_name="events",
        verbose_name="заявка",
    )
    item = models.ForeignKey(
        RequestItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="events",
        verbose_name="позиция",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="request_events",
        verbose_name="автор события",
    )
    action = models.CharField(
        "действие",
        max_length=32,
        choices=RequestAction.choices,
    )
    occurred_at = models.DateTimeField("момент события", default=timezone.now)
    before_data = models.JSONField("до", default=dict, blank=True)
    after_data = models.JSONField("после", default=dict, blank=True)
    comment = models.TextField("комментарий", blank=True)

    class Meta:
        db_table = "request_event"
        ordering = ["occurred_at", "pk"]
        verbose_name = "событие заявки"
        verbose_name_plural = "события заявок"
        indexes = [
            models.Index(
                fields=["request", "occurred_at"], name="idx_request_event_request"
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.request} / {self.get_action_display()} / "
            f"{self.occurred_at:%Y-%m-%d %H:%M}"
        )


class AnnualApprovalChange(models.Model):
    annual_limit = models.ForeignKey(
        AnnualLimit,
        on_delete=models.PROTECT,
        related_name="approval_changes",
        verbose_name="годовой лимит",
    )
    component = models.ForeignKey(
        RequestComponent,
        on_delete=models.PROTECT,
        related_name="annual_approval_changes",
        verbose_name="компонент заявки",
    )
    decision_event = models.ForeignKey(
        RequestEvent,
        on_delete=models.PROTECT,
        related_name="annual_approval_changes",
        verbose_name="решение",
        help_text="Событие заявки, которым принято решение об изменении лимита.",
    )
    qty_before = models.DecimalField("объём до", max_digits=18, decimal_places=4)
    qty_after = models.DecimalField("объём после", max_digits=18, decimal_places=4)

    class Meta:
        db_table = "annual_approval_change"
        ordering = ["annual_limit", "pk"]
        verbose_name = "изменение годового лимита"
        verbose_name_plural = "изменения годовых лимитов"
        constraints = [
            models.UniqueConstraint(
                fields=["decision_event", "component"],
                name="uq_annual_change_event_component",
            ),
            models.CheckConstraint(
                condition=Q(qty_before__gte=0),
                name="ck_annual_change_before_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(qty_after__gte=0),
                name="ck_annual_change_after_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.annual_limit}: {self.qty_before} → {self.qty_after}"


class ResourceOperation(models.Model):
    component = models.ForeignKey(
        RequestComponent,
        on_delete=models.PROTECT,
        related_name="operations",
        verbose_name="компонент заявки",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="resource_operations",
        verbose_name="исполнитель",
    )
    decision_event = models.ForeignKey(
        RequestEvent,
        on_delete=models.PROTECT,
        related_name="resource_operations",
        verbose_name="решение",
        help_text="Событие заявки, разрешившее операцию.",
    )
    execution_key = models.CharField("ключ исполнения", max_length=64, unique=True)
    operation_seq = models.PositiveIntegerField(
        "последовательность операции", unique=True
    )
    kind = models.CharField(
        "вид операции", max_length=16, choices=OperationKind.choices
    )
    quantity = models.DecimalField("количество", max_digits=18, decimal_places=4)
    occurred_at = models.DateTimeField("момент операции", default=timezone.now)

    class Meta:
        db_table = "resource_operation"
        ordering = ["occurred_at", "operation_seq"]
        verbose_name = "операция с ресурсом"
        verbose_name_plural = "операции с ресурсами"
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gte=0),
                name="ck_resource_operation_qty_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} {self.quantity} · {self.component}"


class AnnualReserve(models.Model):
    year = models.PositiveIntegerField("год", validators=[MinValueValidator(2000), MaxValueValidator(2100)])
    currency = models.CharField("валюта", max_length=3, default="RUB", choices=[("RUB", "RUB")])
    amount = models.DecimalField("исходный резерв", max_digits=18, decimal_places=2, validators=[MinValueValidator(0)])

    class Meta:
        verbose_name = "годовой резерв"
        verbose_name_plural = "годовые резервы"
        constraints = [
            models.UniqueConstraint(fields=["year", "currency"], name="uq_annual_reserve_year_currency"),
            models.CheckConstraint(condition=Q(amount__gte=0), name="ck_annual_reserve_nonnegative"),
        ]

    def __str__(self):
        return f"{self.year}: {self.amount} {self.currency}"


class CostObservation(models.Model):
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="cost_observations",
        verbose_name="подразделение",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="cost_observations",
        verbose_name="категория",
    )
    amount = models.DecimalField("сумма", max_digits=18, decimal_places=2)
    currency = models.CharField("валюта", max_length=3, default="RUB")
    reporting_period = models.CharField("отчётный период", max_length=32)
    source_ref = models.CharField("источник", max_length=255)

    class Meta:
        db_table = "cost_observation"
        ordering = ["-reporting_period", "department", "category"]
        verbose_name = "наблюдение стоимости"
        verbose_name_plural = "наблюдения стоимости"
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gte=0),
                name="ck_cost_observation_amount_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.department} / {self.category}: "
            f"{self.amount} {self.currency} ({self.reporting_period})"
        )
