from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from core.models import (
    Allocation,
    AnnualLimit,
    AppUser,
    Category,
    Department,
    Employee,
    Request,
    Resource,
    ResourceBalance,
    ResourceFormRole,
    ResourceOperation,
    Role,
    Tariff,
    VirtualMachine,
)


class ProvisionWorkflowTests(TestCase):
    def test_missing_allocation_does_not_block_estimating_or_sending_for_approval(self):
        Allocation.objects.filter(resource=self.resource).delete()
        entry = self.submit()
        item = entry.items.get()
        component = item.components.get()
        self.action(
            entry,
            self.reviewer,
            "estimate",
            component=component.pk,
            rate="4000",
            period="once",
            source="Демо-данные",
            comment="Уточнение цены",
        )
        component.refresh_from_db()
        self.assertEqual(component.provided_estimate_amount, 8000)
        self.assertIsNone(component.base_allocated_qty)
        self.assertFalse(Allocation.objects.exists())
        card = self.client.get(f"/workspace/requests/{entry.pk}/")
        self.assertIn(("На согласовании", "review", ""), card.context["status_choices"])
        self.assertNotContains(card, 'value="approve_item"')
        self.action(entry, self.reviewer, "review")
        self.assertEqual(entry.status, "on_approval")
        self.action(entry, self.director, "approve_item", item=item.pk)
        self.action(entry, self.director, "approve", expected=409)

    def test_estimate_form_is_prefilled_from_current_component(self):
        entry = self.submit()
        component = entry.items.get().components.get()
        self.client.force_login(self.reviewer)
        url = f"/workspace/requests/{entry.pk}/"
        card = self.client.get(url)
        self.assertContains(card, 'value="1500"')
        self.assertContains(card, 'value="year" selected')
        self.assertContains(card, 'value="Синтетика"')
        self.action(
            entry,
            self.reviewer,
            "estimate",
            component=component.pk,
            rate="125",
            period="once",
            source="Контрольный тариф",
            comment="Контрольное основание",
        )
        card = self.client.get(url)
        self.assertContains(card, 'value="125"')
        self.assertContains(card, 'value="once" selected')
        self.assertContains(card, 'value="Контрольный тариф"')

    def test_author_requests_cancellation_and_assigned_dit_finalizes_it(self):
        entry = self.submit()
        self.assertEqual(len(entry._meta.get_field("status").choices), 11)
        self.action(
            entry, self.peer, "request_cancel", expected=404, comment="Не нужно"
        )
        self.action(entry, self.author, "request_cancel", comment="Не нужно")
        self.assertEqual(entry.status, "obsolete")
        self.action(entry, self.author, "cancel", expected=403, comment="Не нужно")
        self.action(entry, self.reviewer, "cancel", comment="Проверено")
        self.assertEqual(entry.status, "cancelled")
        self.assertFalse(ResourceOperation.objects.exists())

    @classmethod
    def setUpTestData(cls):
        department = Department.objects.create(name="Заявители")
        it = Department.objects.create(name="ДИТ")
        for username, code, scope in (
            ("author", "applicant", department),
            ("peer", "applicant", department),
            ("reviewer", "dit", it),
            ("executor", "dit", it),
            ("unassigned", "dit", it),
            ("director", "it_director", it),
        ):
            role, _ = Role.objects.get_or_create(code=code, defaults={"name": code})
            actor = AppUser.objects.create_user(
                username=username,
                display_name=username,
                department=scope,
            )
            actor.roles.add(role)
            setattr(cls, username, actor)
        category = Category.objects.create(code="G", name="Нейрошлюз")
        cls.resource = Resource.objects.create(
            name="Синтетическая лицензия",
            category=category,
            unit="лицензия",
        )
        Allocation.objects.create(
            department=department, resource=cls.resource, quantity=0
        )
        ResourceBalance.objects.create(resource=cls.resource, quantity=10)
        Tariff.objects.create(
            resource=cls.resource,
            rate=1500,
            billing_period="year",
            valid_from=date(timezone.localdate().year, 1, 1),
            source_ref="Синтетика",
        )

    def submit(self, **overrides):
        self.client.force_login(self.author)
        response = self.client.post(
            "/workspace/requests/new/", self.payload(**overrides)
        )
        self.assertEqual(response.status_code, 302)
        entry = Request.objects.latest("pk")
        entry.reviewer = self.reviewer
        entry.executor = self.executor
        entry.approver = self.director
        entry.save()
        return entry

    def payload(self, **overrides):
        return {
            "kind": "provide",
            "title": "Рабочий маршрут",
            "reason": "Проверка рабочего маршрута",
            "action": "submit",
            "rows-TOTAL_FORMS": 1,
            "rows-INITIAL_FORMS": 0,
            "rows-0-resource": self.resource.pk,
            "rows-0-quantity": 2,
            "rows-0-basis": "additional",
            **overrides,
        }

    def action(self, entry, actor, action, expected=302, **extra):
        self.client.force_login(actor)
        entry.refresh_from_db()
        response = self.client.post(
            f"/workspace/requests/{entry.pk}/workflow/",
            {
                "action": action,
                "version": entry.version,
                "revision": entry.events.latest("pk").pk,
                **extra,
            },
        )
        self.assertEqual(response.status_code, expected, response.content[:200])
        entry.refresh_from_db()

    def test_budget_requires_director_and_author_closes_after_issue(self):
        entry = self.submit(kind="annual", **{"rows-0-basis": "total"})
        self.action(entry, self.reviewer, "review")
        self.assertEqual(entry.status, "on_approval")
        self.action(entry, self.director, "approve_item", item=entry.items.get().pk)
        self.action(entry, self.director, "approve")
        self.assertEqual(AnnualLimit.objects.get().approved_qty, 2)
        self.assertEqual(ResourceBalance.objects.get().quantity, 10)
        self.action(entry, self.executor, "start")
        self.action(entry, self.executor, "fulfill", comment="Выдано")
        self.action(entry, self.peer, "close", expected=404)
        self.action(entry, self.author, "close")
        self.assertEqual(entry.status, "closed")

    def test_card_reports_actors_who_left_each_stage_and_shows_general_return(self):
        entry = self.submit(kind="annual", **{"rows-0-basis": "total"})
        admin = AppUser.objects.create_superuser(
            username="acting-admin",
            display_name="Исполнитель перехода",
            department=entry.department,
        )
        self.action(entry, admin, "review")
        self.action(entry, self.director, "return", comment="Общее замечание директора")
        response = self.client.get(f"/workspace/requests/{entry.pk}/")
        self.assertEqual(response.context["stage_actors"]["reviewer"], admin)
        self.assertEqual(response.context["stage_actors"]["approver"], self.director)
        self.assertNotIn("executor", response.context["stage_actors"])
        self.assertContains(response, "Причина возврата")
        self.assertContains(response, "Общее замечание директора")

    def test_resubmission_keeps_approved_rows_and_original_feedback(self):
        extra = {
            "rows-TOTAL_FORMS": 2,
            "rows-0-basis": "total",
            "rows-1-resource": self.resource.pk,
            "rows-1-quantity": 3,
            "rows-1-basis": "total",
        }
        entry = self.submit(kind="annual", **extra)
        first, second = entry.items.order_by("pk")
        self.action(entry, self.reviewer, "review")
        self.action(entry, self.director, "approve_item", item=first.pk)
        card = self.client.get(f"/workspace/requests/{entry.pk}/")
        self.assertNotContains(card, 'aria-label="Решение по позиции 1"')
        self.assertContains(card, 'aria-label="Решение по позиции 2"')
        self.action(
            entry,
            self.director,
            "reject_item",
            item=second.pk,
            comment="Уточните объём",
        )
        self.action(entry, self.director, "return")
        self.client.force_login(self.author)
        url = f"/workspace/requests/{entry.pk}/edit/"
        self.assertContains(self.client.get(url), "data-position-locked")
        data = self.payload(
            kind="annual", revision=entry.events.latest("pk").pk, **extra
        )
        data["rows-INITIAL_FORMS"] = 2
        data["rows-1-quantity"] = 4
        for key in ("rows-0-resource", "rows-0-quantity", "rows-0-basis"):
            del data[key]
        self.assertEqual(
            self.client.post(url, {**data, "rows-0-DELETE": "on"}).status_code, 200
        )
        self.assertEqual(self.client.post(url, data).status_code, 302)
        current = list(entry.items.filter(submission_version=2).order_by("pk"))
        self.assertEqual(
            [item.components.get().requested_qty for item in current], [2, 4]
        )
        response = self.client.get(f"/workspace/requests/{entry.pk}/")
        self.assertEqual(response.context["approved_items"], {current[0].pk})
        self.assertContains(response, "Уточните объём")
        self.assertContains(response, "ws-feedback-history")
        self.action(
            entry,
            self.reviewer,
            "estimate",
            expected=409,
            component=current[0].components.get().pk,
            rate="10",
            period="once",
            source="Попытка правки",
            comment="Попытка правки",
        )
        self.action(entry, self.reviewer, "review")
        self.action(
            entry,
            self.director,
            "reject_item",
            item=current[0].pk,
            comment="Попытка отклонения",
            expected=409,
        )
        self.action(entry, self.director, "approve_item", item=current[1].pk)
        self.action(entry, self.director, "approve")
        self.assertEqual(entry.status, "approved")

    def test_existing_resubmission_recovers_an_unambiguous_position_note(self):
        entry = self.submit()
        item = entry.items.get()
        self.action(
            entry, self.reviewer, "note", item=item.pk, comment="Старое замечание"
        )
        self.action(entry, self.reviewer, "return", comment="Уточните позицию")
        self.client.force_login(self.author)
        path = f"/workspace/requests/{entry.pk}/"
        data = self.payload(revision=entry.events.latest("pk").pk)
        data["rows-INITIAL_FORMS"] = 1
        self.assertRedirects(self.client.post(path + "edit/", data), path)
        submission = entry.events.latest("pk")
        submission.after_data.pop("prior_items")
        submission.save(update_fields=["after_data"])
        self.assertContains(
            self.client.get(path),
            '<li class="ws-feedback-history">',
        )
        self.assertContains(self.client.get(path), "Старое замечание")

    def test_director_plan_is_corporate_but_does_not_expose_drafts_or_actions(self):
        entry = self.submit(kind="annual", **{"rows-0-basis": "total"})
        self.action(entry, self.reviewer, "review")
        another_director = AppUser.objects.create_user(
            username="observer", department=self.director.department
        )
        another_director.roles.add(*self.director.roles.all())
        draft = Request.objects.create(
            department=entry.department,
            author=self.author,
            kind="annual",
            year=entry.year,
            title="Чужой черновик",
        )
        url = f"/workspace/annual-plan/?year={entry.year}"
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(another_director)
        response = self.client.get(url)
        self.assertContains(response, "Общий годовой план")
        self.assertContains(response, "3\u00a0000")
        self.assertNotContains(response, draft.title)
        self.assertContains(response, f"/workspace/requests/{entry.pk}/")
        self.assertEqual(
            self.client.get(f"/workspace/requests/{draft.pk}/").status_code, 200
        )
        self.assertEqual(
            self.client.get(f"/workspace/requests/{entry.pk}/").context["actions"],
            {"return", "approve", "note", "approve_item", "reject_item"},
        )
        self.action(entry, another_director, "approve", expected=409)

    def test_director_plan_counts_each_valuation_once_and_keeps_unknown_and_free_rows(
        self,
    ):
        unknown = Resource.objects.create(
            category=self.resource.category,
            name="Без ставки",
            unit="лицензия",
        )
        free = Resource.objects.create(
            category=self.resource.category,
            name="Бесплатная",
            unit="лицензия",
        )
        Tariff.objects.create(
            resource=free,
            rate=0,
            billing_period="once",
            valid_from=date(timezone.localdate().year, 1, 1),
            source_ref="Синтетика",
        )
        entry = self.submit(
            kind="annual",
            **{
                "rows-TOTAL_FORMS": 3,
                "rows-0-basis": "total",
                "rows-1-resource": unknown.pk,
                "rows-1-quantity": 1,
                "rows-1-basis": "total",
                "rows-2-resource": free.pk,
                "rows-2-quantity": 9,
                "rows-2-basis": "total",
            },
        )
        self.action(
            entry,
            self.reviewer,
            "estimate",
            component=entry.items.first().components.get().pk,
            rate="125",
            period="once",
            source="Уточнение",
            comment="Проверено",
        )
        entry.items.filter(components__resource=self.resource).update(
            estimate_amount=3000,
            estimate_period="year",
            estimate_currency="RUB",
        )
        entry.status = "on_approval"
        entry.save(update_fields=["status"])
        self.client.force_login(self.director)
        path = f"/workspace/annual-plan/?year={entry.year}"
        response = self.client.get(path)
        self.assertEqual(response.context["amount"].unknown_count, 1)
        self.assertEqual(response.context["amount"].totals[0].amount, Decimal("250"))
        self.assertEqual(
            response.context["categories"][0]["amount"], response.context["amount"]
        )
        department = next(
            group for group in response.context["departments"] if group["rows"]
        )
        self.assertEqual(department["amount"], response.context["amount"])
        self.assertIn(Decimal("0"), [row.amount for row in department["rows"]])
        filtered = self.client.get(f"{path}&bucket=approved")
        self.assertTrue(filtered.context["amount"].empty)
        self.assertContains(filtered, f"/workspace/requests/{entry.pk}/")

    def test_latest_item_decision_controls_approval_and_return_feedback(self):
        entry = self.submit(kind="annual", **{"rows-0-basis": "total"})
        item = entry.items.get()
        self.action(entry, self.reviewer, "review")
        url = f"/workspace/requests/{entry.pk}/"
        self.client.force_login(self.director)
        defaults = self.client.get(url).context["workflow_comment_labels"]
        self.assertEqual(defaults, {"return": "Причина возврата"})
        self.action(entry, self.director, "approve_item", item=item.pk)
        self.action(
            entry,
            self.director,
            "reject_item",
            item=item.pk,
            comment="  ",
            expected=400,
        )
        self.action(
            entry,
            self.director,
            "reject_item",
            item=item.pk,
            comment="Уточните вариант",
        )
        self.assertEqual(self.client.get(url).context["workflow_comment_labels"], {})
        self.action(entry, self.director, "approve", expected=409)
        self.action(entry, self.director, "return")
        self.client.force_login(self.author)
        self.assertContains(
            self.client.get(f"/workspace/requests/{entry.pk}/edit/"), "Уточните вариант"
        )

    def test_manual_rate_survives_resubmission_and_uses_the_new_quantity(self):
        entry = self.submit()
        old = entry.items.get().components.get()
        self.action(
            entry,
            self.reviewer,
            "estimate",
            component=old.pk,
            rate="125",
            period="once",
            source="Коммерческое предложение",
            comment="Уточнена ставка",
        )
        self.action(entry, self.reviewer, "return", comment="Уточните количество")
        self.client.force_login(self.author)
        self.assertRedirects(
            self.client.post(
                f"/workspace/requests/{entry.pk}/edit/",
                self.payload(
                    revision=entry.events.latest("pk").pk,
                    **{"rows-0-quantity": 3, "rows-INITIAL_FORMS": 1},
                ),
            ),
            f"/workspace/requests/{entry.pk}/",
        )
        current = entry.items.get(submission_version=2).components.get()
        self.assertEqual(current.provided_estimate_amount, 375)
        self.assertEqual(current.provided_estimate_source, "Коммерческое предложение")
        self.assertEqual(current.provided_estimate_stage, "dit_estimated")
        old.refresh_from_db()
        self.assertEqual(old.provided_estimate_amount, 250)
        self.action(entry, self.reviewer, "review")
        self.action(
            entry, self.director, "return", comment="Уточните количество ещё раз"
        )
        self.client.force_login(self.author)
        self.assertRedirects(
            self.client.post(
                f"/workspace/requests/{entry.pk}/edit/",
                self.payload(
                    revision=entry.events.latest("pk").pk,
                    **{"rows-0-quantity": 4, "rows-INITIAL_FORMS": 1},
                ),
            ),
            f"/workspace/requests/{entry.pk}/",
        )
        self.assertEqual(
            entry.items.get(submission_version=3)
            .components.get()
            .provided_estimate_amount,
            500,
        )

    def test_repeated_total_resources_use_current_allocation_once(self):
        Allocation.objects.filter(resource=self.resource).update(quantity=3)
        entry = self.submit(
            **{
                "rows-TOTAL_FORMS": 2,
                "rows-0-basis": "total",
                "rows-1-resource": self.resource.pk,
                "rows-1-basis": "total",
                "rows-1-quantity": 4,
            },
        )
        self.assertEqual(
            sum(
                item.components.get().provided_estimate_amount
                for item in entry.items.all()
            ),
            4500,
        )
        self.action(entry, self.reviewer, "review")
        for item in entry.items.all():
            self.action(entry, self.director, "approve_item", item=item.pk)
        self.action(entry, self.director, "approve")
        self.action(entry, self.executor, "start")
        self.action(entry, self.executor, "fulfill", comment="Выдано")
        self.assertEqual(Allocation.objects.get(resource=self.resource).quantity, 6)
        self.assertEqual(
            ResourceBalance.objects.get(resource=self.resource).quantity, 7
        )

    def test_removing_first_of_two_identical_positions_records_the_exact_item(self):
        entry = self.submit(
            **{
                "rows-TOTAL_FORMS": 2,
                "rows-1-resource": self.resource.pk,
                "rows-1-quantity": 2,
            },
        )
        first, second = entry.items.order_by("pk")
        self.action(entry, self.reviewer, "return", comment="Уберите первую позицию")
        self.client.force_login(self.author)
        url = f"/workspace/requests/{entry.pk}/edit/"
        response = self.client.post(
            url,
            self.payload(
                revision=entry.events.latest("pk").pk,
                exclusion_reason="Первая позиция не нужна",
                **{
                    "rows-TOTAL_FORMS": 2,
                    "rows-INITIAL_FORMS": 2,
                    "rows-0-DELETE": "on",
                    "rows-1-resource": self.resource.pk,
                    "rows-1-quantity": 2,
                },
            ),
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(entry.events.get(action="item_excluded").item, first)
        self.assertTrue(entry.items.filter(pk=second.pk, submission_version=1).exists())
        self.assertEqual(entry.items.filter(submission_version=2).count(), 1)

    def test_administrator_processes_an_unassigned_request_without_changing_author(
        self,
    ):
        entry = self.submit(kind="annual", **{"rows-0-basis": "total"})
        entry.reviewer = entry.approver = entry.executor = None
        entry.save(update_fields=["reviewer", "approver", "executor"])
        self.unassigned.is_staff = True
        self.unassigned.save(update_fields=["is_staff"])
        self.client.force_login(self.unassigned)
        url = f"/workspace/requests/{entry.pk}/"
        self.assertEqual(self.client.get(url).status_code, 200)
        administrator = AppUser.objects.create_superuser(
            username="administrator",
            display_name="Администратор",
            department=Department.objects.create(name="Администрация"),
        )
        self.client.force_login(administrator)
        self.assertContains(self.client.get("/workspace/requests/"), url)
        self.action(entry, administrator, "return", comment="Уточнение")
        form_url = f"{url}edit/"
        self.assertEqual(self.client.get(form_url).status_code, 200)
        response = self.client.post(
            form_url,
            self.payload(
                kind="annual",
                revision=entry.events.latest("pk").pk,
                **{"rows-0-basis": "total", "rows-INITIAL_FORMS": 1},
            ),
        )
        self.assertRedirects(response, url)
        self.assertIn(
            ("На согласовании", "review", ""),
            self.client.get(url).context["status_choices"],
        )
        self.action(entry, administrator, "review", expected=409, revision=1)
        self.action(entry, administrator, "review")
        current_item = entry.items.get(submission_version=entry.version)
        self.action(entry, administrator, "approve_item", item=current_item.pk)
        self.action(entry, administrator, "approve")
        self.action(entry, administrator, "start")
        self.action(entry, administrator, "fulfill", comment="Выдано")
        self.action(entry, administrator, "close")
        self.assertEqual(entry.status, "closed")
        self.assertEqual(entry.author, self.author)
        self.assertEqual(entry.department, self.author.department)
        self.assertEqual(entry.events.latest("pk").actor, administrator)

    def test_annual_vm_approval_options_use_the_new_department_total(self):
        department = self.author.department
        category = Category.objects.create(code="vm", name="Виртуализация")
        for role in (
            ResourceFormRole.VM_CPU,
            ResourceFormRole.VM_RAM,
            ResourceFormRole.VM_HDD,
        ):
            Resource.objects.create(
                category=category, name=role.label, unit=role.label, form_role=role
            )
        cpu = Resource.objects.get(form_role=ResourceFormRole.VM_CPU)
        machine = VirtualMachine.objects.create(
            department=department, name="vm", vcpu=2, ram=4, hdd=40
        )
        allocation = Allocation.objects.create(
            department=department, resource=cpu, quantity=6
        )
        limit = AnnualLimit.objects.create(
            department=department,
            resource=cpu,
            year=timezone.localdate().year + 1,
            approved_qty=8,
        )
        Tariff.objects.create(
            resource=cpu,
            rate=1,
            billing_period="year",
            valid_from=date(timezone.localdate().year, 1, 1),
            source_ref="Синтетика",
        )
        entry = self.submit(
            kind="annual",
            **{
                "rows-0-resource": cpu.pk,
                "rows-0-virtual_machine": machine.pk,
                "rows-0-vcpu": 4,
            },
        )
        self.action(entry, self.reviewer, "review")
        self.action(entry, self.director, "approve_item", item=entry.items.get().pk)
        url = f"/workspace/requests/{entry.pk}/"
        card = self.client.get(url)
        self.assertIn(("Утверждена", "approve", ""), card.context["status_choices"])

        limit.approved_qty = 11
        limit.save(update_fields=["approved_qty"])
        self.assertIn("approve", self.client.get(url).context["action_blockers"])
        self.action(entry, self.director, "approve", expected=409)
        allocation.refresh_from_db()
        self.assertEqual(allocation.quantity, 6)
        limit.approved_qty = 8
        limit.save(update_fields=["approved_qty"])
        self.action(entry, self.director, "approve")
        limit.refresh_from_db()
        self.assertEqual(limit.approved_qty, 10)

    def test_invalid_component_estimate_reopens_only_its_form(self):
        other = Resource.objects.create(
            category=self.resource.category, name="Вторая лицензия", unit="лицензия"
        )
        entry = self.submit(
            **{
                "rows-TOTAL_FORMS": 2,
                "rows-1-resource": other.pk,
                "rows-1-quantity": 2,
                "rows-1-basis": "additional",
            }
        )
        component = entry.items.get(components__resource=other).components.get()
        self.client.force_login(self.reviewer)
        response = self.client.post(
            f"/workspace/requests/{entry.pk}/workflow/",
            {
                "version": entry.version,
                "revision": entry.events.latest("pk").pk,
                "action": "estimate",
                "component": component.pk,
                "rate": "43.125",
            },
        )
        self.assertContains(response, "<details", status_code=400)
        self.assertContains(
            response,
            f'data-estimate-component="{component.pk}" open',
            status_code=400,
        )
        self.assertContains(response, 'value="43.125"', count=1, status_code=400)

    def test_release_updates_fact_once_and_dit_closes(self):
        Allocation.objects.update(quantity=4)
        entry = self.submit(kind="release")
        self.action(entry, self.reviewer, "review")
        self.assertEqual(entry.status, "approved")
        self.action(entry, self.executor, "start")
        self.action(entry, self.author, "fulfill", expected=403, comment="Освобождено")
        self.action(entry, self.executor, "fulfill", comment="Освобождено")
        self.action(entry, self.executor, "fulfill", comment="Освобождено")
        self.assertEqual(ResourceOperation.objects.get().kind, "release")
        self.assertEqual(ResourceBalance.objects.get().quantity, 12)
        self.assertEqual(Allocation.objects.get().quantity, 2)
        self.assertEqual(entry.status, "closed")

    def test_multiple_vm_releases_update_each_machine_and_shared_fact_once(self):
        department = self.author.department
        category = Category.objects.create(code="vm", name="Виртуализация")
        for role, quantity in (
            (ResourceFormRole.VM_CPU, 6),
            (ResourceFormRole.VM_RAM, 12),
            (ResourceFormRole.VM_HDD, 140),
        ):
            resource = Resource.objects.create(
                name=role.label, category=category, unit=role.label, form_role=role
            )
            Allocation.objects.create(
                department=department, resource=resource, quantity=quantity
            )
            ResourceBalance.objects.create(resource=resource, quantity=15)
        first = VirtualMachine.objects.create(
            department=department, name="first", vcpu=2, ram=4, hdd=40
        )
        second = VirtualMachine.objects.create(
            department=department, name="second", vcpu=4, ram=8, hdd=100
        )
        resource_id = Resource.objects.get(form_role=ResourceFormRole.VM_CPU).pk
        entry = self.submit(
            kind="release",
            **{
                "rows-TOTAL_FORMS": 2,
                "rows-0-resource": resource_id,
                "rows-0-virtual_machine": first.pk,
                "rows-0-ram": 2,
                "rows-0-hdd": 10,
                "rows-1-resource": resource_id,
                "rows-1-virtual_machine": second.pk,
                "rows-1-ram": 3,
                "rows-1-hdd": 15,
            },
        )
        self.action(entry, self.reviewer, "review")
        self.action(entry, self.executor, "start")
        for _ in range(2):
            self.action(entry, self.executor, "fulfill", comment="Освобождено")
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.vcpu, first.ram, first.hdd), (2, 2, 30))
        self.assertEqual((second.vcpu, second.ram, second.hdd), (4, 5, 85))
        ram = Resource.objects.get(form_role=ResourceFormRole.VM_RAM)
        self.assertEqual(Allocation.objects.get(resource=ram).quantity, 7)
        self.assertEqual(ResourceBalance.objects.get(resource=ram).quantity, 20)
        self.assertEqual(
            ResourceOperation.objects.filter(component__resource=ram).count(), 2
        )

    def test_new_vm_is_created_only_after_successful_execution(self):
        department = self.author.department
        category = Category.objects.create(code="vm", name="Виртуализация")
        for role in (
            ResourceFormRole.VM_CPU,
            ResourceFormRole.VM_RAM,
            ResourceFormRole.VM_HDD,
        ):
            resource = Resource.objects.create(
                name=role.label, category=category, unit=role.label, form_role=role
            )
            Allocation.objects.create(
                department=department, resource=resource, quantity=0
            )
            ResourceBalance.objects.create(resource=resource, quantity=10)
            AnnualLimit.objects.create(
                department=department,
                resource=resource,
                year=timezone.localdate().year,
                approved_qty=10,
            )
            Tariff.objects.create(
                resource=resource,
                rate=1,
                billing_period="year",
                valid_from=date(timezone.localdate().year, 1, 1),
                source_ref="Синтетика",
            )
        cpu = Resource.objects.get(form_role=ResourceFormRole.VM_CPU)
        entry = self.submit(
            **{
                "rows-0-resource": cpu.pk,
                "rows-0-virtual_machine": "new",
                "rows-0-vm_name": "new",
                "rows-0-vcpu": 2,
                "rows-0-ram": 4,
                "rows-0-hdd": 8,
            }
        )
        self.assertFalse(VirtualMachine.objects.exists())
        self.action(entry, self.reviewer, "review")
        self.action(entry, self.executor, "start")
        ResourceBalance.objects.filter(resource=cpu).update(quantity=1)
        self.action(entry, self.executor, "fulfill", expected=409, comment="Выдано")
        self.assertFalse(VirtualMachine.objects.exists())
        self.assertFalse(ResourceOperation.objects.exists())
        ResourceBalance.objects.filter(resource=cpu).update(quantity=10)
        self.action(entry, self.executor, "fulfill", comment="Выдано")
        self.action(entry, self.executor, "fulfill", comment="Выдано")
        machine = VirtualMachine.objects.get(department=department, name="new")
        self.assertEqual((machine.vcpu, machine.ram, machine.hdd), (2, 4, 8))
        self.assertEqual(Allocation.objects.get(resource=cpu).quantity, 2)
        self.assertEqual(ResourceBalance.objects.get(resource=cpu).quantity, 8)

    def test_excluding_all_positions_preserves_history_and_needs_dit(self):
        entry = self.submit()
        item = entry.items.get()
        self.action(
            entry,
            self.reviewer,
            "note",
            item=item.pk,
            comment="Проверьте необходимость",
        )
        self.action(entry, self.reviewer, "return", comment="Уточните состав")
        self.client.force_login(self.author)
        url = f"/workspace/requests/{entry.pk}/"
        data = self.payload(
            **{
                "rows-INITIAL_FORMS": 1,
                "rows-0-DELETE": "on",
                "revision": entry.events.latest("pk").pk,
            }
        )
        self.assertContains(
            self.client.post(f"{url}edit/", data), "Укажите причину исключения"
        )
        self.assertRedirects(
            self.client.post(
                f"{url}edit/", {**data, "exclusion_reason": "Не требуется"}
            ),
            url,
        )
        entry.refresh_from_db()
        self.assertEqual(entry.status, "on_review")
        self.assertEqual(entry.events.get(action="item_excluded").item_id, item.pk)
        self.assertTrue(entry.items.filter(pk=item.pk, submission_version=1).exists())
        self.action(entry, self.reviewer, "review", expected=409)
        self.action(entry, self.reviewer, "cancel", comment="Проверено: нет позиций")
        self.assertEqual(entry.status, "cancelled")

    def test_employee_link_is_scoped_unique_and_does_not_grant_roles(self):
        self.author.roles.add(
            Role.objects.create(code="department_manager", name="Ответственный")
        )
        self.client.force_login(self.author)
        url = "/workspace/users/"
        self.assertEqual(
            self.client.post(
                url,
                {
                    "full_name": "Чужой сотрудник",
                    "account": self.executor.pk,
                },
            ).status_code,
            400,
        )
        self.assertRedirects(
            self.client.post(
                url,
                {
                    "full_name": "Свой сотрудник",
                    "account": self.peer.pk,
                    "department": self.executor.department_id,
                    "roles": "dit",
                },
            ),
            url,
        )
        self.assertEqual(
            Employee.objects.get().department_id, self.author.department_id
        )
        self.assertEqual(
            list(self.peer.roles.values_list("code", flat=True)), ["applicant"]
        )
        self.assertEqual(
            self.client.post(
                url,
                {
                    "full_name": "Дубликат",
                    "account": self.peer.pk,
                },
            ).status_code,
            400,
        )
        self.client.force_login(self.peer)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_employee_list_opens_a_separate_create_form_and_retries_safely(self):
        manager = Role.objects.create(code="department_manager", name="Ответственный")
        self.author.roles.add(manager)
        self.client.force_login(self.author)
        listing = self.client.get("/workspace/users/")
        self.assertNotContains(listing, 'name="full_name"')
        url = "/workspace/users/new/"
        form = self.client.get(url).context["form"]
        data = {
            "full_name": "Учебный сотрудник",
            "account": self.peer.pk,
            "creation_token": form.initial["creation_token"],
        }
        for _ in range(2):
            self.assertRedirects(self.client.post(url, data), "/workspace/users/")
        self.assertEqual(
            Employee.objects.filter(full_name=data["full_name"]).count(), 1
        )

    def test_employee_creation_rejects_numeric_names_and_offers_only_free_logins(self):
        self.client.force_login(self.reviewer)
        Employee.objects.create(
            department=self.reviewer.department,
            full_name="Занятый логин",
            account=self.executor,
        )
        self.unassigned.is_active = False
        self.unassigned.save(update_fields=["is_active"])
        url = "/workspace/users/new/"
        page = self.client.get(url)
        form = page.context["form"]
        self.assertCountEqual(
            form.fields["account"].queryset, [self.reviewer, self.director]
        )
        data = {"full_name": "111", "creation_token": form.initial["creation_token"]}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 400)
        self.assertTrue(response.context["form"].has_error("full_name"))
        response = self.client.post(url, data, HTTP_ACCEPT="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("full_name", response.json()["errors"])
        self.assertFalse(Employee.objects.filter(full_name="111").exists())
        self.assertRedirects(
            self.client.post(url, {**data, "full_name": "Анна-Мария О’Коннор"}),
            "/workspace/users/",
        )

    def test_employee_edit_preserves_link_and_rejects_stale_form(self):
        self.client.force_login(self.reviewer)
        employee = Employee.objects.create(
            full_name="Учебный сотрудник",
            department=self.reviewer.department,
            account=self.executor,
        )
        url = f"/workspace/users/{employee.pk}/edit/"
        form = self.client.get(url).context["form"]
        data = {
            "full_name": "Новое имя",
            "revision": form.initial["revision"],
            "account": "",
        }
        self.assertRedirects(self.client.post(url, data), "/workspace/users/")
        self.assertContains(
            self.client.post(url, data), "Запись уже изменена", status_code=409
        )
        employee.refresh_from_db()
        self.assertEqual(employee.account_id, self.executor.pk)
        self.assertEqual(employee.full_name, "Новое имя")

    def test_equipment_recipients_use_department_registry_and_survive_draft(self):
        self.client.force_login(self.author)
        equipment = Resource.objects.create(
            name="Учебный монитор",
            category=Category.objects.create(code="A", name="Оборудование"),
            unit="шт.",
        )
        people = Employee.objects.bulk_create(
            [
                Employee(full_name="Первый", department=self.author.department),
                Employee(full_name="Второй", department=self.author.department),
                Employee(full_name="Чужой", department=self.reviewer.department),
            ]
        )
        url = "/workspace/requests/new/"
        data = self.payload(
            action="draft",
            **{"rows-0-resource": equipment.pk, "rows-0-recipients": [people[2].pk]},
        )
        self.assertContains(
            self.client.post(url, data), "Выберите сотрудника своего подразделения."
        )
        self.assertFalse(Request.objects.exists())
        data["rows-0-recipients"] = [person.pk for person in people[:2]]
        self.assertEqual(self.client.post(url, data).status_code, 302)
        entry = Request.objects.get()
        self.assertCountEqual(entry.items.get().recipients.all(), people[:2])
        edit = self.client.get(f"/workspace/requests/{entry.pk}/edit/")
        self.assertCountEqual(
            edit.context["rows"].initial[0]["recipients"], data["rows-0-recipients"]
        )

    def test_staff_login_uses_database_role_and_aggregate_scope(self):
        entry = self.submit()
        Request.objects.create(
            department=entry.department,
            author=self.author,
            kind=entry.kind,
            year=entry.year,
            status=entry.status,
        )
        self.client.logout()
        self.reviewer.set_password("synthetic-login")
        self.reviewer.save(update_fields=["password"])
        self.assertRedirects(
            self.client.post(
                "/workspace/login/",
                {
                    "username": self.reviewer.username,
                    "password": "synthetic-login",
                },
            ),
            "/workspace/",
        )
        self.assertContains(self.client.get("/workspace/requests/"), "Найдено: 2")
        self.assertNotContains(
            self.client.get("/workspace/resources/"), self.resource.name
        )
        dashboard = self.client.get(f"/workspace/?year={entry.year}")
        self.assertEqual(dashboard.context["requests_block"].count, 2)
        self.assertNotContains(dashboard, "Не удалось загрузить ресурсы.")

    def test_return_resubmit_approval_execution_and_author_closure(self):
        entry = self.submit()
        url = f"/workspace/requests/{entry.pk}/"
        self.client.force_login(self.reviewer)
        self.assertContains(
            self.client.get(url), '<option value="return">На доработке</option>'
        )
        self.action(entry, self.reviewer, "return", expected=400)
        self.action(entry, self.reviewer, "return", comment="Уточните количество")
        self.client.force_login(self.author)
        edited = self.client.post(
            f"{url}edit/",
            self.payload(
                **{
                    "rows-INITIAL_FORMS": 1,
                    "rows-0-quantity": 3,
                    "revision": entry.events.latest("pk").pk,
                }
            ),
        )
        self.assertRedirects(edited, url)
        self.action(entry, self.reviewer, "review")
        item = entry.items.get(submission_version=2)
        self.action(entry, self.director, "approve", expected=409)
        self.action(entry, self.director, "approve_item", item=item.pk)
        self.action(entry, self.director, "approve")
        self.assertEqual(entry.status, "approved")
        self.assertEqual(AnnualLimit.objects.get().approved_qty, 3)
        self.assertEqual(ResourceBalance.objects.get().quantity, 10)
        self.action(entry, self.executor, "start")
        old_revision = entry.events.latest("pk").pk
        self.action(entry, self.executor, "fulfill", comment="Фактически выдано")
        self.action(
            entry,
            self.executor,
            "fulfill",
            revision=old_revision,
            comment="Фактически выдано",
        )
        self.assertEqual(ResourceOperation.objects.count(), 1)
        self.assertEqual(ResourceBalance.objects.get().quantity, 7)
        self.assertEqual(Allocation.objects.get().quantity, 3)
        self.action(entry, self.peer, "close", expected=404)
        self.action(entry, self.author, "close")
        self.assertEqual(entry.status, "closed")
        self.assertEqual(entry.events.filter(action="submitted").count(), 2)

    def test_unassigned_dit_can_read_and_review(self):
        entry = self.submit()
        self.client.force_login(self.unassigned)
        self.assertEqual(self.client.get(f"/workspace/requests/{entry.pk}/").status_code, 200)
        self.action(entry, self.unassigned, "review")
        self.assertIn(entry.status, ("approved", "on_approval"))

    def test_unknown_price_blocks_approval_and_updated_pool_blocks_execution(self):
        Tariff.objects.all().delete()
        entry = self.submit()
        self.action(entry, self.reviewer, "review", expected=409)
        item = entry.items.get()
        row = item.components.get()
        self.action(
            entry,
            self.reviewer,
            "estimate",
            component=row.pk,
            rate="6000",
            period="year",
            source="Оценка ДИТ",
            comment="Ставка",
        )
        self.client.force_login(self.reviewer)
        self.assertEqual(
            self.client.get("/workspace/").context["budget"].fact.totals[0].amount,
            12000,
        )
        self.action(entry, self.reviewer, "review")
        self.action(entry, self.director, "approve_item", item=item.pk)
        self.action(entry, self.director, "approve")
        self.action(entry, self.executor, "start")
        ResourceBalance.objects.update(quantity=1)
        self.action(entry, self.executor, "fulfill", expected=409, comment="Выдано")
        self.assertFalse(ResourceOperation.objects.exists())
        self.assertEqual(Allocation.objects.get().quantity, 0)
