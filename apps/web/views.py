from django.db.models import Model
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from apps.audits import services
from apps.audits.models import AuditRun, RunStatus
from apps.ingestion import book
from apps.products.services import DEFAULT_CODE, DEFAULT_NAME, latest_versions, rules_of
from apps.web import health
from apps.web.forms import UploadForm
from apps.web.report import build_report
from apps.web.workspace import current_workspace

FILES = (
    ("loans", book.LOANS, book.LOAN_COLUMNS),
    ("payments", book.PAYMENTS, book.PAYMENT_COLUMNS),
    ("postings", book.POSTINGS, book.POSTING_COLUMNS),
)


@require_http_methods(["GET", "POST"])
def upload(request: HttpRequest) -> HttpResponse:
    """Files are parsed into a run and forgotten; only the parsed rows are stored."""
    is_htmx = request.headers.get("HX-Request") == "true"
    workspace = current_workspace(request)
    result = None
    form = UploadForm(request.POST, request.FILES) if request.method == "POST" else UploadForm()

    if form.is_valid():
        run, result = services.ingest(
            workspace,
            form.contents("loans"),
            form.contents("payments"),
            form.contents("postings"),
            form.cleaned_data["as_of"],
            form.cleaned_data["tolerance"],
        )
        if result.ok:
            services.start_run(run.pk)
            if not is_htmx:
                return redirect("run", run.pk)
            response = HttpResponse(status=204)
            response["HX-Redirect"] = f"/runs/{run.pk}/"
            return response

    version = latest_versions(workspace)[DEFAULT_CODE]
    context = {
        "form": form,
        "result": result,
        "slots": _slots(result),
        "product_code": DEFAULT_CODE,
        "product_name": DEFAULT_NAME,
        "rules": rules_of(version),
    }
    if is_htmx:
        return render(request, "web/partials/feedback.html", {**context, "oob": True})
    return render(request, "web/upload.html", context)


def _slots(result: book.ValidationResult | None) -> list[dict[str, object]]:
    slots = []
    for key, filename, columns in FILES:
        errors = sum(e.file == filename for e in result.errors) if result else 0
        slots.append(
            {
                "key": key,
                "filename": filename,
                "columns": ", ".join(columns),
                "errors": errors,
                "rows": result.row_counts[filename] if result and not errors else None,
            }
        )
    return slots


def owned_run(request: HttpRequest, run_id: int) -> AuditRun:
    """Another workspace's run is indistinguishable from a missing one."""
    return _owned(AuditRun, pk=run_id, workspace=current_workspace(request))


def _owned[M: Model](model: type[M], **filters: object) -> M:
    return get_object_or_404(model, **filters)


@require_GET
def run_detail(request: HttpRequest, run_id: int) -> HttpResponse:
    run = owned_run(request, run_id)
    context = {"run": run, "processed": run.done_loans + run.failed_loans}
    if run.status in (RunStatus.COMPLETED, RunStatus.COMPLETED_WITH_ERRORS):
        context["report"] = build_report(run)
    if request.headers.get("HX-Request") == "true":
        response = render(request, "web/partials/progress.html", context)
        if run.finished:
            response["HX-Refresh"] = "true"
        return response
    return render(request, "web/run.html", context)


@require_GET
def healthz(request: HttpRequest) -> JsonResponse:
    checks = {"database": health.database_ok(), "redis": health.redis_ok()}
    return JsonResponse(checks, status=200 if all(checks.values()) else 503)
