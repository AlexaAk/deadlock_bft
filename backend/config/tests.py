from django.test import SimpleTestCase


class HomePageTests(SimpleTestCase):
    def test_home_renders_the_project_title(self):
        response = self.client.get("/")

        self.assertContains(response, "Планирование потребностей")
        self.assertTemplateUsed(response, "home.html")
        self.assertContains(response, 'href="/requests/new/"')

    def test_unknown_route_returns_not_found(self):
        response = self.client.get("/not-a-page/")

        self.assertEqual(response.status_code, 404)


class RequestPrototypeTests(SimpleTestCase):
    def test_new_request_renders_the_prototype_without_database_access(self):
        response = self.client.get("/requests/new/")

        self.assertTemplateUsed(response, "request_prototype.html")
        self.assertContains(response, "Что нужно вашей команде?")
        self.assertRegex(response.text, r"Данные никуда не\s+отправляются\.")

    def test_new_request_does_not_accept_post(self):
        response = self.client.post("/requests/new/", {"title": "Демо"})

        self.assertEqual(response.status_code, 405)
