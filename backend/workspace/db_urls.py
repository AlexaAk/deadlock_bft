from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from core.access import APPLICANT, has_role

from workspace import db_views

app_name = "workspace-db"


class WorkspaceLogin(auth_views.LoginView):
    def get_default_redirect_url(self):
        destination = (
            "dashboard" if has_role(self.request.user, APPLICANT) else "request-list"
        )
        return reverse_lazy(f"workspace-db:{destination}")


urlpatterns = [
    path("", db_views.dashboard, name="dashboard"),
    path(
        "login/",
        WorkspaceLogin.as_view(
            template_name="workspace/db/login.html",
        ),
        name="login",
    ),
    path(
        "logout/",
        auth_views.LogoutView.as_view(
            next_page=reverse_lazy("workspace-db:login"),
        ),
        name="logout",
    ),
    path("requests/", db_views.request_list, name="request-list"),
    path("requests/new/", db_views.request_create, name="request-create"),
    path("requests/<int:pk>/edit/", db_views.request_create, name="request-edit"),
    path(
        "requests/<int:pk>/workflow/",
        db_views.request_workflow,
        name="request-workflow",
    ),
    path("requests/<int:pk>/", db_views.request_detail, name="request-detail"),
    path("resources/", db_views.resources, name="resources"),
    path("costs/", db_views.costs, name="costs"),
]
