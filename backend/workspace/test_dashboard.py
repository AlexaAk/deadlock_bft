from datetime import datetime
from unittest.mock import patch

from django.db import OperationalError
from django.test import TestCase
from django.utils import timezone

from core.models import (
    Allocation,
    AppUser,
    Category,
    Department,
    Request,
    RequestEvent,
    Resource,
    Role,
    StateImport,
)


class DashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        role = Role.objects.create(code="applicant", name="Заявитель")
        for attr, name in (("actor", "Отдел А"), ("other", "Закрытый чужой отдел")):
            department = Department.objects.create(name=name)
            actor = AppUser.objects.create_user(
                username=attr,
                department=department,
                display_name=name,
            )
            actor.roles.add(role)
            setattr(cls, attr, actor)

    def setUp(self):
        fixed_date = patch(
            "workspace.db_views.timezone.localdate",
            return_value=datetime(2026, 12, 1).date(),
        )
        fixed_date.start()
        self.addCleanup(fixed_date.stop)
        self.client.force_login(self.actor)
        self.login_director()

    def add_request(self, kind, amount, *, status="on_review", year=2026, actor=None):
        actor = actor or self.actor
        entry = Request.objects.create(
            department=actor.department,
            author=actor,
            kind=kind,
            status=status,
            year=year,
        )
        if status != "draft":
            RequestEvent.objects.create(
                request=entry,
                actor=actor,
                action="submitted",
                after_data={
                    "components": [
                        {
                            "provided_cost": amount,
                            "tariff_currency": "RUB",
                            "tariff_period": "year",
                        }
                    ]
                },
            )
        return entry

    def login_director(self):
        director, _ = AppUser.objects.get_or_create(
            username="director", defaults={"department":self.actor.department}
        )
        director.roles.add(Role.objects.get_or_create(code="it_director", defaults={"name":"ИТ-директор"})[0])
        self.client.force_login(director)

    def test_company_dashboard_does_not_expose_any_fragment_to_an_applicant(self):
        self.client.force_login(self.actor)
        for suffix in ("", "&block=requests", "&block=budget", "&block=resources"):
            response = self.client.get(f"/workspace/?year=2026{suffix}")
            self.assertEqual(response.status_code, 403)

    def test_company_dashboard_does_not_grant_company_access_to_dit(self):
        self.client.force_login(self.actor)
        self.actor.roles.add(Role.objects.create(code="dit", name="ДИТ"))
        self.assertEqual(self.client.get("/workspace/").status_code, 403)

    def test_company_dashboard_includes_empty_department_and_reconciles_budget(self):
        self.login_director()
        empty = Department.objects.create(name="Отдел без заявок")
        plan = self.add_request("annual", "100", status="rework")
        submission = plan.events.get()
        submission.after_data["version"] = 1
        submission.after_data["components"][0]["component_id"] = 42
        submission.save(update_fields=["after_data"])
        plan.events.create(
            action="price_estimated",
            actor=self.actor,
            after_data={
                "version": 1,
                "component_id": 42,
                "provided_cost": "125",
                "tariff_currency": "RUB",
                "tariff_period": "year",
            },
        )
        self.add_request("operational", "40", actor=self.other)
        self.add_request("operational", None, actor=self.other)
        self.add_request("release", "10", actor=self.other)
        self.add_request("annual", "999", status="draft", actor=self.other)
        self.add_request("annual", "999", status="cancelled", actor=self.other)
        response = self.client.get("/workspace/?year=2026")
        self.assertContains(response, empty.name, count=3)
        self.assertEqual(response.context["requests_block"].count, 6)
        self.assertEqual(response.context["budget"].fact.totals[0].amount, 165)
        self.assertEqual(response.context["budget"].fact.unknown_count, 1)
        self.assertEqual(response.context["budget"].released.totals[0].amount, 10)
        rows = response.context["budget_by_department"]
        self.assertEqual(
            [row["budget"].fact.empty for row in rows if row["department"] == empty],
            [True],
        )
        self.assertEqual(
            sum(amount.amount for row in rows for amount in row["budget"].fact.totals),
            165,
        )

    def test_company_dashboard_shows_current_fact_from_an_older_snapshot_only(self):
        self.login_director()
        resource = Resource.objects.create(
            category=Category.objects.create(code="VM", name="Виртуализация"),
            name="Контрольный процессор",
            unit="vCPU",
        )
        snapshot = StateImport.objects.create(
            source_batch_key="company-test",
            source_ref="Снимок прошлого года",
            snapshot_at=timezone.make_aware(datetime(2025, 12, 31)),
            covered_through_seq=0,
        )
        Allocation.objects.create(
            department=self.other.department,
            resource=resource,
            quantity=5,
            state_import=snapshot,
        )
        endpoint = "/workspace/?block=resources&year="
        current = self.client.get(endpoint + "2026")
        self.assertContains(current, "Контрольный процессор")
        self.assertNotContains(current, "Снимок прошлого года")
        self.assertNotContains(current, "Источник и дата")
        self.assertEqual(current.context["resources"][0].quantity, 5)
        for year in ("2025", "2027"):
            page = self.client.get(endpoint + year)
            self.assertNotContains(page, resource.name)
            self.assertContains(page, self.other.department.name)

    def test_company_budget_retry_keeps_request_counts_and_resources_independent(self):
        self.login_director()
        self.add_request("annual", "100")
        with (
            self.assertLogs("workspace.db_views", "ERROR"),
            patch("workspace.db_views.company_budgets", side_effect=OperationalError),
        ):
            response = self.client.get("/workspace/?year=2026")
        self.assertContains(response, "Не удалось загрузить бюджеты.")
        self.assertContains(
            response, 'href="/workspace/?year=2026#dashboard-budget"'
        )
        self.assertEqual(response.context["requests_block"].count, 1)
        self.assertEqual(len(response.context["resources_by_department"]), 2)
        retry = self.client.get("/workspace/?year=2026&block=budget")
        self.assertContains(retry, 'id="dashboard-budget"')
        self.assertContains(retry, 'id="dashboard-budget-table"')
        self.assertNotContains(retry, 'id="dashboard-resources"')

    def test_budget_and_counts_have_separate_filters(self):
        plan = self.add_request("annual", "100", status="rework")
        self.add_request("operational", "40")
        self.add_request("release", "10")
        self.add_request("annual", "900", status="draft")
        self.add_request("operational", "800", status="rejected")
        self.add_request("annual", "700", status="cancelled")
        self.add_request("annual", "5000", actor=self.other)
        first = plan.events.get()
        RequestEvent.objects.create(
            request=plan,
            actor=self.actor,
            action="submitted",
            after_data=first.after_data,
        )
        response = self.client.get(
            "/workspace/", {"year": "2026", "dept": self.other.department_id}
        )
        self.assertContains(response, self.other.department.name)
        self.assertTrue(response.context["corporate"])
        self.assertContains(response, "Отклонена")
        self.assertEqual(response.context["requests_block"].count, 7)
        budget = response.context["budget"]
        self.assertEqual(budget.plan.totals[0].amount, 5100)
        self.assertEqual(budget.provided.totals[0].amount, 40)
        self.assertEqual(budget.released.totals[0].amount, 10)
        self.assertEqual(budget.fact.totals[0].amount, 5140)
        self.assertNotContains(response, "Подробнее")

    def test_future_uses_target_year_and_only_annual_requests(self):
        self.add_request("annual", "100", year=2027)
        self.add_request("operational", "40", year=2027)
        response = self.client.get("/workspace/", {"year": "2027"})
        self.assertEqual(response.context["requests_block"].count, 1)
        self.assertEqual(response.context["budget"].fact.totals[0].amount, 100)
        self.assertContains(response, "Будущий год")
        self.assertEqual(self.client.get("/workspace/?year=2024").status_code, 400)

    def test_unknown_amount_makes_fact_partial(self):
        self.add_request("annual", "100")
        self.add_request("operational", None)
        response = self.client.get("/workspace/?year=2026")
        self.assertContains(response, "от 100")
        self.assertEqual(response.context["budget"].fact.unknown_count, 1)

    def test_allocations_use_current_snapshot_only(self):
        category = Category.objects.create(code="VM", name="Виртуализация")
        resource = Resource.objects.create(
            category=category, name="Процессор", unit="vCPU"
        )
        snapshot = StateImport.objects.create(
            source_batch_key="dashboard",
            source_ref="Снимок теста",
            snapshot_at=timezone.make_aware(datetime(2026, 6, 1)),
            covered_through_seq=0,
        )
        Allocation.objects.create(
            department=self.actor.department,
            resource=resource,
            quantity=5,
            state_import=snapshot,
        )
        current = self.client.get("/workspace/?year=2026")
        closed = self.client.get("/workspace/?year=2025")
        self.assertContains(current, "vCPU")
        self.assertNotContains(closed, "vCPU")
        self.assertContains(closed, "Нет исторических данных")

    def test_resource_error_keeps_budget_and_allows_fragment_retry(self):
        self.add_request("annual", "100")
        with (
            self.assertLogs("workspace.db_views", "ERROR"),
            patch(
                "workspace.db_views.company_dashboard_allocations", side_effect=OperationalError
            ),
        ):
            response = self.client.get("/workspace/?year=2026")
        self.assertContains(response, "Не удалось загрузить ресурсы")
        self.assertEqual(response.context["budget"].fact.totals[0].amount, 100)
        retry = self.client.get("/workspace/?year=2026&block=resources")
        self.assertContains(retry, "Нет данных")
        self.assertNotContains(retry, "Бюджеты отделов")

    def test_closed_year_draft_cannot_be_edited_or_promoted(self):
        self.client.force_login(self.actor)
        entry = self.add_request("annual", None, status="draft", year=2025)
        event = RequestEvent.objects.create(
            request=entry,
            actor=self.actor,
            action="created",
        )
        url = f"/workspace/requests/{entry.pk}/edit/"
        self.assertEqual(self.client.get(url).status_code, 409)
        self.assertEqual(self.client.post(url, {"revision": event.pk}).status_code, 409)
        entry.refresh_from_db()
        self.assertEqual(entry.year, 2025)

    def test_legacy_company_route_redirects_to_single_dashboard(self):
        response = self.client.get('/workspace/company/?year=2026&block=resources')
        self.assertRedirects(response, '/workspace/?year=2026&block=resources')

    def test_zero_allocations_are_not_owned_resources_and_unknown_is_distinct(self):
        resource=Resource.objects.create(category=Category.objects.create(code='ZERO',name='Оборудование'),name='Нулевая гарнитура',unit='шт.')
        source=StateImport.objects.create(source_batch_key='zero',source_ref='Не показывать источник',snapshot_at=timezone.now(),covered_through_seq=0)
        Allocation.objects.create(department=self.actor.department,resource=resource,quantity=0,state_import=source)
        page=self.client.get('/workspace/?year=2026&block=resources')
        self.assertNotContains(page,resource.name)
        self.assertNotContains(page,source.source_ref)
        self.assertContains(page,'Занятых ресурсов нет.')
        self.assertContains(page,'Нет данных о выделенных ресурсах.')
        self.assertEqual(len(page.context['resources_by_department']),Department.objects.count())

