from django.db import IntegrityError, transaction
from django.test import TestCase

from core.models import AppUser, Department, Employee
from workspace.db_forms import EmployeeForm


class FreeEmployeeLoginsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.department = Department.objects.create(name="Отдел")
        cls.other = Department.objects.create(name="Другой отдел")
        cls.current = AppUser.objects.create(username="current", department=cls.department)
        cls.free = AppUser.objects.create(username="free", department=cls.department)
        cls.busy = AppUser.objects.create(username="busy", department=cls.department)
        cls.inactive = AppUser.objects.create(
            username="inactive", department=cls.department, is_active=False
        )
        cls.foreign = AppUser.objects.create(username="foreign", department=cls.other)
        cls.employee = Employee.objects.create(
            department=cls.department, full_name="Иван Иванов", account=cls.current
        )
        Employee.objects.create(
            department=cls.department, full_name="Пётр Петров", account=cls.busy
        )

    def form(self, account="", edit=True):
        return EmployeeForm(
            {"full_name": "Анна Иванова", "account": account, "revision": 1},
            department_id=self.department.pk,
            instance=Employee.objects.get(pk=self.employee.pk) if edit else None,
        )

    def test_only_real_active_unlinked_accounts_are_offered(self):
        for edit in (True, False):
            self.assertQuerySetEqual(
                self.form(edit=edit).fields["account"].queryset,
                [self.free], ordered=False,
            )

    def test_keep_preserves_current_even_when_account_is_inactive(self):
        self.current.is_active = False
        self.current.save(update_fields=["is_active"])
        form = self.form()
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.account_id, self.current.pk)

    def test_direct_post_of_occupied_inactive_or_foreign_account_is_rejected(self):
        for account in (self.current, self.busy, self.inactive, self.foreign):
            with self.subTest(account=account.username):
                form = self.form(account.pk)
                self.assertFalse(form.is_valid())
                self.assertIn("account", form.errors)

    def test_free_account_can_replace_current_and_create_employee(self):
        form = self.form(self.free.pk)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.account_id, self.free.pk)
        create = self.form(self.current.pk, edit=False)
        self.assertTrue(create.is_valid(), create.errors)
        employee = create.save(commit=False)
        employee.department = self.department
        employee.save()
        self.assertEqual(employee.account_id, self.current.pk)

    def test_account_claimed_after_validation_is_protected_by_unique_constraint(self):
        form = self.form(self.free.pk)
        self.assertTrue(form.is_valid(), form.errors)
        Employee.objects.create(
            department=self.department, full_name="Конкурентная запись", account=self.free
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            form.save()
