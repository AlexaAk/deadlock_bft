from django.test import SimpleTestCase


class HomePageTests(SimpleTestCase):
    def test_home_renders_the_project_title(self):
        response = self.client.get("/")

        self.assertContains(response, "Планирование потребностей")
        self.assertTemplateUsed(response, "home.html")

    def test_unknown_route_returns_not_found(self):
        response = self.client.get("/not-a-page/")

        self.assertEqual(response.status_code, 404)
