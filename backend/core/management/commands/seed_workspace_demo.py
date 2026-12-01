from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core.access import APPLICANT
from core.demo_labels import DEMO_SOURCE, LEGACY_DEMO_SOURCES
from core.models import (
    Allocation,
    AppUser,
    Category,
    Department,
    QuantityBasisRule,
    Resource,
    ResourceBalance,
    Role,
    StateImport,
    Tariff,
)

CONTROL_ACCOUNTS = {
    "a": ("Финансовый департамент", "Смирнова Анна Сергеевна"),
    "b": ("Департамент проектного управления", "Волков Илья Андреевич"),
}


class Command(BaseCommand):
    help = "Добавить синтетические данные для локальной проверки workspace."

    @transaction.atomic
    def handle(self, *args, **options):
        Tariff.objects.filter(
            resource__name__startswith="Демо:", source_ref__in=LEGACY_DEMO_SOURCES
        ).update(source_ref=DEMO_SOURCE)
        applicant, _ = Role.objects.get_or_create(
            code=APPLICANT,
            defaults={"name": "Заявитель"},
        )
        category, _ = Category.objects.get_or_create(
            code="G",
            defaults={"name": "Лицензии"},
        )
        resource, _ = Resource.objects.get_or_create(
            category=category,
            name="Демо: лицензия Нейрошлюза",
            defaults={
                "unit": "лицензия",
                "quantity_basis_rule": QuantityBasisRule.CHOICE,
            },
        )
        Tariff.objects.get_or_create(
            resource=resource,
            billing_period="year",
            valid_from=date(2027, 1, 1),
            source_ref=DEMO_SOURCE,
            defaults={"rate": 1500, "valid_to": date(2027, 12, 31)},
        )
        snapshot, _ = StateImport.objects.get_or_create(
            source_batch_key="workspace-demo-initial",
            defaults={
                "source_ref": DEMO_SOURCE,
                "snapshot_at": timezone.now(),
                "covered_through_seq": 0,
            },
        )
        ResourceBalance.objects.get_or_create(
            resource=resource,
            defaults={"quantity": 10, "state_import": snapshot},
        )
        for suffix, (department_name, full_name) in CONTROL_ACCOUNTS.items():
            legacy_name = f"Демо: подразделение {suffix.upper()}"
            department = Department.objects.filter(name=legacy_name).first()
            if (
                department
                and not Department.objects.filter(name=department_name).exists()
            ):
                department.name = department_name
                department.save(update_fields=["name"])
            if department is None:
                department, _ = Department.objects.get_or_create(name=department_name)
            Allocation.objects.get_or_create(
                department=department,
                resource=resource,
                defaults={"quantity": 0, "state_import": snapshot},
            )
            username = f"workspace-demo-{suffix}"
            user = AppUser.objects.filter(username=username).first()
            if user is None:
                user = AppUser.objects.create_user(
                    username=username,
                    department=department,
                    display_name=full_name,
                )
                user.roles.add(applicant)
            elif (
                user.department_id == department.pk
                and user.display_name == f"Демо: заявитель {suffix.upper()}"
            ):
                user.display_name = full_name
                user.save(update_fields=["display_name"])
        self.stdout.write(
            "Демоданные добавлены. Задайте пароли через changepassword "
            "для workspace-demo-a и workspace-demo-b."
        )
