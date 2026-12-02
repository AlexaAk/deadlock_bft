from django.test import TestCase
from django.utils import timezone
from core.access import workflow_visible_requests, may_edit_request, can_edit_state
from core.demo_access import sync_demo_admin_permissions
from core.models import AppUser, Department, Role, Request, Employee
from core.services.workflow import available_actions
from workspace.db_forms import EmployeeForm


class RevisedRolesTests(TestCase):
    def setUp(self):
        self.team = Department.objects.create(name="A")
        self.other = Department.objects.create(name="B")
        self.users = {}
        for code in ("applicant", "department_manager", "dit", "it_director"):
            role = Role.objects.create(code=code, name=code)
            user = AppUser.objects.create_user(username=code, department=self.team)
            user.roles.add(role)
            self.users[code] = user
        self.peer = AppUser.objects.create_user(username="peer", department=self.team)
        self.mine = Request.objects.create(author=self.users["applicant"], department=self.team, kind="operational", year=timezone.localdate().year, status="on_review", version=1)
        self.theirs = Request.objects.create(author=self.peer, department=self.team, kind="operational", year=timezone.localdate().year, status="on_review", version=1)
        self.foreign = Request.objects.create(author=self.peer, department=self.other, kind="annual", year=timezone.localdate().year + 1, status="on_approval", version=1)

    def test_scopes_and_proxy_edit(self):
        self.assertEqual(list(workflow_visible_requests(self.users["applicant"])), [self.mine])
        self.assertSetEqual(set(workflow_visible_requests(self.users["department_manager"])), {self.mine, self.theirs})
        self.assertEqual(workflow_visible_requests(self.users["dit"]).count(), 3)
        self.assertEqual(workflow_visible_requests(self.users["it_director"]).count(), 3)
        self.assertTrue(may_edit_request(self.users["department_manager"], self.theirs))
        self.assertFalse(may_edit_request(self.users["department_manager"], self.foreign))

    def test_role_endpoints(self):
        for code, root, annual, ownstate, foreignstate in [("applicant",403,403,403,403),("department_manager",403,403,200,403),("dit",200,403,200,200),("it_director",200,200,200,200)]:
            self.client.force_login(self.users[code])
            for path, expected in [("/workspace/",root),("/workspace/annual-plan/",annual),(f"/workspace/resources/state/{self.team.pk}/",ownstate),(f"/workspace/resources/state/{self.other.pk}/",foreignstate),("/workspace/users/new/",200),("/workspace/costs/",200)]:
                with self.subTest(role=code,path=path):
                    self.assertEqual(self.client.get(path).status_code, expected)

    def test_account_binding_guard(self):
        form = EmployeeForm({"full_name":"Иван Иванов", "account":self.peer.pk}, department_id=self.team.pk, allow_account=False)
        self.assertFalse(form.is_valid())
        form = EmployeeForm({"full_name":"Иван Иванов", "account":""}, department_id=self.team.pk, allow_account=False)
        self.assertTrue(form.is_valid(), form.errors)

    def test_status_separation(self):
        self.assertIn("review", available_actions(self.users["dit"], self.mine))
        self.assertNotIn("approve", available_actions(self.users["dit"], self.foreign))
        self.assertIn("approve", available_actions(self.users["it_director"], self.foreign))
        self.assertNotIn("review", available_actions(self.users["it_director"], self.mine))

    def test_admin_minimal_grants(self):
        sync_demo_admin_permissions()
        for code in ("dit", "it_director"):
            user = AppUser.objects.get(pk=self.users[code].pk)
            self.assertTrue(user.is_staff)
            self.assertFalse(user.is_superuser)
            self.assertTrue(user.has_perm("core.change_resource"))
            self.assertFalse(user.has_perm("core.change_appuser"))
