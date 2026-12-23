from django.urls import path

from apps.web import views

urlpatterns = [
    path("", views.upload, name="upload"),
    path("runs/<int:run_id>/", views.run_detail, name="run"),
    path("healthz", views.healthz, name="healthz"),
]
