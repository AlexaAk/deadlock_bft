from decimal import Decimal
from types import SimpleNamespace

from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase

from core.models import AnnualReserve, AppUser, Department, Request, RequestEvent
from core.services.dashboard import BudgetAmount, company_budgets, dashboard_reserve


class DashboardBudgetAmountTests(SimpleTestCase):
    def test_request_amounts_ignore_rate_period_without_extending_months(self):
        amount = BudgetAmount.from_rows([
            (Decimal("24300"), "RUB", "once"),
            (Decimal("4500"), "RUB", "year"),
            (Decimal("100"), "RUB", "month"),
        ])
        self.assertEqual(len(amount.totals), 1)
        self.assertEqual(amount.totals[0].amount, Decimal("28900"))
        html = render_to_string("workspace/db/dashboard_amount.html", {"amount": amount})
        self.assertNotIn("разово", html)
        self.assertNotIn("за год", html)
        self.assertNotIn("единого итога", html)

    def test_currencies_stay_separate_and_unknown_is_not_zero(self):
        amount = BudgetAmount.from_rows([
            (Decimal("0"), "RUB", "year"),
            (Decimal("20"), "USD", "once"),
            (None, "RUB", "month"),
        ])
        self.assertEqual([x.amount for x in amount.totals], [Decimal("0"), Decimal("20")])
        self.assertEqual(amount.unknown_count, 1)
        self.assertTrue(all(x.partial for x in amount.totals))

    def test_annual_plan_and_provision_share_fact_but_release_is_separate(self):
        def entry(kind, amount, period):
            return SimpleNamespace(kind=kind, department_id=1, price_revisions=[], submission={
                "version": 1, "components": [{"provided_cost": amount,
                "tariff_currency": "RUB", "tariff_period": period}],
            })
        budget, rows = company_budgets([
            entry("annual", "100000", "year"),
            entry("operational", "24300", "once"),
            entry("operational", "4500", "year"),
            entry("release", "1000", "once"),
        ], [SimpleNamespace(pk=1)])
        self.assertEqual(budget.plan.totals[0].amount, Decimal("100000"))
        self.assertEqual(budget.provided.totals[0].amount, Decimal("28800"))
        self.assertEqual(budget.fact.totals[0].amount, Decimal("128800"))
        self.assertEqual(rows[0]["budget"].fact, budget.fact)


class DashboardReserveTests(TestCase):
    def setUp(self):
        department = Department.objects.create(name="Резерв тест")
        self.actor = AppUser.objects.create_user(username="reserve", department=department)
        AnnualReserve.objects.create(year=2026, amount=500000)

    def entry(self, amount, approved=True):
        entry = Request.objects.create(author=self.actor, department=self.actor.department,
                                       kind="operational", year=2026, status="approved" if approved else "on_review")
        entry.events.create(actor=self.actor, action="submitted", after_data={"version":1,"components":[{
            "component_id":1,"provided_cost":amount,"tariff_currency":"RUB","tariff_period":"once"}]})
        if approved:
            entry.events.create(actor=self.actor, action="approved")
        return entry

    def test_only_final_approval_consumes_and_execution_does_not_duplicate(self):
        entry = self.entry("10000")
        self.entry("80000", approved=False)
        first = dashboard_reserve(Request.objects.all(), 2026)
        self.assertEqual(first["remaining"], 490000)
        self.assertEqual(first["percent"], 2)
        entry.events.create(actor=self.actor, action="fulfilled")
        entry.status="closed"
        entry.save()
        self.assertEqual(dashboard_reserve(Request.objects.all(), 2026), first)

    def test_later_unsubmitted_or_reworked_revision_cannot_rewrite_approved_cost(self):
        entry = self.entry("10000")
        entry.status="rework"
        entry.save()
        entry.events.create(actor=self.actor, action="submitted", after_data={"version":2,"components":[{
            "provided_cost":"999999","tariff_currency":"RUB","tariff_period":"year"}]})
        self.assertEqual(dashboard_reserve(Request.objects.all(), 2026)["spent"], 10000)
        entry.status="cancelled"
        entry.save()
        self.assertEqual(dashboard_reserve(Request.objects.all(), 2026)["spent"], 0)

    def test_unknown_approved_amount_has_no_fake_remaining(self):
        self.entry(None)
        self.assertIsNone(dashboard_reserve(Request.objects.all(), 2026)["remaining"])
