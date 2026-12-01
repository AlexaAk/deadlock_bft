from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core.access import APPLICANT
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


class Command(BaseCommand):
    help = "Добавить синтетические данные для локальной проверки workspace."

    @transaction.atomic
    def handle(self, *args, **options):
        source = "Синтетический контрольный набор БФТ"
        applicant, _ = Role.objects.get_or_create(
            code=APPLICANT,
            defaults={"name": "Заявитель"},
        )
        category, _ = Category.objects.get_or_create(
            code="G",
            defaults={"name": "Нейрошлюз"},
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
            source_ref=source,
            defaults={"rate": 1500, "valid_to": date(2027, 12, 31)},
        )
        snapshot, _ = StateImport.objects.get_or_create(
            source_batch_key="workspace-demo-initial",
            defaults={
                "source_ref": source,
                "snapshot_at": timezone.now(),
                "covered_through_seq": 0,
            },
        )
        ResourceBalance.objects.get_or_create(
            resource=resource,
            defaults={"quantity": 10, "state_import": snapshot},
        )
        for suffix in ("a", "b"):
            department, _ = Department.objects.get_or_create(
                name=f"Демо: подразделение {suffix.upper()}",
            )
            Allocation.objects.get_or_create(
                department=department,
                resource=resource,
                defaults={"quantity": 0, "state_import": snapshot},
            )
            username = f"workspace-demo-{suffix}"
            if not AppUser.objects.filter(username=username).exists():
                user = AppUser.objects.create_user(
                    username=username,
                    department=department,
                    display_name=f"Демо: заявитель {suffix.upper()}",
                )
                user.roles.add(applicant)
        self.stdout.write(
            "Демоданные добавлены. Задайте пароли через changepassword "
            "для workspace-demo-a и workspace-demo-b."
        )
