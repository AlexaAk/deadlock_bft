from django.test import SimpleTestCase


class RequestListTests(SimpleTestCase):
    def test_demo_workspace_lists_requests_without_database_access(self):
        response = self.client.get("/requests/")

        self.assertContains(response, "Заявки подразделений")
        self.assertContains(response, "DEMO-1042")

    def test_home_links_to_requests(self):
        self.assertContains(self.client.get("/"), 'href="/requests/"')
