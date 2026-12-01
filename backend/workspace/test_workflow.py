from datetime import date

from django.test import TestCase
from django.utils import timezone

from core.models import (
    Allocation,
    AnnualLimit,
    AppUser,
    Category,
    Department,
    Request,
    Resource,
    ResourceBalance,
    ResourceOperation,
    Role,
    Tariff,
)


class ProvisionWorkflowTests(TestCase):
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

    def submit(self):
        self.client.force_login(self.author)
        response = self.client.post("/workspace/requests/new/", self.payload())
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

    def test_return_resubmit_approval_execution_and_author_closure(self):
        entry = self.submit()
        url = f"/workspace/requests/{entry.pk}/"
        self.client.force_login(self.reviewer)
        self.assertContains(self.client.get(url), "Вернуть на доработку")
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
        self.action(entry, self.peer, "close", expected=403)
        self.action(entry, self.author, "close")
        self.assertEqual(entry.status, "closed")
        self.assertEqual(entry.events.filter(action="submitted").count(), 2)

    def test_unassigned_staff_cannot_read_or_act(self):
        entry = self.submit()
        self.client.force_login(self.unassigned)
        self.assertEqual(
            self.client.get(f"/workspace/requests/{entry.pk}/").status_code, 404
        )
        self.action(entry, self.unassigned, "review", expected=404)
        self.action(entry, self.executor, "review", expected=403)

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
        self.client.force_login(self.author)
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
