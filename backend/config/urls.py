from django.urls import path
from django.views.generic import TemplateView

urlpatterns = [
    path("", TemplateView.as_view(template_name="home.html"), name="home"),
    path(
        "requests/new/",
        TemplateView.as_view(template_name="request_prototype.html"),
        name="request-prototype",
    ),
]
