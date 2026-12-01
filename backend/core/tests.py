from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from .models import (
    Allocation,
    AnnualApprovalChange,
    AnnualLimit,
    AppUser,
    Category,
    CostObservation,
    Department,
    Request,
    RequestAction,
    RequestComponent,
    RequestEvent,
    RequestItem,
    RequestKind,
    RequestStatus,
    Resource,
    ResourceBalance,
    ResourceOperation,
    Role,
    StateImport,
    Tariff,
    UserRole,
)


class ModelTestCase(TestCase):
    def setUp(self):
        self.department = Department.objects.create(name="ДИТ")
        self.other_department = Department.objects.create(name="Бухгалтерия")
        self.user = AppUser.objects.create_user(
            username="ivanov",
            password="secret",
            display_name="Иванов Иван",
            department=self.department,
        )
        self.role = Role.objects.create(code="requester", name="Заявитель")
        self.category = Category.objects.create(
            code="virtualization", name="Виртуализация"
        )
        self.resource = Resource.objects.create(
            category=self.category,
            name="vCPU",
            unit="шт.",
        )
        self.request = Request.objects.create(
            department=self.department,
            author=self.user,
            kind=RequestKind.ANNUAL,
            year=2027,
        )
        self.item = RequestItem.objects.create(
            request=self.request,
            category=self.category,
            reason="Плановое расширение",
        )
        self.component = RequestComponent.objects.create(
            item=self.item,
            resource=self.resource,
            requested_qty=Decimal("10"),
        )
        self.event = RequestEvent.objects.create(
            request=self.request,
            actor=self.user,
            action=RequestAction.APPROVED,
        )

    def assert_constraint_violation(self, callback):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                callback()

    def test_app_user_is_the_authentication_model(self):
        self.assertIs(get_user_model(), AppUser)
        self.assertEqual(self.user.get_full_name(), "Иванов Иван")
        self.assertEqual(self.user.get_short_name(), "Иванов Иван")

    def test_user_role_is_unique(self):
        UserRole.objects.create(user=self.user, role=self.role)

        self.assert_constraint_violation(
            lambda: UserRole.objects.create(user=self.user, role=self.role)
        )

    def test_annual_limit_is_unique_per_department_resource_and_year(self):
        AnnualLimit.objects.create(
            department=self.department,
            resource=self.resource,
            year=2027,
            approved_qty=Decimal("100"),
        )

        self.assert_constraint_violation(
            lambda: AnnualLimit.objects.create(
                department=self.department,
                resource=self.resource,
                year=2027,
                approved_qty=Decimal("200"),
            )
        )

    def test_annual_limit_rejects_negative_quantity(self):
        self.assert_constraint_violation(
            lambda: AnnualLimit.objects.create(
                department=self.department,
                resource=self.resource,
                year=2027,
                approved_qty=Decimal("-1"),
            )
        )

    def test_allocation_is_unique_per_department_and_resource(self):
        Allocation.objects.create(
            department=self.department,
            resource=self.resource,
            quantity=Decimal("5"),
        )

        self.assert_constraint_violation(
            lambda: Allocation.objects.create(
                department=self.department,
                resource=self.resource,
                quantity=Decimal("7"),
            )
        )

    def test_resource_balance_is_one_per_resource(self):
        ResourceBalance.objects.create(resource=self.resource, quantity=Decimal("3"))

        self.assert_constraint_violation(
            lambda: ResourceBalance.objects.create(
                resource=self.resource,
                quantity=Decimal("4"),
            )
        )

    def test_tariff_rejects_inverted_validity_period(self):
        self.assert_constraint_violation(
            lambda: Tariff.objects.create(
                resource=self.resource,
                rate=Decimal("1500"),
                billing_period="year",
                valid_from=date(2026, 1, 1),
                valid_to=date(2025, 1, 1),
            )
        )

    def test_tariff_rejects_negative_rate(self):
        self.assert_constraint_violation(
            lambda: Tariff.objects.create(
                resource=self.resource,
                rate=Decimal("-1"),
                billing_period="year",
                valid_from=date(2026, 1, 1),
            )
        )

    def test_annual_approval_change_is_unique_per_decision_and_component(self):
        limit = AnnualLimit.objects.create(
            department=self.department,
            resource=self.resource,
            year=2027,
            approved_qty=Decimal("10"),
        )
        AnnualApprovalChange.objects.create(
            annual_limit=limit,
            component=self.component,
            decision_event=self.event,
            qty_before=Decimal("10"),
            qty_after=Decimal("20"),
        )

        self.assert_constraint_violation(
            lambda: AnnualApprovalChange.objects.create(
                annual_limit=limit,
                component=self.component,
                decision_event=self.event,
                qty_before=Decimal("20"),
                qty_after=Decimal("30"),
            )
        )

    def test_resource_operation_execution_key_is_unique(self):
        ResourceOperation.objects.create(
            component=self.component,
            actor=self.user,
            decision_event=self.event,
            execution_key="request-1/execute-1",
            operation_seq=1,
            kind="allocate",
            quantity=Decimal("10"),
        )

        self.assert_constraint_violation(
            lambda: ResourceOperation.objects.create(
                component=self.component,
                actor=self.user,
                decision_event=self.event,
                execution_key="request-1/execute-1",
                operation_seq=2,
                kind="allocate",
                quantity=Decimal("10"),
            )
        )

    def test_request_defaults_to_draft(self):
        self.assertEqual(self.request.status, RequestStatus.DRAFT)
        self.assertEqual(self.request.kind, RequestKind.ANNUAL)

    def test_deleting_request_cascades_to_items_components_and_events(self):
        self.request.delete()

        self.assertFalse(RequestItem.objects.filter(pk=self.item.pk).exists())
        self.assertFalse(RequestComponent.objects.filter(pk=self.component.pk).exists())
        self.assertFalse(RequestEvent.objects.filter(pk=self.event.pk).exists())

    def test_state_import_links_balance_and_cost_observation_is_stored(self):
        state = StateImport.objects.create(
            source_batch_key="cmdb-2027-01",
            source_ref="CMDB",
            snapshot_at=timezone.now(),
            covered_through_seq=42,
        )
        balance = ResourceBalance.objects.create(
            resource=self.resource,
            quantity=Decimal("5"),
            state_import=state,
        )
        observation = CostObservation.objects.create(
            department=self.department,
            category=self.category,
            amount=Decimal("30000"),
            reporting_period="2027",
            source_ref="budget-2027",
        )

        self.assertEqual(balance.state_import, state)
        self.assertEqual(observation.amount, Decimal("30000"))
        self.assertEqual(observation.reporting_period, "2027")


class AdminSmokeTests(TestCase):
    def setUp(self):
        department = Department.objects.create(name="ДИТ")
        self.admin = AppUser.objects.create_superuser(
            username="admin",
            password="secret",
            display_name="Администратор",
            department=department,
        )
        self.client.force_login(self.admin)

    def test_admin_pages_open(self):
        for url in (
            "/admin/",
            "/admin/core/appuser/",
            "/admin/core/request/",
            "/admin/core/requestitem/",
            "/admin/core/requestcomponent/",
            "/admin/core/annualapprovalchange/",
            "/admin/core/resourceoperation/",
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
