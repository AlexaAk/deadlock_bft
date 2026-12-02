import json
import os
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TransactionTestCase, override_settings

from core.models import AppUser, Request, ResourceOperation


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ReviewedDemoTests(TransactionTestCase):
    def test_clean_load_and_refuse_overwrite(self):
        fixture = Path(__file__).parent / "fixtures/reviewed_demo.json"
        rows = json.loads(fixture.read_text(encoding="utf-8"))
        with patch.dict(os.environ, {"BFT_DEMO_PASSWORD": "test-only-not-exported"}):
            call_command("load_reviewed_demo", verbosity=0)
            counts = (Request.objects.count(), ResourceOperation.objects.count())
            self.assertEqual(counts, (
                sum(row["model"] == "core.request" for row in rows),
                sum(row["model"] == "core.resourceoperation" for row in rows),
            ))
            user = AppUser.objects.get(username="workspace-demo-admin")
            self.assertTrue(user.check_password("test-only-not-exported"))
            self.assertTrue(user.is_superuser)
            self.assertFalse(AppUser.objects.exclude(pk=user.pk).filter(is_superuser=True).exists())
            with self.assertRaisesMessage(CommandError, "не пуста"):
                call_command("load_reviewed_demo", verbosity=0)
            self.assertEqual(counts, (Request.objects.count(), ResourceOperation.objects.count()))

    def test_fixture_has_no_auth_secrets(self):
        fixture = Path(__file__).parent / "fixtures/reviewed_demo.json"
        forbidden = {"password", "last_login", "email", "is_staff", "groups", "user_permissions"}
        for row in json.loads(fixture.read_text(encoding="utf-8")):
            self.assertTrue(row["model"].startswith("core."))
            if row["model"] == "core.appuser":
                self.assertFalse(forbidden.intersection(row["fields"]))
