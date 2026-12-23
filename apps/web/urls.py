from django.urls import path

from apps.web import views

urlpatterns = [
    path("", views.upload, name="upload"),
    path("healthz", views.healthz, name="healthz"),
]
