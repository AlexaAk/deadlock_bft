from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from core.access import APPLICANT, DEPARTMENT_MANAGER
from core.models import (
    Allocation,
    AnnualLimit,
    AppUser,
    Department,
    Employee,
    Request,
    RequestStatus,
    Resource,
    ResourceBalance,
    Tariff,
    VirtualMachine,
)


class DemoSeedTests(TestCase):
    def test_catalog_profile_has_pdf_control_values_and_no_requests(self):
        call_command("seed_workspace_catalog_demo", stdout=StringIO())
        self.assertEqual(Department.objects.count(), 5)
        self.assertEqual(AppUser.objects.count(), 11)
        self.assertEqual(Resource.objects.count(), 40)
        self.assertEqual(VirtualMachine.objects.count(), 10)
        self.assertEqual(AnnualLimit.objects.filter(year=2026).count(), 15)
        self.assertEqual(ResourceBalance.objects.count(), 4)
        self.assertEqual(Tariff.objects.count(), 21)
        self.assertEqual(
            Resource.objects.get(name="Демо: Ноутбук Aquarius").parent.name,
            "Демо: Ноутбук",
        )
        self.assertEqual(
            ResourceBalance.objects.get(resource__name="Демо: vCPU").quantity, 8
        )
        self.assertEqual(
            Resource.objects.get(name="Демо: Ноутбук Aquarius").tariffs.get().rate,
            92000,
        )
        self.assertFalse(
            Resource.objects.get(name="Демо: Монитор Fplus 27″").tariffs.exists()
        )
        self.assertEqual(
            Allocation.objects.get(
                resource__name="Демо: Защита WAF",
                department__name="Дирекция заказных разработок",
            ).quantity,
            5,
        )
        author = AppUser.objects.get(username="workspace-demo-dev-applicant")
        self.assertEqual(len(author.display_name.split()), 3)
        self.assertEqual(author.department.name, "Дирекция заказных разработок")
        self.assertTrue(author.roles.filter(code=APPLICANT).exists())
        self.assertTrue(author.roles.filter(code=DEPARTMENT_MANAGER).exists())
        self.assertTrue(
            Employee.objects.filter(department=author.department, account=None).exists()
        )
        self.assertFalse(Request.objects.exists())

    def test_full_workflow_seed_preserves_existing_changes_on_repeat(self):
        call_command("seed_provision_workflow", stdout=StringIO())
        balance = ResourceBalance.objects.get(
            resource__name="Демо: лицензия Нейрошлюза"
        )
        balance.quantity = 7
        balance.save(update_fields=["quantity"])
        employee = Employee.objects.get(
            account__username="workspace-demo-dev-applicant"
        )
        employee.full_name = "Изменённое учебное имя"
        employee.save(update_fields=["full_name"])
        count = Employee.objects.count()

        call_command("seed_provision_workflow", stdout=StringIO())

        balance.refresh_from_db()
        employee.refresh_from_db()
        self.assertEqual(balance.quantity, 7)
        self.assertEqual(employee.full_name, "Изменённое учебное имя")
        self.assertEqual(Employee.objects.count(), count)
        self.assertEqual(Resource.objects.count(), 40)
        self.assertEqual(Request.objects.count(), 2)
        entry = Request.objects.get(author__username="workspace-demo-a")
        self.assertEqual(Department.objects.count(), 5)
        self.assertEqual(entry.status, RequestStatus.ON_REVIEW)
        self.assertEqual(entry.reviewer.username, "workspace-demo-reviewer")
        self.assertEqual(entry.approver.username, "workspace-demo-approver")
        self.assertEqual(entry.executor.username, "workspace-demo-executor")
        calls = Request.objects.get(title="Для созвонов")
        self.assertEqual(calls.status, RequestStatus.ON_REVIEW)
        self.assertEqual(calls.department.name, "Дирекция ИТ")
        self.assertEqual(calls.contact, "Зайцева Елена Игоревна")
        self.assertEqual(
            [
                (
                    item.recipients.count(),
                    component.requested_qty,
                    component.provided_estimate_amount,
                )
                for item in calls.items.order_by("pk")
                for component in item.components.all()
            ],
            [(3, 3, 12600), (3, 3, 11700), (0, 3, 4500)],
        )
        self.assertEqual(
            set(Tariff.objects.values_list("source_ref", flat=True)), {"Демо-данные"}
        )
