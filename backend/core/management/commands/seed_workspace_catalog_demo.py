from datetime import date
from uuid import NAMESPACE_URL, uuid5

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.access import APPLICANT, DEPARTMENT_MANAGER
from core.demo_labels import DEMO_SOURCE
from core.management.commands.seed_workspace_demo import CONTROL_ACCOUNTS
from core.models import (
    Allocation,
    AnnualLimit,
    AppUser,
    Category,
    CostMethod,
    Department,
    Employee,
    QuantityBasisRule,
    Resource,
    ResourceBalance,
    ResourceFormRole,
    ResourceHistory,
    Role,
    StateImport,
    Tariff,
    VirtualMachine,
)

DIRECTORATES = (
    (
        "dev",
        "Дирекция заказных разработок",
        (
            "Орлова Мария Дмитриевна",
            "Белов Артём Олегович",
            "Громова Ирина Павловна",
            "Соколова Дарья Романовна",
        ),
    ),
    (
        "it",
        "Дирекция ИТ",
        (
            "Морозов Павел Викторович",
            "Зайцева Елена Игоревна",
            "Комаров Денис Николаевич",
            "Лебедев Олег Петрович",
        ),
    ),
    (
        "marketing",
        "Дирекция маркетинга",
        (
            "Кузнецова Вера Максимовна",
            "Крылов Иван Алексеевич",
            "Андреева София Михайловна",
            "Романова Алиса Юрьевна",
        ),
    ),
)
EQUIPMENT = (
    ("Ноутбук", (("Ноутбук Aquarius", 92000), ("Ноутбук ICL", 105000))),
    ("Компьютер", (("Компьютер iRU", 79000), ("Компьютер Aquarius", 87000))),
    ("Монитор", (("Монитор ICL 23,8″", 21500), ("Монитор Fplus 27″", None))),
    ("Гарнитура", (("Гарнитура проводная", 4200), ("Комплект гарнитуры", None))),
    ("Оргтехника", (("МФУ «Катюша»", 54000), ("Принтер учебный", 26000))),
    ("Веб-камера", (("Камера HD", 3900), ("Камера Full HD", 5700))),
    (
        "Комплект нового сотрудника",
        (("Комплект рабочего места", 115000), ("Мобильный комплект", 125000)),
    ),
)
SOFTWARE = (
    ("Astra Linux", 18000),
    ("РЕД ОС", 16000),
    ("Р7-Офис", 12500),
    ("Kaspersky (учебный)", 6500),
    ("МойОфис", None),
    ("ONLYOFFICE", None),
)
VM_COMPONENTS = (
    (ResourceFormRole.VM_CPU, "vCPU", "vCPU", 6, 10, 8, 100),
    (ResourceFormRole.VM_RAM, "RAM", "ГБ", 12, 20, 32, 20),
    (ResourceFormRole.VM_HDD, "HDD", "ГБ", 140, 200, 200, 5),
)


def demo_resource(
    category,
    name,
    unit,
    *,
    rate=None,
    period="year",
    track_pool=False,
    parent=None,
    has_variants=False,
    form_role="",
):
    resource, _ = Resource.objects.get_or_create(
        category=category,
        name=f"Демо: {name}",
        defaults={
            "unit": unit,
            "cost_method": CostMethod.MANUAL if rate is None else CostMethod.TARIFF,
            "quantity_basis_rule": QuantityBasisRule.CHOICE,
            "check_free_balance": track_pool,
            "release_allowed": track_pool,
        },
    )
    fields = {
        "parent": parent,
        "has_variants": has_variants,
        "form_role": form_role,
    }
    changed = [key for key, value in fields.items() if getattr(resource, key) != value]
    if changed:
        for key in changed:
            setattr(resource, key, fields[key])
        resource.save(update_fields=changed)
    if rate is not None:
        Tariff.objects.get_or_create(
            resource=resource,
            billing_period=period,
            valid_from=date(2026, 1, 1),
            source_ref=DEMO_SOURCE,
            defaults={"rate": rate},
        )
    return resource


def demo_employee_token(key):
    return uuid5(NAMESPACE_URL, f"deadlock_bft/demo/employee/{key}")


def seed_employee(department, key, name, account=None, *, legacy_name=None):
    token = demo_employee_token(key)
    if legacy_name:
        Employee.objects.filter(
            department=department, creation_token=token, full_name=legacy_name
        ).update(full_name=name)
    if Employee.objects.filter(creation_token=token).exists():
        return
    if account is not None and Employee.objects.filter(account=account).exists():
        return
    Employee.objects.create(
        department=department, creation_token=token, full_name=name, account=account
    )


def seed_directorate(slug, name, names, applicant, manager):
    department = Department.objects.filter(name=f"Демо: {name}").first()
    if department and not Department.objects.filter(name=name).exists():
        department.name = name
        department.save(update_fields=["name"])
    if department is None:
        department, _ = Department.objects.get_or_create(name=name)
    for suffix, label, display_name in zip(
        ("applicant", "contact", "available"),
        ("Учебный заявитель", "Учебный контакт", "Свободный учебный аккаунт"),
        names[:3],
        strict=True,
    ):
        username = f"workspace-demo-{slug}-{suffix}"
        account = AppUser.objects.filter(username=username).first()
        if account is None:
            account = AppUser.objects.create_user(
                username=username, department=department, display_name=display_name
            )
            if suffix == "applicant":
                account.roles.add(applicant, manager)
        if account.department_id != department.pk:
            raise CommandError(f"Демонстрационный логин занят: {username}.")
        previous = f"{label} · {name}"
        if account.display_name == previous:
            account.display_name = display_name
            account.save(update_fields=["display_name"])
        Employee.objects.filter(account=account, full_name=previous).update(
            full_name=display_name
        )
        if suffix != "available":
            seed_employee(department, username, display_name, account)
    seed_employee(
        department, f"{slug}-unlinked", names[3],
        legacy_name=f"Учебный получатель без логина · {name}",
    )
    return department


class Command(BaseCommand):
    help = "Добавить синтетический каталог, сотрудников и ресурсный снимок без заявок."

    @transaction.atomic
    def handle(self, *args, **options):
        call_command("seed_workspace_demo", stdout=self.stdout)
        applicant = Role.objects.get(code=APPLICANT)
        manager, _ = Role.objects.get_or_create(
            code=DEPARTMENT_MANAGER, defaults={"name": "Ответственный подразделения"}
        )
        departments = [
            seed_directorate(slug, name, names, applicant, manager)
            for slug, name, names in DIRECTORATES
        ]
        extra_departments = []
        for suffix, (_, full_name) in CONTROL_ACCOUNTS.items():
            account = AppUser.objects.get(username=f"workspace-demo-{suffix}")
            seed_employee(account.department, account.username, full_name, account)
            extra_departments.append(account.department)
        categories = {}
        for code, name in (
            ("A", "Оборудование"),
            ("SW", "ПО"),
            ("vm", "Виртуализация"),
            ("WAF", "Публикации и защита"),
            ("LLM", "Локальные LLM"),
            ("VIPNET", "Разовые обязательные обновления"),
        ):
            categories[code], _ = Category.objects.get_or_create(
                code=code, defaults={"name": name}
            )

        for name, variants in EQUIPMENT:
            unit = "комплект" if name == "Комплект нового сотрудника" else "шт."
            parent = demo_resource(categories["A"], name, unit, has_variants=True)
            for variant, price in variants:
                demo_resource(
                    categories["A"],
                    variant,
                    unit,
                    rate=price,
                    period="once",
                    parent=parent,
                )
        software = demo_resource(
            categories["SW"], "Программное обеспечение", "лицензия", has_variants=True
        )
        for name, price in SOFTWARE:
            demo_resource(
                categories["SW"], name, "лицензия", rate=price, parent=software
            )
        licenses = Category.objects.get(code="G")
        figma = demo_resource(licenses, "Figma", "лицензия", has_variants=True)
        demo_resource(licenses, "Figma (Editor)", "лицензия", parent=figma)
        neuro = demo_resource(licenses, "Нейрошлюз", "лицензия", has_variants=True)
        Resource.objects.filter(
            category=licenses, name="Демо: лицензия Нейрошлюза", parent__isnull=True
        ).update(parent=neuro)
        demo_resource(
            categories["LLM"],
            "Доступ сотрудников к LLM",
            "сотрудник",
            form_role=ResourceFormRole.LLM_USERS,
        )
        demo_resource(
            categories["LLM"],
            "Токены LLM",
            "токен/день/сотрудник",
            form_role=ResourceFormRole.LLM_TOKENS,
        )
        demo_resource(
            categories["VIPNET"],
            "VipNet",
            "подразделение",
            form_role=ResourceFormRole.VIPNET,
        )

        snapshot = StateImport.objects.get(source_batch_key="workspace-demo-initial")
        vm_departments = departments + extra_departments
        matching = {department.pk for department in vm_departments}
        for role, name, unit, allocated, approved, free, rate in VM_COMPONENTS:
            resource = demo_resource(
                categories["vm"], name, unit, rate=rate, track_pool=True, form_role=role
            )
            ResourceBalance.objects.get_or_create(
                resource=resource, defaults={"quantity": free, "state_import": snapshot}
            )
            for department in vm_departments:
                allocation, _ = Allocation.objects.get_or_create(
                    department=department,
                    resource=resource,
                    defaults={"quantity": allocated, "state_import": snapshot},
                )
                if allocation.quantity != allocated:
                    matching.discard(department.pk)
                AnnualLimit.objects.get_or_create(
                    department=department,
                    resource=resource,
                    year=2026,
                    defaults={"approved_qty": approved},
                )
        for department in vm_departments:
            if (
                department.pk in matching
                and not VirtualMachine.objects.filter(department=department).exists()
            ):
                VirtualMachine.objects.bulk_create(
                    [
                        VirtualMachine(
                            department=department, name="app-01", vcpu=2, ram=4, hdd=40
                        ),
                        VirtualMachine(
                            department=department,
                            name="data-01",
                            vcpu=4,
                            ram=8,
                            hdd=100,
                        ),
                    ]
                )
        waf_object = demo_resource(
            categories["WAF"], "WAF", "сервис", has_variants=True
        )
        waf = demo_resource(
            categories["WAF"],
            "Защита WAF",
            "сервис",
            rate=1000,
            form_role=ResourceFormRole.WAF,
            parent=waf_object,
        )
        for department, quantity in zip(departments, (5, 2, 1), strict=True):
            Allocation.objects.get_or_create(
                department=department,
                resource=waf,
                defaults={"quantity": quantity, "state_import": snapshot},
            )
        for year, quantity in ((2025, 3), (2026, 5)):
            ResourceHistory.objects.get_or_create(
                department=departments[0],
                resource=waf,
                year=year,
                defaults={"quantity": quantity},
            )
        for resource in Resource.objects.filter(
            name__startswith="Демо:", check_free_balance=False
        ).exclude(form_role=ResourceFormRole.WAF):
            for department in vm_departments:
                Allocation.objects.get_or_create(
                    resource=resource,
                    department=department,
                    defaults={"quantity": 0, "state_import": snapshot},
                )
        self.stdout.write(
            self.style.SUCCESS("Учебный каталог и справочники заполнены.")
        )
