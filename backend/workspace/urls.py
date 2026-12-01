from django.urls import path

from workspace import views

app_name = "workspace"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("requests/", views.request_list, name="request-list"),
    path("requests/new/", views.request_create, name="request-create"),
    path("requests/<int:pk>/", views.request_detail, name="request-detail"),
    path(
        "requests/<int:pk>/comment/",
        views.request_comment,
        name="request-comment",
    ),
    path(
        "requests/<int:pk>/action/",
        views.request_action,
        name="request-action",
    ),
    path("role/", views.set_role, name="set-role"),
    path("resources/", views.resources, name="resources"),
    path(
        "resources/snapshot/",
        views.resources_snapshot,
        name="resources-snapshot",
    ),
    path(
        "resources/snapshot/allocation/<int:index>/",
        views.snapshot_allocation,
        name="snapshot-allocation",
    ),
    path(
        "resources/snapshot/pool/",
        views.snapshot_pool,
        name="snapshot-pool",
    ),
    path(
        "resources/snapshot/import/",
        views.snapshot_import,
        name="snapshot-import",
    ),
    path(
        "resources/snapshot/sample/",
        views.snapshot_sample,
        name="snapshot-sample",
    ),
    path("costs/", views.costs, name="costs"),
    path("costs/variants/", views.cost_variant_save, name="cost-variant-save"),
    path(
        "costs/variants/<int:index>/delete/",
        views.cost_variant_delete,
        name="cost-variant-delete",
    ),
    path("plans/summary/", views.annual_summary, name="annual-summary"),
    path(
        "plans/summary/export/",
        views.annual_summary_csv,
        name="annual-summary-csv",
    ),
]
