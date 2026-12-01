from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core.models import Request as DomainRequest

from workspace import demo


class WorkspaceRouteTests(TestCase):
    def test_workspace_routes_render(self):
        names = [
            "dashboard",
            "request-list",
            "request-create",
            "resources",
            "resources-snapshot",
            "costs",
            "annual-summary",
        ]
        for name in names:
            with self.subTest(name=name):
                response = self.client.get(reverse(f"workspace:{name}"))
                self.assertEqual(response.status_code, 200)

    def test_request_detail_renders_and_unknown_is_404(self):
        response = self.client.get(
            reverse("workspace:request-detail", args=[1042])
        )
        self.assertContains(response, "Мощности для тестового окружения")
        response = self.client.get(
            reverse("workspace:request-detail", args=[9999])
        )
        self.assertEqual(response.status_code, 404)

    def test_home_links_to_workspace(self):
        response = self.client.get("/")
        self.assertContains(response, "/workspace/")


class WorkspaceDemoTests(TestCase):
    def test_state_is_seeded_in_session(self):
        self.client.get(reverse("workspace:dashboard"))
        state = self.client.session[demo.STATE_KEY]
        self.assertEqual(len(state["requests"]), 4)
        self.assertEqual(len(state["alloc"]), 12)
        self.assertEqual(state["free"], [64, 128, 1000])

    def test_corrupt_state_is_reset(self):
        session = self.client.session
        session[demo.STATE_KEY] = {"broken": True}
        session.save()
        self.client.get(reverse("workspace:dashboard"))
        state = self.client.session[demo.STATE_KEY]
        self.assertEqual(len(state["requests"]), 4)

    def test_coverage_counts_only_extra_volume(self):
        state = demo.seed_state()
        item = demo.find_request(state, 1042)
        result = demo.coverage(state, item)
        self.assertEqual(result["available"], 10)
        self.assertEqual(result["covered"], 10)
        self.assertEqual(result["extra"], 10)

    def test_role_matrix(self):
        state = demo.seed_state()
        item = demo.find_request(state, 1042)
        self.assertEqual(
            [action["status"] for action in demo.allowed_actions("Заявитель", item)],
            [],
        )
        self.assertEqual(
            [action["status"] for action in demo.allowed_actions("ИТ-директор", item)],
            ["Утверждена", "На доработке", "Отклонена"],
        )
        annual = demo.find_request(state, 1040)
        self.assertEqual(
            [
                action["status"]
                for action in demo.allowed_actions("Специалист ДИТ", annual)
            ],
            ["На согласовании", "На доработке"],
        )


class DashboardTests(TestCase):
    def test_dashboard_shows_selected_year(self):
        response = self.client.get(
            reverse("workspace:dashboard"), {"year": "2026"}
        )
        self.assertContains(response, "Сводка")
        self.assertContains(response, "2026")

    def test_dashboard_empty_mode(self):
        response = self.client.get(
            reverse("workspace:dashboard"), {"mode": "empty"}
        )
        self.assertContains(response, "За год заявок нет")

    def test_dashboard_unknown_mode_does_not_show_zero(self):
        response = self.client.get(
            reverse("workspace:dashboard"), {"mode": "unknown"}
        )
        self.assertContains(response, "—")


class RequestListTests(TestCase):
    def test_list_shows_seed_requests(self):
        response = self.client.get(reverse("workspace:request-list"))
        self.assertContains(response, "БФТ-1042")
        self.assertContains(response, "Мощности для тестового окружения")

    def test_status_filter(self):
        response = self.client.get(
            reverse("workspace:request-list"), {"status": "На доработке"}
        )
        self.assertContains(response, "БФТ-1039")
        self.assertNotContains(response, "БФТ-1042")

    def test_empty_filter_state(self):
        response = self.client.get(
            reverse("workspace:request-list"), {"status": "Закрыта"}
        )
        self.assertContains(response, "Нет заявок с таким статусом")


class RequestDetailTests(TestCase):
    def test_comment_is_added_to_session(self):
        response = self.client.post(
            reverse("workspace:request-comment", args=[1042]),
            {"comment": "Проверка комментария"},
            follow=True,
        )
        self.assertContains(response, "Проверка комментария")
        state = self.client.session[demo.STATE_KEY]
        item = demo.find_request(state, 1042)
        self.assertEqual(item["comments"][-1]["text"], "Проверка комментария")

    def test_it_director_can_approve(self):
        self.client.post(
            reverse("workspace:set-role"),
            {"role": "ИТ-директор", "next": "/workspace/"},
            follow=True,
        )
        response = self.client.post(
            reverse("workspace:request-action", args=[1042]),
            {"status": "Утверждена"},
            follow=True,
        )
        self.assertContains(response, "Утверждена")
        state = self.client.session[demo.STATE_KEY]
        self.assertEqual(demo.find_request(state, 1042)["status"], "Утверждена")

    def test_applicant_cannot_approve(self):
        response = self.client.post(
            reverse("workspace:request-action", args=[1042]),
            {"status": "Утверждена"},
            follow=True,
        )
        self.assertContains(response, "действие недоступно")
        state = self.client.session[demo.STATE_KEY]
        self.assertEqual(
            demo.find_request(state, 1042)["status"], "На согласовании"
        )

    def test_return_requires_reason(self):
        self.client.post(
            reverse("workspace:set-role"),
            {"role": "ИТ-директор", "next": "/workspace/"},
            follow=True,
        )
        response = self.client.post(
            reverse("workspace:request-action", args=[1042]),
            {"status": "На доработке"},
            follow=True,
        )
        self.assertContains(response, "укажите причину")
        state = self.client.session[demo.STATE_KEY]
        self.assertEqual(
            demo.find_request(state, 1042)["status"], "На согласовании"
        )


class CreateRequestTests(TestCase):
    def payload(self, **overrides):
        data = {
            "request_type": "provide",
            "title": "Новая демо-заявка",
            "dept": demo.DEPARTMENTS[0],
            "contact": "Анна Смирнова",
            "year": "2027",
            "why": "Нужно для проверки workspace.",
            "comment": "",
            "object_0": "11",
            "qty_0": "2",
            "price_0": "1000",
            "basis_0": "add",
        }
        data.update(overrides)
        return data

    def test_create_page_lists_objects(self):
        response = self.client.get(reverse("workspace:request-create"))
        self.assertContains(response, "Демонстрационный стенд")
        self.assertContains(response, "O21")

    def test_valid_post_creates_demo_request_without_domain_write(self):
        response = self.client.post(
            reverse("workspace:request-create"), self.payload(), follow=True
        )
        self.assertContains(response, "Новая демо-заявка")
        state = self.client.session[demo.STATE_KEY]
        self.assertEqual(len(state["requests"]), 5)
        created = state["requests"][-1]
        self.assertEqual(created["status"], "Черновик")
        self.assertEqual(created["amount"], 2000)
        self.assertEqual(DomainRequest.objects.count(), 0)

    def test_invalid_quantity_does_not_create(self):
        response = self.client.post(
            reverse("workspace:request-create"),
            self.payload(qty_0="abc"),
        )
        self.assertEqual(response.status_code, 200)
        state = self.client.session[demo.STATE_KEY]
        self.assertEqual(len(state["requests"]), 4)

    def test_unknown_price_is_not_zero(self):
        response = self.client.post(
            reverse("workspace:request-create"),
            self.payload(price_0="", pending_0="on"),
            follow=True,
        )
        self.assertContains(response, "Новая демо-заявка")
        state = self.client.session[demo.STATE_KEY]
        created = state["requests"][-1]
        self.assertIsNone(created["amount"])
        self.assertIsNone(created["items"][0]["cost"])


class ResourcesTests(TestCase):
    def set_dit_role(self):
        self.client.post(
            reverse("workspace:set-role"),
            {"role": "Специалист ДИТ", "next": "/workspace/"},
            follow=True,
        )

    def test_resources_page_shows_department_and_pool(self):
        response = self.client.get(
            reverse("workspace:resources"),
            {"dept": demo.DEPARTMENTS[1]},
        )
        self.assertContains(response, demo.DEPARTMENTS[1])
        self.assertContains(response, "Свободно в общем пуле компании")
        self.assertContains(response, "64")

    def test_snapshot_edit_requires_dit_role(self):
        self.client.post(
            reverse("workspace:snapshot-allocation", args=[0]),
            {"current": "99", "approved": "100"},
            follow=True,
        )
        state = self.client.session[demo.STATE_KEY]
        self.assertEqual(state["alloc"][0]["current"], 10)

    def test_dit_can_edit_allocation_and_pool(self):
        self.set_dit_role()
        self.client.post(
            reverse("workspace:snapshot-allocation", args=[0]),
            {"current": "11", "approved": "12"},
            follow=True,
        )
        state = self.client.session[demo.STATE_KEY]
        self.assertEqual(state["alloc"][0]["current"], 11)
        self.assertEqual(state["alloc"][0]["approved"], 12)
        self.client.post(
            reverse("workspace:snapshot-pool"),
            {"free_vcpu": "1", "free_ram": "2", "free_hdd": "3"},
            follow=True,
        )
        state = self.client.session[demo.STATE_KEY]
        self.assertEqual(state["free"], [1, 2, 3])

    def test_csv_import_and_bad_header(self):
        self.set_dit_role()
        upload = SimpleUploadedFile(
            "snapshot.csv",
            b"department;resource;current;approved\n0;0;20;30\n",
            content_type="text/csv",
        )
        self.client.post(
            reverse("workspace:snapshot-import"),
            {"file": upload},
            follow=True,
        )
        state = self.client.session[demo.STATE_KEY]
        self.assertEqual(state["alloc"][0]["current"], 20)
        self.assertEqual(state["alloc"][0]["approved"], 30)

        bad = SimpleUploadedFile(
            "snapshot.csv",
            b"wrong;header\n0;0;1;2\n",
            content_type="text/csv",
        )
        self.client.post(
            reverse("workspace:snapshot-import"),
            {"file": bad},
            follow=True,
        )
        state = self.client.session[demo.STATE_KEY]
        self.assertEqual(state["alloc"][0]["current"], 20)

    def test_csv_sample_is_downloadable(self):
        response = self.client.get(reverse("workspace:snapshot-sample"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn(
            "department;resource;current;approved",
            response.content.decode("utf-8-sig"),
        )


class CostsTests(TestCase):
    def test_catalog_shows_seed_variants(self):
        response = self.client.get(reverse("workspace:costs"))
        self.assertContains(response, "Lenovo")
        self.assertContains(response, "MacBook")
        self.assertContains(response, "Оборудование")

    def test_variant_can_be_added_and_deleted(self):
        self.client.post(
            reverse("workspace:cost-variant-save"),
            {
                "object_index": "0",
                "name": "Тестовый вариант",
                "price": "123.45",
                "category": "Оборудование",
            },
            follow=True,
        )
        state = self.client.session[demo.STATE_KEY]
        self.assertEqual(state["price_variants"][-1]["name"], "Тестовый вариант")
        self.assertEqual(state["price_variants"][-1]["price"], "123.45")

        index = len(state["price_variants"]) - 1
        self.client.post(
            reverse("workspace:cost-variant-delete", args=[index]),
            {"category": "Оборудование"},
            follow=True,
        )
        state = self.client.session[demo.STATE_KEY]
        self.assertEqual(len(state["price_variants"]), 2)

    def test_invalid_price_is_rejected(self):
        self.client.post(
            reverse("workspace:cost-variant-save"),
            {
                "object_index": "0",
                "name": "Плохая цена",
                "price": "abc",
                "category": "Оборудование",
            },
            follow=True,
        )
        state = self.client.session[demo.STATE_KEY]
        self.assertEqual(len(state["price_variants"]), 2)


class AnnualSummaryTests(TestCase):
    def test_summary_shows_annual_plans(self):
        response = self.client.get(reverse("workspace:annual-summary"))
        self.assertContains(response, "Потребности дирекции на 2027 год")
        self.assertContains(response, "85 000")

    def test_csv_export(self):
        response = self.client.get(reverse("workspace:annual-summary-csv"))
        self.assertEqual(response.status_code, 200)
        body = response.content.decode("utf-8-sig")
        self.assertIn("id;department;status;cost", body)
        self.assertIn("1040", body)
