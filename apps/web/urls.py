from django.urls import path

from apps.web import views

urlpatterns = [
    path("", views.landing, name="landing"),
    path("upload/", views.upload, name="upload"),
    path("runs/sample/", views.sample_run, name="sample"),
    path("runs/<int:run_id>/", views.run_detail, name="run"),
    path("runs/<int:run_id>/export.csv", views.export, name="export"),
    path("runs/<int:run_id>/loans/<path:loan_ref>/", views.loan_detail, name="loan"),
    path("findings/<int:finding_id>/", views.finding_detail, name="finding"),
    path("products/", views.product_list, name="products"),
    path("method/", views.method, name="method"),
    path("accuracy/", views.accuracy, name="accuracy"),
    path("healthz", views.healthz, name="healthz"),
]
