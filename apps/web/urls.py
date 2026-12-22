from django.urls import path

from apps.web import views

urlpatterns = [path("healthz", views.healthz, name="healthz")]
