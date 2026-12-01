from unittest.mock import patch

from django.db import OperationalError
from django.test import TestCase

from core.models import AppUser, Category, Department, Request, RequestItem, Role


class RequestListTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        actor_role = Role.objects.create(code="applicant", name="Заявитель")
        for username in ("first", "second", "unassigned"):
            department = Department.objects.create(name=f"Подразделение {username}")
            actor = AppUser.objects.create_user(
                username=username,
                display_name=username,
                department=department,
            )
            if username != "unassigned":
                actor.roles.add(actor_role)
            setattr(cls, username, actor)

    def add_request(self, kind, status, actor=None):
        actor = actor or self.first
        return Request.objects.create(
            department=actor.department,
            author=actor,
            kind=kind,
            status=status,
            year=2027,
            version=1,
        )

    def test_rows_and_count_do_not_multiply_categories_or_versions(self):
        self.client.force_login(self.first)
        annual = self.add_request("annual", "rework")
        annual.title = "Рабочее место аналитика"
        annual.save(update_fields=["title"])
        provided = self.add_request("operational", "on_review")
        released = self.add_request("release", "rejected")
        first = Category.objects.create(code="A", name="Оборудование")
        second = Category.objects.create(code="B", name="Виртуальные мощности")
        old = Category.objects.create(code="C", name="Прежняя категория")
        for category, version in ((first, 1), (first, 1), (second, 1), (old, 0)):
            RequestItem.objects.create(
                request=annual,
                category=category,
                submission_version=version,
                reason="Обоснование не название",
            )
        response = self.client.get("/workspace/requests/")
        for title in (
            "Заявка",
            "Подразделение",
            "Категории ресурсов",
            "Вид заявки",
            "Статус",
        ):
            self.assertContains(response, f'<th scope="col">{title}</th>', html=True)
        self.assertContains(response, "Найдено: 3")
        self.assertContains(response, "Оборудование", count=1)
        self.assertContains(response, "Виртуальные мощности", count=1)
        self.assertNotContains(response, "Прежняя категория")
        self.assertNotContains(response, "Обоснование не название")
        self.assertNotContains(response, "Название не указано")
        self.assertContains(response, "Рабочее место аналитика")
        self.assertContains(response, "<td>Осенний бюджет</td>", html=True)
        for entry in (annual, provided, released):
            url = f"/workspace/requests/{entry.pk}/"
            self.assertContains(response, f'href="{url}"', count=1)
            self.assertContains(self.client.get(url), f"БФТ-{entry.pk}")

    def test_status_filter_uses_scope_and_can_be_cleared(self):
        visible = self.add_request("annual", "on_review")
        rejected = self.add_request("release", "rejected")
        hidden = self.add_request("annual", "on_review", actor=self.second)
        self.client.force_login(self.first)
        url = "/workspace/requests/"
        selected = self.client.get(
            url, {"status": "on_review", "dept": self.second.department_id}
        )
        self.assertContains(selected, "Найдено: 1")
        self.assertContains(selected, f"БФТ-{visible.pk}")
        self.assertNotContains(selected, f"БФТ-{hidden.pk}")
        self.assertNotContains(selected, f"БФТ-{rejected.pk}")
        self.assertEqual(self.client.get(f"{url}{hidden.pk}/").status_code, 404)
        self.assertContains(self.client.get(url, {"status": ""}), "Найдено: 2")
        zero = self.client.get(url, {"status": "closed"})
        self.assertContains(zero, "Найдено: 0")
        self.assertContains(zero, "Нет заявок с таким статусом")
        invalid = self.client.get(url, {"status": "bad"})
        self.assertContains(invalid, "Неизвестный статус заявки", status_code=400)
        self.assertNotContains(invalid, "Найдено:", status_code=400)

    def test_empty_denied_and_database_error_are_distinct(self):
        url = "/workspace/requests/"
        self.client.force_login(self.first)
        self.assertContains(self.client.get(url), "Заявок пока нет")
        with (
            self.assertLogs("workspace.db_views", "ERROR"),
            patch("workspace.db_views.request_list_rows", side_effect=OperationalError),
        ):
            error = self.client.get(url, {"status": "rework"})
        self.assertContains(error, "Повторить запрос", status_code=503)
        self.assertNotContains(error, "Найдено:", status_code=503)
        self.client.force_login(self.unassigned)
        denied = self.client.get(url)
        self.assertContains(denied, "Нет доступа к списку заявок", status_code=403)
        self.assertNotContains(denied, "Найдено:", status_code=403)
        self.assertNotContains(denied, "Новая заявка", status_code=403)
