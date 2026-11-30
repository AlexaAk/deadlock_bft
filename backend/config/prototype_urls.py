from django.urls import path
from django.views.generic import TemplateView

urlpatterns = [
    path(
        "requests/",
        TemplateView.as_view(template_name="prototypes/request_list.html"),
        name="prototype-list",
    ),
    # Карточка и решение согласующего (UC-05).

    # Повторная подача (UC-06).

    # Фиксация исполнения (UC-07, UC-08).
    path(
        "requests/demo-1042/execute/",
        TemplateView.as_view(template_name="prototypes/request_execution.html"),
        name="prototype-execute",
    ),

    # Подтверждение получения (UC-09).

    # Загрузка остатков (UC-01).

    # Свод годовых планов (UC-03).
]
