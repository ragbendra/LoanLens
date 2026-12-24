from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.api import views

urlpatterns = [
    path("runs/", views.Runs.as_view()),
    path("runs/sample/", views.sample_run),
    path("runs/<int:run_id>/", views.run_detail),
    path("runs/<int:run_id>/start/", views.start),
    path("runs/<int:run_id>/summary/", views.run_summary),
    path("runs/<int:run_id>/findings/", views.findings),
    path("runs/<int:run_id>/loans/<path:loan_ref>/", views.loan_detail),
    path("runs/<int:run_id>/export.csv", views.export),
    path("findings/<int:finding_id>/", views.finding_review),
    path("products/", views.Products.as_view()),
    path("healthz", views.healthz),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
]
