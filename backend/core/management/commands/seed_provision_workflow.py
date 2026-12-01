from datetime import date
from decimal import Decimal

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.access import APPLICANT, DIT, IT_DIRECTOR, has_role
from core.management.commands.seed_workspace_demo import CONTROL_ACCOUNTS
from core.models import (
    AppUser,
    Department,
    QuantityBasis,
    Request,
    RequestKind,
    Resource,
    Role,
    Tariff,
)
from core.services.requests import save_request, target_year

REASON = "Синтетическая заявка: сквозное предоставление"


class Command(BaseCommand):
    help = "Подготовить одну синтетическую заявку с явными назначениями для демо."

    @transaction.atomic
    def handle(self, *args, **options):
        call_command("seed_workspace_catalog_demo", stdout=self.stdout)
        department = Department.objects.get(name="Дирекция ИТ")
        # Старые демо-базы могут содержать назначенных участников в «Демо: ДИТ».
        legacy_department = Department.objects.filter(name="Демо: ДИТ").first()
        author = AppUser.objects.get(username="workspace-demo-a")
        if author.department.name != CONTROL_ACCOUNTS["a"][0] or not has_role(
            author, APPLICANT
        ):
            raise CommandError("Логин workspace-demo-a уже занят другой записью.")
        users = {}
        for field, role_code, name, full_name in (
            ("reviewer", DIT, "Проверяющий ДИТ", "Фёдоров Николай Иванович"),
            ("approver", IT_DIRECTOR, "ИТ-директор", "Сидорова Ольга Владимировна"),
            ("executor", DIT, "Исполнитель ДИТ", "Мельников Алексей Борисович"),
        ):
            role, _ = Role.objects.get_or_create(
                code=role_code, defaults={"name": name}
            )
            actor, created = AppUser.objects.get_or_create(
                username=f"workspace-demo-{field}",
                defaults={"department": department, "display_name": full_name},
            )
            if created:
                actor.set_unusable_password()
                actor.save(update_fields=["password"])
                actor.roles.add(role)
            if actor.department not in (department, legacy_department) or not has_role(
                actor, role_code
            ):
                raise CommandError(f"Демонстрационный логин занят: {actor.username}.")
            if actor.display_name == f"Демо: {name}":
                actor.display_name = full_name
                actor.save(update_fields=["display_name"])
            users[field] = actor
        year = target_year(RequestKind.OPERATIONAL)
        resource = Resource.objects.get(
            category__code="G", name="Демо: лицензия Нейрошлюза"
        )
        Tariff.objects.get_or_create(
            resource=resource,
            billing_period="year",
            valid_from=date(year, 1, 1),
            source_ref="Синтетический контрольный набор БФТ",
            defaults={"valid_to": date(year, 12, 31), "rate": 1500},
        )
        entry = (
            Request.objects.filter(
                author=author,
                year=year,
                kind=RequestKind.OPERATIONAL,
                **users,
            )
            .filter(items__reason=REASON)
            .first()
        )
        if entry is None:
            entry = save_request(
                author,
                {
                    "action": "submit",
                    "kind": RequestKind.OPERATIONAL,
                    "year": year,
                    "contact": "",
                    "title": "Лицензии Нейрошлюза для финансового департамента",
                    "reason": REASON,
                },
                [
                    {
                        "resource": resource,
                        "quantity": Decimal(2),
                        "basis": QuantityBasis.ADDITIONAL,
                    }
                ],
            )
            for field, actor in users.items():
                setattr(entry, field, actor)
            entry.save(update_fields=tuple(users))
        self.stdout.write(f"Карточка: /workspace/requests/{entry.pk}/")
        self.stdout.write(
            "Задайте пароли для workspace-demo-a и "
            "workspace-demo-{reviewer,approver,executor}."
        )
