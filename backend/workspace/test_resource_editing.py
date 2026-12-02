from datetime import date, timedelta
from decimal import Decimal

from django.test import Client, TestCase
from django.utils import timezone

from core.models import (
    Allocation,
    AnnualLimit,
    AppUser,
    Category,
    CostMethod,
    Department,
    Resource,
    ResourceBalance,
    ResourceFormRole,
    Role,
    StateImport,
    Tariff,
    VirtualMachine,
)
from core.services.estimates import resource_tariff


class ResourceEditingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.department = Department.objects.create(name="Отдел")
        cls.dit = AppUser.objects.create_user(username="dit", department=cls.department)
        cls.dit.roles.add(Role.objects.create(code="dit", name="ДИТ"))
        cls.applicant = AppUser.objects.create_user(
            username="applicant", department=cls.department
        )
        cls.applicant.roles.add(Role.objects.create(code="applicant", name="Заявитель"))
        cls.category = Category.objects.create(code="A", name="Оборудование")
        cls.resource = Resource.objects.create(
            category=cls.category, name="Монитор", unit="шт."
        )

    def test_creates_variant_and_archives_the_whole_object_without_deleting_it(self):
        self.client.force_login(self.dit)
        self.assertRedirects(
            self.client.post(
                "/workspace/costs/new/",
                {
                    "category": self.category.pk,
                    "name": "Ноутбук",
                    "unit": "шт.",
                    "has_variants": "on",
                },
            ),
            "/workspace/costs/",
        )
        parent = Resource.objects.get(name="Ноутбук")
        self.assertRedirects(
            self.client.post(
                f"/workspace/costs/{parent.pk}/variants/new/",
                {"name": "Модель A", "unit": "шт."},
            ),
            "/workspace/costs/",
        )
        variant = Resource.objects.get(parent=parent)
        self.assertRedirects(
            self.client.post(f"/workspace/costs/{parent.pk}/archive/"),
            "/workspace/costs/?archived=1",
        )
        parent.refresh_from_db()
        variant.refresh_from_db()
        self.assertFalse(parent.is_active)
        self.assertFalse(variant.is_active)
        self.assertContains(self.client.get("/workspace/costs/?archived=1"), "Модель A")

    def test_new_zero_tariff_preserves_old_rate_and_closes_its_period(self):
        today = timezone.localdate()
        Resource.objects.filter(pk=self.resource.pk).update(
            cost_method=CostMethod.MANUAL
        )
        previous = Tariff.objects.create(
            resource=self.resource,
            rate=90,
            billing_period="once",
            valid_from=today - timedelta(days=5),
        )
        self.client.force_login(self.dit)
        self.assertRedirects(
            self.client.post(
                f"/workspace/costs/{self.resource.pk}/tariffs/new/",
                {
                    "rate": "0",
                    "currency": "RUB",
                    "billing_period": "once",
                    "valid_from": today.isoformat(),
                    "source_ref": "Уточнение договора",
                },
            ),
            "/workspace/costs/",
        )
        previous.refresh_from_db()
        self.assertEqual(previous.rate, Decimal("90"))
        self.assertEqual(previous.valid_to, today - timedelta(days=1))
        self.assertEqual(self.resource.tariffs.get(valid_from=today).rate, Decimal("0"))
        self.resource.refresh_from_db()
        self.assertEqual(self.resource.cost_method, CostMethod.TARIFF)

    def test_applicant_cannot_write_either_screen(self):
        self.client.force_login(self.applicant)
        self.assertContains(self.client.get("/workspace/costs/"), "Монитор")
        for path in (
            "/workspace/costs/new/",
            f"/workspace/costs/{self.resource.pk}/archive/",
            f"/workspace/resources/state/{self.department.pk}/",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path).status_code, 403)

    def test_write_requires_csrf_even_for_dit(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.dit)
        for path in (
            f"/workspace/costs/{self.resource.pk}/archive/",
            f"/workspace/resources/state/{self.department.pk}/",
        ):
            with self.subTest(path=path):
                self.assertEqual(client.post(path).status_code, 403)

    def test_blank_price_ends_the_rate_without_inserting_a_zero(self):
        today = timezone.localdate()
        previous = Tariff.objects.create(
            resource=self.resource,
            rate=90,
            billing_period="once",
            valid_from=today - timedelta(days=5),
        )
        self.client.force_login(self.dit)
        self.assertRedirects(
            self.client.post(
                f"/workspace/costs/{self.resource.pk}/tariffs/new/",
                {
                    "rate": "",
                    "valid_from": today.isoformat(),
                    "source_ref": "Уточнение",
                },
            ),
            "/workspace/costs/",
        )
        previous.refresh_from_db()
        self.assertEqual(previous.valid_to, today - timedelta(days=1))
        self.assertEqual(self.resource.tariffs.count(), 1)
        self.assertContains(self.client.get("/workspace/costs/"), "Стоимость не задана")

    def test_same_start_replacement_preserves_history_and_one_effective_rate(self):
        year = timezone.localdate().year + 1
        start = date(year, 1, 1)
        previous = Tariff.objects.create(
            resource=self.resource,
            rate=9,
            billing_period="year",
            valid_from=start,
            source_ref="Прежняя версия",
        )
        self.client.force_login(self.dit)
        self.assertRedirects(
            self.client.post(
                f"/workspace/costs/{self.resource.pk}/tariffs/new/",
                {
                    "rate": "6",
                    "currency": "RUB",
                    "billing_period": "year",
                    "valid_from": start.isoformat(),
                    "source_ref": "Уточнение",
                },
            ),
            "/workspace/costs/",
        )
        previous.refresh_from_db()
        self.assertEqual(previous.rate, Decimal("9"))
        self.assertEqual(self.resource.tariffs.count(), 2)
        self.assertEqual(resource_tariff(self.resource, year).rate, Decimal("6"))

    def test_current_price_prefill_history_and_midyear_estimate(self):
        today = timezone.localdate()
        old = Tariff.objects.create(resource=self.resource, rate=39,
            billing_period="once", valid_from=today-timedelta(days=5),
            valid_to=today-timedelta(days=1), source_ref="История")
        current = Tariff.objects.create(resource=self.resource, rate=70,
            billing_period="once", valid_from=today, source_ref="Текущая")
        self.client.force_login(self.dit)
        page = self.client.get(f"/workspace/costs/{self.resource.pk}/tariffs/new/")
        self.assertEqual(page.context["form"]["rate"].value(), current.rate)
        self.assertEqual(resource_tariff(self.resource, today.year).pk, current.pk)
        catalog = self.client.get("/workspace/costs/")
        row = catalog.context["catalog_groups"][0]["objects"][0]["resource"]
        self.assertEqual(row.current_price.pk, current.pk)
        self.assertEqual([t.pk for t in row.other_prices], [old.pk])
        self.assertContains(catalog, "Изменить стоимость")
        current.valid_to = today
        current.save()
        Tariff.objects.create(resource=self.resource, rate=100,
            billing_period="once", valid_from=today+timedelta(days=1), source_ref="Будущая")
        self.assertEqual(resource_tariff(self.resource, today.year).pk, current.pk)

    def test_overlapping_legacy_rates_are_not_a_current_price(self):
        today = timezone.localdate()
        rates = [
            Tariff.objects.create(
                resource=self.resource,
                rate=rate,
                billing_period="once",
                valid_from=today - timedelta(days=offset),
                source_ref="Несогласованный импорт",
            )
            for rate, offset in ((39, 5), (70, 1))
        ]
        self.client.force_login(self.dit)
        catalog = self.client.get("/workspace/costs/")
        row = catalog.context["catalog_groups"][0]["objects"][0]["resource"]
        self.assertIsNone(row.current_price)
        self.assertCountEqual([row.pk for row in row.other_prices], [r.pk for r in rates])
        self.assertIsNone(resource_tariff(self.resource, today.year))
        self.assertContains(catalog, "Стоимость не задана — уточняется ДИТ.")
        self.assertEqual(self.resource.tariffs.count(), 2)

    def state_payload(self, url, **overrides):
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        return {
            "revision": page.context["form"].initial["revision"],
            "snapshot_date": timezone.localdate().isoformat(),
            "reason": "Инвентаризация",
            "rows-TOTAL_FORMS": "1",
            "rows-INITIAL_FORMS": "0",
            "rows-0-resource": self.resource.pk,
            "rows-0-quantity": "4",
            "machines-TOTAL_FORMS": "0",
            "machines-INITIAL_FORMS": "0",
            **overrides,
        }

    def test_partial_snapshot_updates_fact_without_touching_pool_and_rejects_retry(
        self,
    ):
        self.client.force_login(self.dit)
        other = Resource.objects.create(
            category=self.category, name="Кабель", unit="шт."
        )
        omitted = Allocation.objects.create(
            department=self.department, resource=other, quantity=7
        )
        pool = ResourceBalance.objects.create(resource=self.resource, quantity=9)
        limit = AnnualLimit.objects.create(
            department=self.department,
            resource=self.resource,
            year=timezone.localdate().year,
            approved_qty=14,
        )
        url = f"/workspace/resources/state/{self.department.pk}/"
        payload = self.state_payload(url)
        self.assertRedirects(
            self.client.post(url, payload),
            f"/workspace/resources/?department={self.department.pk}",
        )
        saved = Allocation.objects.get(
            department=self.department, resource=self.resource
        )
        self.assertEqual(saved.quantity, Decimal("4"))
        self.assertIsNotNone(saved.state_import_id)
        pool.refresh_from_db()
        limit.refresh_from_db()
        omitted.refresh_from_db()
        self.assertEqual(pool.quantity, Decimal("9"))
        self.assertEqual(limit.approved_qty, Decimal("14"))
        self.assertEqual(omitted.quantity, Decimal("7"))
        self.assertEqual(self.client.post(url, payload).status_code, 409)

    def test_vm_snapshot_applies_only_the_difference_and_records_the_audit(self):
        self.client.force_login(self.dit)
        virtual = Category.objects.create(code="vm", name="Виртуализация")
        for role, quantity in (
            (ResourceFormRole.VM_CPU, 11),
            (ResourceFormRole.VM_RAM, 22),
            (ResourceFormRole.VM_HDD, 120),
        ):
            resource = Resource.objects.create(
                category=virtual, name=role.label, unit="ед.", form_role=role
            )
            Allocation.objects.create(
                department=self.department, resource=resource, quantity=quantity
            )
        machine = VirtualMachine.objects.create(
            department=self.department, name="app-01", vcpu=2, ram=4, hdd=20
        )
        url = f"/workspace/resources/state/{self.department.pk}/"
        payload = self.state_payload(
            url,
            **{
                "rows-0-quantity": "",
                "machines-TOTAL_FORMS": "1",
                "machines-0-machine": machine.pk,
                "machines-0-vcpu": "3",
                "machines-0-ram": "5",
                "machines-0-hdd": "25",
            },
        )
        self.assertEqual(self.client.post(url, payload).status_code, 302)
        self.assertEqual(
            dict(
                self.department.allocations.values_list(
                    "resource__form_role", "quantity"
                )
            ),
            {
                "vm_cpu": Decimal("12"),
                "vm_ram": Decimal("23"),
                "vm_hdd": Decimal("125"),
            },
        )
        machine.refresh_from_db()
        self.assertEqual(machine.hdd, Decimal("25"))
        audit = StateImport.objects.get(
            actor=self.dit, department=self.department
        ).audit
        self.assertEqual(audit["reason"], "Инвентаризация")
        self.assertEqual(Decimal(audit["machines"][0]["before"]["hdd"]), Decimal("20"))
        self.assertEqual(Decimal(audit["machines"][0]["after"]["hdd"]), Decimal("25"))

    def test_invalid_virtual_machine_rejects_all_positions_in_the_same_save(self):
        self.client.force_login(self.dit)
        url = f"/workspace/resources/state/{self.department.pk}/"
        payload = self.state_payload(
            url,
            **{
                "machines-TOTAL_FORMS": "1",
                "machines-0-name": "Новая",
                "machines-0-vcpu": "0",
                "machines-0-ram": "4",
                "machines-0-hdd": "20",
            },
        )
        self.assertEqual(self.client.post(url, payload).status_code, 400)
        self.assertFalse(Allocation.objects.exists())
        self.assertFalse(StateImport.objects.exists())

    def test_unknown_vm_parameters_do_not_block_an_unrelated_resource_update(self):
        self.client.force_login(self.dit)
        url = f"/workspace/resources/state/{self.department.pk}/"
        payload = self.state_payload(
            url, **{"machines-TOTAL_FORMS": "1", "machines-0-name": "Не обследована"}
        )
        self.assertEqual(self.client.post(url, payload).status_code, 302)
        self.assertFalse(VirtualMachine.objects.exists())
        self.assertTrue(Allocation.objects.filter(resource=self.resource).exists())
