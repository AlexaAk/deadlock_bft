from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from workspace import db_views

app_name = "workspace-db"

urlpatterns = [
    path("", db_views.dashboard, name="dashboard"),
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="workspace/db/login.html",
            next_page=reverse_lazy("workspace-db:dashboard"),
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
    path("requests/<int:pk>/", db_views.request_detail, name="request-detail"),
    path("resources/", db_views.resources, name="resources"),
    path("costs/", db_views.costs, name="costs"),
]
