from datetime import date
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.test import Client, TestCase
from django.utils import timezone

from core.models import (
    Allocation,
    AnnualLimit,
    AppUser,
    Category,
    Department,
    Employee,
    Request,
    RequestEvent,
    Resource,
    ResourceBalance,
    ResourceFormRole,
    Role,
    Tariff,
    VirtualMachine,
)


class DatabaseWorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        first = Department.objects.create(name="Первый отдел")
        second = Department.objects.create(name="Второй отдел")
        role = Role.objects.create(code="applicant", name="Заявитель")
        cls.author = AppUser.objects.create_user(
            username="author",
            password="test-pass",
            department=first,
            display_name="Заявитель первого отдела",
        )
        cls.outsider = AppUser.objects.create_user(
            username="outsider",
            department=second,
            display_name="Заявитель второго отдела",
        )
        cls.author.roles.add(role)
        cls.outsider.roles.add(role)
        category = Category.objects.create(code="A", name="Оборудование")
        cls.resource = Resource.objects.create(
            category=category,
            name="Тестовый ресурс",
            unit="шт.",
            quantity_basis_rule="additional",
        )

    def payload(self, **overrides):
        year = timezone.localdate().year
        return {
            "kind": "provide",
            "title": "Проверка формы",
            "year": str(year + (overrides.get("kind") == "annual")),
            "reason": "Причина закупки",
            "action": "submit",
            "rows-TOTAL_FORMS": "1",
            "rows-INITIAL_FORMS": "0",
            "rows-0-resource": str(self.resource.pk),
            "rows-0-quantity": "2",
            "rows-0-basis": "additional",
            **overrides,
        }

    def test_title_is_required_for_each_kind(self):
        self.client.force_login(self.author)
        for kind in ("provide", "annual", "release"):
            with self.subTest(kind=kind):
                response = self.client.post(
                    "/workspace/requests/new/", self.payload(kind=kind, title=" ")
                )
                self.assertTrue(response.context["form"].has_error("title", "required"))
        self.assertFalse(Request.objects.exists())

    def test_live_totals_use_valid_rows_without_requiring_request_reason(self):
        self.client.force_login(self.author)
        Tariff.objects.create(
            resource=self.resource,
            rate=Decimal("125"),
            valid_from=date(2020, 1, 1),
            currency="RUB",
            billing_period="once",
            source_ref="Синтетический тариф",
        )
        response = self.client.post(
            "/workspace/requests/new/",
            self.payload(
                action="totals",
                reason="",
                **{"rows-TOTAL_FORMS": "2", "rows-1-quantity": "1"},
            ),
        )
        self.assertTemplateUsed(response, "workspace/db/cost_totals.html")
        self.assertContains(response, "от 250 ₽ · разово")
        self.assertFalse(Request.objects.exists())

    def test_operational_draft_saves_mixed_categories_with_repeated_catalog_rows(self):
        self.client.force_login(self.author)
        other = Resource.objects.create(
            category=Category.objects.create(code="G", name="Лицензии"),
            name="Лицензия",
            unit="лицензия",
        )
        response = self.client.post(
            "/workspace/requests/new/",
            self.payload(
                action="draft",
                **{
                    "rows-TOTAL_FORMS": 3,
                    "rows-1-resource": self.resource.pk,
                    "rows-1-quantity": 3,
                    "rows-2-resource": other.pk,
                    "rows-2-quantity": 1,
                },
            ),
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Request.objects.get().items.count(), 3)

    @patch("django.utils.timezone.localdate", return_value=date(2026, 12, 2))
    def test_quarter_is_restricted_only_for_current_year(self, _localdate):
        self.client.force_login(self.author)
        url = "/workspace/requests/new/"
        past = {"rows-0-quarter": "2"}
        invalid = self.client.post(url, self.payload(action="draft", **past))
        self.assertEqual(invalid.status_code, 200)
        self.assertTrue(invalid.context["rows"].forms[0].has_error("quarter"))
        self.assertFalse(Request.objects.exists())
        future = self.client.post(
            url, self.payload(kind="annual", action="draft", **past)
        )
        self.assertEqual(future.status_code, 302)

    def test_request_for_a_missing_variant_has_no_price_even_with_a_parent_rate(self):
        self.client.force_login(self.author)
        self.resource.has_variants = True
        self.resource.save(update_fields=["has_variants"])
        Tariff.objects.create(
            resource=self.resource,
            rate=Decimal("125"),
            valid_from=date(2020, 1, 1),
            currency="RUB",
            billing_period="once",
            source_ref="Ставка объекта, а не варианта",
        )
        response = self.client.post(
            "/workspace/requests/new/",
            self.payload(**{"rows-0-alternative": "Монитор с USB-C"}),
        )
        self.assertEqual(response.status_code, 302)
        component = Request.objects.get().items.get().components.get()
        self.assertIsNone(component.provided_estimate_amount)
        self.assertIsNone(component.tariff_id)

    def test_new_request_defaults_to_linked_contact_without_overriding_saved_choice(
        self,
    ):
        linked = Employee.objects.create(
            department=self.author.department,
            full_name="Автор заявки",
            account=self.author,
        )
        coworker = Employee.objects.create(
            department=self.author.department, full_name="Другой контакт"
        )
        self.client.force_login(self.author)
        url = "/workspace/requests/new/"
        self.assertEqual(
            self.client.get(url).context["form"]["contact"].value(), linked.pk
        )
        for contact in (coworker, None):
            with self.subTest(contact=contact):
                response = self.client.post(
                    url,
                    self.payload(action="draft", contact=contact.pk if contact else ""),
                )
                self.assertEqual(response.status_code, 302)
                entry = Request.objects.latest("pk")
                self.assertEqual(entry.contact_employee, contact)
                self.assertEqual(entry.author, self.author)
                edit = self.client.get(f"/workspace/requests/{entry.pk}/edit/")
                self.assertEqual(
                    edit.context["form"]["contact"].value(),
                    contact.pk if contact else None,
                )

    def test_request_metadata_is_saved_and_contact_is_scoped(self):
        coworker = Employee.objects.create(
            department=self.author.department, full_name="Петрова Анна Ильинична"
        )
        outsider = Employee.objects.create(
            department=self.outsider.department, full_name="Другой сотрудник"
        )
        self.client.force_login(self.author)
        url = "/workspace/requests/new/"
        page = self.client.get(url)
        self.assertContains(page, 'name="contact"')
        self.assertContains(page, coworker.full_name)
        self.assertNotContains(page, outsider.full_name)
        payload = self.payload(title="Ноутбук для проекта", desired_date="2027-03-15")
        denied = self.client.post(url, {**payload, "contact": outsider.pk})
        self.assertEqual(denied.status_code, 200)
        self.assertFalse(Request.objects.exists())

        response = self.client.post(url, {**payload, "contact": coworker.pk})
        self.assertEqual(response.status_code, 302)
        entry = Request.objects.get()
        self.assertEqual(entry.title, "Ноутбук для проекта")
        self.assertEqual(entry.desired_date, date(2027, 3, 15))
        self.assertEqual(entry.contact, coworker.full_name)
        self.assertEqual(
            entry.events.last().after_data["contact_employee_id"], coworker.pk
        )
        self.assertContains(self.client.get(response.url), entry.title)
        self.assertContains(self.client.get("/workspace/requests/"), entry.title)

    @patch("django.utils.timezone.localdate", return_value=date(2026, 4, 1))
    def test_variant_and_quarter_survive_a_draft_round_trip(self, _localdate):
        self.client.force_login(self.author)
        url = "/workspace/requests/new/"
        parent = Resource.objects.create(
            category=self.resource.category,
            name="Ноутбук",
            unit="шт.",
            has_variants=True,
        )
        self.resource.parent = parent
        self.resource.save()
        payload = self.payload(
            action="draft",
            **{
                "rows-0-category": self.resource.category_id,
                "rows-0-object": parent.pk,
                "rows-0-quarter": "2",
            },
        )
        unrelated = Resource.objects.create(
            category=self.resource.category, name="Монитор", unit="шт."
        )
        rejected = self.client.post(url, {**payload, "rows-0-object": unrelated.pk})
        self.assertIn("resource", rejected.context["rows"].forms[0].errors)
        self.assertFalse(Request.objects.exists())

        response = self.client.post(url, payload)
        self.assertEqual(response.status_code, 302)
        entry = Request.objects.get()
        self.assertEqual(entry.items.get().components.get().resource, self.resource)
        self.assertEqual(entry.items.get().form_data["quarter"], "2")
        page = self.client.get(f"/workspace/requests/{entry.pk}/edit/")
        self.assertEqual(page.context["rows"].forms[0]["quarter"].value(), "2")

    def test_partial_vm_release_has_one_position_and_checks_final_configuration(self):
        category = Category.objects.create(code="vm", name="Виртуализация")
        resources = []
        for role in (
            ResourceFormRole.VM_CPU,
            ResourceFormRole.VM_RAM,
            ResourceFormRole.VM_HDD,
        ):
            resource = Resource.objects.create(
                category=category, name=role.label, unit=role.label, form_role=role
            )
            Allocation.objects.create(
                department=self.author.department, resource=resource, quantity=40
            )
            resources.append(resource)
        machine = VirtualMachine.objects.create(
            department=self.author.department, name="test-vm", vcpu=2, ram=4, hdd=40
        )
        foreign = VirtualMachine.objects.create(
            department=self.outsider.department,
            name="foreign-vm",
            vcpu=2,
            ram=4,
            hdd=40,
        )
        self.client.force_login(self.author)
        url = "/workspace/requests/new/"
        payload = self.payload(
            kind="release",
            **{
                "rows-0-resource": resources[0].pk,
                "rows-0-virtual_machine": machine.pk,
                "rows-0-vcpu": "",
                "rows-0-ram": "4",
                "rows-0-hdd": "10",
            },
        )
        self.assertEqual(self.client.post(url, payload).status_code, 200)
        self.assertFalse(Request.objects.exists())
        payload["rows-0-ram"] = "2"
        rejected = self.client.post(
            url, {**payload, "rows-0-virtual_machine": foreign.pk}
        )
        self.assertIn("virtual_machine", rejected.context["rows"].forms[0].errors)
        self.assertFalse(Request.objects.exists())
        self.assertEqual(self.client.post(url, payload).status_code, 302)
        item = Request.objects.get().items.get()
        self.assertEqual(item.virtual_machine, machine)
        self.assertEqual(
            dict(item.components.values_list("resource__form_role", "requested_qty")),
            {"vm_ram": Decimal(2), "vm_hdd": Decimal(10)},
        )
        machine.refresh_from_db()
        self.assertEqual((machine.vcpu, machine.ram, machine.hdd), (2, 4, 40))

    def test_login_submit_and_read_from_another_session(self):
        self.assertRedirects(
            self.client.get("/workspace/requests/"),
            "/workspace/login/?next=/workspace/requests/",
        )
        self.client.post(
            "/workspace/login/",
            {"username": "author", "password": "test-pass"},
        )
        response = self.client.post("/workspace/requests/new/", self.payload())
        self.assertEqual(response.status_code, 302)
        entry = Request.objects.get()
        self.assertEqual(entry.author, self.author)
        self.assertEqual(entry.department, self.author.department)
        self.assertEqual(entry.status, "on_review")
        self.assertEqual(entry.items.get().components.get().requested_qty, 2)
        self.assertEqual(
            list(entry.events.values_list("action", flat=True)),
            ["created", "submitted"],
        )
        other_session = Client()
        other_session.force_login(self.author)
        self.assertContains(
            other_session.get("/workspace/requests/"), f'href="/workspace/requests/{entry.pk}/"'
        )
        self.assertContains(other_session.get(response.url), "Тестовый ресурс")
        other_session.force_login(self.outsider)
        self.assertEqual(other_session.get(response.url).status_code, 404)
        self.assertNotContains(
            other_session.get("/workspace/requests/"), f'href="/workspace/requests/{entry.pk}/"'
        )

    def test_invalid_quantity_does_not_save(self):
        self.client.force_login(self.author)
        response = self.client.post(
            "/workspace/requests/new/",
            self.payload(**{"rows-0-quantity": "1.5"}),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("quantity", response.context["rows"].forms[0].errors)
        self.assertFalse(Request.objects.exists())

    def test_equipment_checks_selected_recipients_on_preview_and_submit(self):
        coworker = Employee.objects.create(
            department=self.author.department, full_name="Получатель из отдела"
        )
        self.client.force_login(self.author)
        url = "/workspace/requests/new/"
        for action in ("preview", "submit"):
            with self.subTest(action=action):
                response = self.client.post(
                    url,
                    self.payload(action=action, **{"rows-0-recipients": [coworker.pk]}),
                )
                self.assertEqual(response.status_code, 200)
                self.assertTrue(
                    response.context["rows"].forms[0].has_error("recipients")
                )
                self.assertNotContains(response, "Поля прошли проверку")
                self.assertFalse(Request.objects.exists())
        self.assertEqual(
            self.client.post(url, self.payload(action="submit")).status_code, 302
        )

    def test_preview_calculates_cost_and_deficit_without_saving(self):
        self.client.force_login(self.author)
        Allocation.objects.create(
            department=self.author.department,
            resource=self.resource,
            quantity=0,
        )
        AnnualLimit.objects.create(
            department=self.author.department,
            resource=self.resource,
            year=timezone.localdate().year,
            approved_qty=10,
        )
        ResourceBalance.objects.create(resource=self.resource, quantity=10)
        Tariff.objects.create(
            resource=self.resource,
            rate=1500,
            billing_period="year",
            valid_from=date(timezone.localdate().year, 1, 1),
            source_ref="Синтетическая ставка",
        )
        payload = self.payload(**{"rows-0-quantity": "20", "action": "preview"})
        response = self.client.post("/workspace/requests/new/", payload)
        self.assertContains(response, "Тестовый ресурс × 20 шт.")
        self.assertNotContains(response, "Синтетическая ставка")
        self.assertEqual(
            response.context["estimates"][0].provided_cost, Decimal("30000")
        )
        self.assertEqual(
            response.context["estimates"][0].additional_cost, Decimal("15000")
        )
        self.assertEqual(response.context["estimates"][0].deficit, 10)
        self.assertFalse(Request.objects.exists())
        payload["action"] = "submit"
        response = self.client.post("/workspace/requests/new/", payload)
        self.assertEqual(response.status_code, 302)
        component = Request.objects.get().items.get().components.get()
        self.assertEqual(component.provided_estimate_amount, Decimal("30000"))
        self.assertEqual(component.additional_approval_qty, 10)
        self.assertEqual(component.tariff_rate, 1500)

    def test_missing_tariff_is_not_saved_as_zero(self):
        self.client.force_login(self.author)
        response = self.client.post(
            "/workspace/requests/new/", self.payload(kind="annual")
        )
        self.assertEqual(response.status_code, 302)
        component = Request.objects.get().items.get().components.get()
        self.assertIsNone(component.provided_estimate_amount)
        self.assertEqual(component.provided_estimate_stage, "unknown")
        self.assertContains(self.client.get(response.url), "Стоимость не рассчитана")

    def test_submit_existing_draft_keeps_id_and_rejects_stale_post(self):
        self.client.force_login(self.author)
        draft = self.client.post(
            "/workspace/requests/new/",
            self.payload(action="draft"),
        )
        entry = Request.objects.get()
        edit_url = f"{draft.url}edit/"
        edit_page = self.client.get(edit_url)
        self.assertContains(edit_page, "Тестовый ресурс")
        payload = self.payload(
            revision=str(entry.events.latest("pk").pk),
            **{"rows-INITIAL_FORMS": edit_page.context["rows"].initial_form_count()},
        )
        submission = self.client.post(edit_url, payload)
        self.assertRedirects(submission, draft.url)
        self.assertEqual(self.client.post(edit_url, payload).status_code, 409)
        entry.refresh_from_db()
        self.assertEqual(entry.version, 1)
        self.assertEqual(entry.status, "on_review")
        self.assertEqual(Request.objects.count(), 1)

    def test_release_cannot_exceed_department_allocation(self):
        self.client.force_login(self.author)
        Allocation.objects.create(
            department=self.author.department,
            resource=self.resource,
            quantity=1,
        )
        response = self.client.post(
            "/workspace/requests/new/", self.payload(kind="release")
        )
        self.assertIn("quantity", response.context["rows"].forms[0].errors)
        self.assertFalse(Request.objects.exists())

    def test_resources_distinguish_own_fact_annual_volume_and_zero_pool(self):
        Allocation.objects.create(
            department=self.author.department,
            resource=self.resource,
            quantity=7,
        )
        Allocation.objects.create(
            department=self.outsider.department,
            resource=self.resource,
            quantity=115,
        )
        AnnualLimit.objects.create(
            department=self.author.department,
            resource=self.resource,
            year=2027,
            approved_qty=12,
        )
        ResourceBalance.objects.create(resource=self.resource, quantity=0)
        self.client.force_login(self.author)
        response = self.client.get(
            "/workspace/resources/",
            {"year": 2027, "dept": self.outsider.department_id},
        )
        self.assertContains(response, "Первый отдел")
        self.assertNotContains(response, "Второй отдел")
        row = response.context["resource_rows"][0]
        self.assertEqual(row["allocation"].quantity, 7)
        self.assertEqual(row["annual"].approved_qty, 12)
        self.assertEqual(row["balance"].quantity, 0)

    def test_catalog_lists_tariff_source(self):
        Tariff.objects.create(
            resource=self.resource,
            rate=1500,
            billing_period="year",
            valid_from=date(2027, 1, 1),
            source_ref="Ставка из каталога",
        )
        self.client.force_login(self.author)
        self.assertContains(self.client.get("/workspace/costs/"), "Ставка из каталога")

    def test_out_of_range_estimate_stays_unknown(self):
        Tariff.objects.create(
            resource=self.resource,
            rate=Decimal("99999999999999"),
            billing_period="year",
            valid_from=date(2027, 1, 1),
            source_ref="Ставка из каталога",
        )
        self.client.force_login(self.author)
        response = self.client.post(
            "/workspace/requests/new/",
            self.payload(kind="annual", **{"rows-0-quantity": "99999999999999"}),
        )
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(
            Request.objects.get().items.get().components.get().provided_estimate_amount
        )

    def test_year_is_derived_and_tampered_year_is_rejected(self):
        self.client.force_login(self.author)
        url = "/workspace/requests/new/"
        year = timezone.localdate().year
        for kind, expected in (
            ("provide", year),
            ("release", year),
            ("annual", year + 1),
        ):
            with self.subTest(kind=kind):
                result = self.client.post(url, self.payload(kind=kind, year=year - 1))
                self.assertIn("year", result.context["form"].errors)
            if kind != "release":
                data = self.payload(kind=kind)
                del data["year"]
                result = self.client.post(url, data)
                self.assertEqual(result.status_code, 302)
                self.assertEqual(Request.objects.latest("pk").year, expected)

    def test_zero_equipment_does_not_save(self):
        self.client.force_login(self.author)
        response = self.client.post(
            "/workspace/requests/new/",
            self.payload(**{"rows-0-quantity": 0}),
        )
        self.assertIn("quantity", response.context["rows"].forms[0].errors)
        self.assertFalse(Request.objects.exists())

    def test_server_owned_fields_are_rejected(self):
        self.client.force_login(self.author)
        for key in ("department_id", "author_id", "rows-0-price"):
            with self.subTest(key=key):
                response = self.client.post(
                    "/workspace/requests/new/",
                    self.payload(**{key: "999"}),
                )
                self.assertContains(response, "Поля, которые заполняет сервер")
                self.assertFalse(Request.objects.exists())

    def test_catalog_admin_requires_dit_role_even_with_change_permission(self):
        self.author.is_staff = True
        self.author.save(update_fields=["is_staff"])
        self.author.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="core", codename="change_resource"
            ),
        )
        self.client.force_login(self.author)
        response = self.client.post(
            f"/admin/core/resource/{self.resource.pk}/change/",
            {
                "category": self.resource.category_id,
                "name": "Новое имя",
                "unit": "шт.",
                "cost_method": "tariff",
                "_save": "1",
            },
        )
        self.assertEqual(response.status_code, 403)
        self.resource.refresh_from_db()
        self.assertEqual(self.resource.name, "Тестовый ресурс")

    def test_preview_labels_partial_total(self):
        year = timezone.localdate().year
        Tariff.objects.create(
            resource=self.resource,
            rate=5000,
            billing_period="year",
            valid_from=date(year, 1, 1),
            source_ref="Ставка",
        )
        unknown = Resource.objects.create(
            category=self.resource.category,
            name="Без цены",
            unit="шт.",
        )
        self.client.force_login(self.author)
        response = self.client.post(
            "/workspace/requests/new/",
            self.payload(
                action="preview",
                **{
                    "rows-TOTAL_FORMS": 2,
                    "rows-1-resource": unknown.pk,
                    "rows-1-quantity": 1,
                    "rows-1-basis": "additional",
                },
            ),
        )
        self.assertContains(response, "от 10")
        self.assertFalse(Request.objects.exists())

    def test_summary_reads_latest_submission_and_skips_unsubmitted_changes(self):
        year = timezone.localdate().year
        Tariff.objects.create(
            resource=self.resource,
            rate=5000,
            billing_period="year",
            valid_from=date(year, 1, 1),
            source_ref="Ставка",
        )
        self.client.force_login(self.author)
        self.client.post("/workspace/requests/new/", self.payload())
        entry = Request.objects.get()
        entry.status = "rework"
        entry.save(update_fields=["status"])
        entry.items.get().components.update(provided_estimate_amount=15000)
        self.client.post("/workspace/requests/new/", self.payload(action="draft"))
        # Submission remains an applicant action; the summary is a corporate read.
        self.assertEqual(self.client.get("/workspace/").status_code, 403)
        director = AppUser.objects.create_user(
            username="summary-director", department=self.author.department,
            display_name="ИТ-директор",
        )
        role, _ = Role.objects.get_or_create(
            code="it_director", defaults={"name": "ИТ-директор"}
        )
        director.roles.add(role)
        self.client.force_login(director)
        response = self.client.get("/workspace/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["requests_block"].count, 2)
        self.assertEqual(response.context["budget"].fact.totals[0].amount, 10000)
        snapshot = entry.events.get(action="submitted").after_data
        snapshot["components"][0]["provided_cost"] = "15000"
        RequestEvent.objects.create(
            request=entry,
            actor=self.author,
            action="submitted",
            after_data=snapshot,
        )
        response = self.client.get("/workspace/")
        self.assertEqual(response.context["requests_block"].count, 2)
        self.assertEqual(response.context["budget"].fact.totals[0].amount, 15000)

    def test_returned_request_can_be_resubmitted_without_overwriting_old_components(
        self,
    ):
        self.client.force_login(self.author)
        first = self.client.post("/workspace/requests/new/", self.payload())
        entry = Request.objects.get()
        original_component = entry.items.get().components.get()
        entry.status = "rework"
        entry.save(update_fields=["status"])
        returned = RequestEvent.objects.create(
            request=entry,
            actor=self.author,
            action="returned",
            comment="Уточнить объём",
        )
        edit_url = f"{first.url}edit/"
        self.assertContains(self.client.get(edit_url), "Уточнить объём")
        payload = self.payload(
            revision=returned.pk,
            **{
                "rows-INITIAL_FORMS": 1,
                "rows-0-quantity": 3,
            },
        )
        self.assertRedirects(self.client.post(edit_url, payload), first.url)
        original_component.refresh_from_db()
        self.assertEqual(original_component.requested_qty, 2)
        entry.refresh_from_db()
        self.assertEqual(entry.version, 2)
        current = entry.events.filter(action="submitted").latest("pk").after_data
        self.assertEqual(Decimal(current["components"][0]["quantity"]), 3)
        self.assertEqual(Request.objects.count(), 1)

    def test_hidden_resource_cannot_be_submitted_but_history_is_visible(self):
        self.client.force_login(self.author)
        sent = self.client.post("/workspace/requests/new/", self.payload())
        self.resource.is_active = False
        self.resource.save()
        self.assertContains(self.client.get(sent.url), "Тестовый ресурс")
        self.assertNotContains(
            self.client.get("/workspace/requests/new/"),
            "Тестовый ресурс",
        )
        response = self.client.post("/workspace/requests/new/", self.payload())
        self.assertIn("resource", response.context["rows"].forms[0].errors)
        self.assertEqual(Request.objects.count(), 1)

    def test_submitted_request_cannot_be_marked_approved_by_admin_form(self):
        self.client.force_login(self.author)
        self.client.post("/workspace/requests/new/", self.payload())
        entry = Request.objects.get()
        self.author.is_staff = True
        self.author.is_superuser = True
        self.author.save(update_fields=["is_staff", "is_superuser"])
        change = self.client.get(f"/admin/core/request/{entry.pk}/change/")
        self.assertNotContains(change, 'name="status" id="id_status"')
        self.assertNotContains(change, 'id="id_status"')
        event = entry.events.get(action="submitted")
        event_url = f"/admin/core/requestevent/{event.pk}/change/"
        self.assertEqual(self.client.get(event_url).status_code, 200)
        self.assertEqual(
            self.client.post(event_url, {"after_data": "{}", "_save": "1"}).status_code,
            403,
        )

    def test_synthetic_catalog_seed_is_idempotent(self):
        for _ in range(2):
            call_command("seed_workspace_demo", stdout=StringIO())
        resource = Resource.objects.get(name="Демо: лицензия Нейрошлюза")
        self.assertEqual(resource.tariffs.get().rate, 1500)
        self.assertEqual(resource.balance.quantity, 10)
        self.assertFalse(Request.objects.exists())
