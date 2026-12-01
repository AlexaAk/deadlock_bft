from django.urls import path
from django.views.generic import TemplateView

urlpatterns = [
    path(
        "requests/",
        TemplateView.as_view(template_name="prototypes/request_list.html"),
        name="prototype-list",
    ),
    # Карточка и решение согласующего (UC-05).
    path(
        "requests/demo-1042/",
        TemplateView.as_view(template_name="prototypes/request_detail.html"),
        name="prototype-detail",
    ),

    # Повторная подача (UC-06).
    path(
        "requests/demo-1042/revise/",
        TemplateView.as_view(template_name="prototypes/request_revision.html"),
        name="prototype-revise",
    ),

    # Фиксация исполнения (UC-07, UC-08).
    path(
        "requests/demo-1042/execute/",
        TemplateView.as_view(template_name="prototypes/request_execution.html"),
        name="prototype-execute",
    ),

    # Подтверждение получения (UC-09).
    path(
        "requests/demo-1042/confirm/",
        TemplateView.as_view(template_name="prototypes/request_confirmation.html"),
        name="prototype-confirm",
    ),

    # Загрузка остатков (UC-01).
    path(
        "resources/import/",
        TemplateView.as_view(template_name="prototypes/resource_import.html"),
        name="prototype-import",
    ),

    # Свод годовых планов (UC-03).
    path(
        "plans/summary/",
        TemplateView.as_view(template_name="prototypes/annual_summary.html"),
        name="prototype-summary",
    ),
]
