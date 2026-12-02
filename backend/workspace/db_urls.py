from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy
from django.views.generic import RedirectView

from core.access import APPLICANT, DEPARTMENT_MANAGER, DIT, IT_DIRECTOR, has_role

from workspace import db_views, resource_views

app_name = "workspace-db"


class WorkspaceLogin(auth_views.LoginView):
    def get_default_redirect_url(self):
        actor = self.request.user
        if has_role(actor, IT_DIRECTOR) or has_role(actor, DIT):
            destination = "dashboard"
        elif has_role(actor, APPLICANT):
            destination = "request-list"
        elif has_role(actor, DIT) or has_role(actor, IT_DIRECTOR):
            destination = "request-list"
        elif has_role(actor, DEPARTMENT_MANAGER):
            destination = "request-list"
        else:
            destination = "request-list"
        return reverse_lazy(f"workspace-db:{destination}")


urlpatterns = [
    path("", db_views.dashboard, name="dashboard"),
    path("company/", RedirectView.as_view(pattern_name="workspace-db:dashboard", query_string=True), name="company-dashboard"),
    path(
        "login/",
        WorkspaceLogin.as_view(
            template_name="workspace/db/login.html",
            extra_context={"workspace_login_page": True},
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
    path("annual-plan/", db_views.director_plan, name="annual-plan"),
    path("users/", db_views.employees, name="employees"),
    path("users/new/", db_views.employees, {"create": True}, name="employee-create"),
    path("users/<int:pk>/edit/", db_views.employees, name="employee-edit"),
    path("resources/", db_views.resources, name="resources"),
    path(
        "resources/state/<int:pk>/",
        resource_views.department_state,
        name="resource-state",
    ),
    path("costs/", resource_views.costs, name="costs"),
    path("costs/new/", resource_views.catalog_edit, name="catalog-create"),
    path("costs/<int:pk>/edit/", resource_views.catalog_edit, name="catalog-edit"),
    path(
        "costs/<int:pk>/variants/new/",
        resource_views.catalog_edit,
        {"operation": "variant"},
        name="catalog-variant",
    ),
    path(
        "costs/<int:pk>/tariffs/new/",
        resource_views.catalog_edit,
        {"operation": "tariff"},
        name="catalog-tariff",
    ),
    path(
        "costs/<int:pk>/archive/",
        resource_views.catalog_edit,
        {"operation": "archive"},
        name="catalog-archive",
    ),
]
