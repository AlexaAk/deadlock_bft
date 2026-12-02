"""Загрузить проверенный демонабор только в пустую предметную БД."""
import hashlib
import json
import os
from pathlib import Path

from django.apps import apps
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = __doc__

    @transaction.atomic
    def handle(self, *args, **options):
        password = os.environ.get("BFT_DEMO_PASSWORD", "")
        if not password.strip():
            raise CommandError("Задайте непустой BFT_DEMO_PASSWORD для новых демоаккаунтов.")
        models = list(apps.get_app_config("core").get_models())
        if any(model.objects.exists() for model in models):
            raise CommandError("Предметная БД не пуста: загрузка отменена без изменения данных.")
        fixture = Path(__file__).resolve().parents[2] / "fixtures/reviewed_demo.json"
        manifest = json.loads(fixture.with_name("reviewed_demo.manifest.json").read_text(encoding="utf-8"))
        if hashlib.sha256(fixture.read_bytes()).hexdigest() != manifest["sha256"]:
            raise CommandError("Контрольная сумма демонабора не совпадает.")
        rows = json.loads(fixture.read_text(encoding="utf-8"))
        if any(row["model"].split(".")[0] != "core" for row in rows):
            raise CommandError("В демонаборе обнаружены посторонние модели.")
        forbidden = {"password", "last_login", "email", "is_staff", "groups", "user_permissions"}
        for row in rows:
            if row["model"] == "core.appuser" and forbidden.intersection(row["fields"]):
                raise CommandError("В демонаборе обнаружены служебные поля авторизации.")
        call_command("loaddata", str(fixture), verbosity=0)
        from core.models import AppUser

        for user in AppUser.objects.all():
            if user.is_active and (user.is_superuser or user.roles.exists()):
                user.set_password(password)
            else:
                user.set_unusable_password()
            user.save(update_fields=["password"])
        from core.demo_access import sync_demo_admin_permissions

        sync_demo_admin_permissions()
        self.stdout.write(self.style.SUCCESS("Проверенное демо загружено; пароль задан при запуске."))
