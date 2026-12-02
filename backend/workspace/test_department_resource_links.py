from django.test import TestCase

from core.models import (
    Allocation, AnnualLimit, AppUser, Category, Department, Resource,
    ResourceBalance, Role, StateImport, VirtualMachine,
)
from core.queries import _department_resources, department_resources
from django.utils import timezone


class DepartmentResourceLinksTests(TestCase):
    def setUp(self):
        self.department = Department.objects.create(name="Отдел")
        self.other = Department.objects.create(name="Другой отдел")
        self.actor = AppUser.objects.create_user(username="reader", department=self.department)
        self.actor.roles.add(Role.objects.create(code="applicant", name="Заявитель"))
        self.category = Category.objects.create(code="A", name="Оборудование")
        self.snapshot = StateImport.objects.create(source_batch_key="links-test", source_ref="test", snapshot_at=timezone.now(), covered_through_seq=0)
        self.resources = [Resource.objects.create(category=self.category, name=name, unit="шт.") for name in ("Нулевой", "Есть", "План", "Только пул", "Без основания")]
        self.zero, self.positive, self.planned, self.pool, self.unsupported = self.resources
        for resource, quantity in ((self.zero, 0), (self.positive, 2), (self.planned, 0)):
            Allocation.objects.create(department=self.department, resource=resource, quantity=quantity, state_import=self.snapshot)
        AnnualLimit.objects.create(department=self.department, resource=self.zero, year=2026, approved_qty=0)
        AnnualLimit.objects.create(department=self.department, resource=self.planned, year=2026, approved_qty=3)
        ResourceBalance.objects.create(resource=self.pool, quantity=99, state_import=self.snapshot)

    def ids(self, rows):
        return {row['resource'].pk for row in rows}

    def test_only_positive_allocation_or_approved_limit_supports_a_link(self):
        self.assertEqual(self.ids(department_resources(self.actor, 2026)), {self.positive.pk, self.planned.pk})
        self.assertTrue(Allocation.objects.filter(resource=self.zero, quantity=0).exists())
        planned = next(row for row in department_resources(self.actor, 2026) if row['resource'] == self.planned)
        self.assertEqual(planned['allocation'].quantity, 0)

    def test_assigned_ids_do_not_manufacture_ownership(self):
        self.assertEqual(_department_resources(self.department, 2026, {self.zero.pk, self.unsupported.pk}), [])
        self.assertEqual(self.ids(_department_resources(self.department, 2026, {self.positive.pk})), {self.positive.pk})

    def test_other_year_does_not_inherit_annual_limit(self):
        self.assertEqual(self.ids(department_resources(self.actor, 2027)), {self.positive.pk})

    def test_zero_after_release_disappears_but_partial_remains(self):
        Allocation.objects.filter(resource=self.positive).update(quantity=0)
        self.assertEqual(self.ids(department_resources(self.actor, 2026)), {self.planned.pk})
        Allocation.objects.filter(resource=self.positive).update(quantity=1)
        self.assertIn(self.positive.pk, self.ids(department_resources(self.actor, 2026)))

    def test_empty_department_and_full_catalog_remain_distinct(self):
        self.assertEqual(_department_resources(self.other, 2026), [])
        self.assertEqual(Resource.objects.count(), 5)
        self.client.force_login(self.actor)
        response = self.client.get('/workspace/resources/?year=2026')
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.zero.name)
        self.assertContains(response, self.positive.name)
