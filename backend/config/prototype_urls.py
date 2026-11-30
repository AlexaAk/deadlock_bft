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

    # Подтверждение получения (UC-09).
    path(
        "requests/demo-1042/confirm/",
        TemplateView.as_view(template_name="prototypes/request_confirmation.html"),
        name="prototype-confirm",
    ),

    # Загрузка остатков (UC-01).

    # Свод годовых планов (UC-03).
]
