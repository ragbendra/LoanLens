import json
from functools import lru_cache

from django.conf import settings
from django.core.paginator import Paginator
from django.db.models import Model
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.audits import services
from apps.audits.models import AuditRun, LoanResult, RunStatus
from apps.findings import services as finding_services
from apps.findings import summary
from apps.findings.models import Finding, ReviewStatus
from apps.ingestion import book
from apps.products import services as products
from apps.web import health, loan_view
from apps.web.forms import ProductForm, UploadForm
from apps.web.ratelimit import limited
from apps.web.sample import create_sample_run
from apps.web.workspace import current_workspace
from datagen.evaluate import RESULTS
from engine import types
from engine.compare import audit_loan

FILES = (
    ("loans", book.LOANS, book.LOAN_COLUMNS),
    ("payments", book.PAYMENTS, book.PAYMENT_COLUMNS),
    ("postings", book.POSTINGS, book.POSTING_COLUMNS),
)
PAGE_SIZE = 25


@lru_cache(maxsize=1)
def _preview() -> types.Finding:
    """A real finding computed by the engine, not a mock-up."""
    from datetime import date
    from decimal import Decimal

    terms = types.LoanTerms(Decimal("120000.00"), Decimal("24"), 12, date(2026, 2, 5))
    audit = audit_loan(
        terms,
        products.DEFAULT_RULES,
        [types.Payment("P1", date(2026, 2, 7), Decimal("11347.15"))],
        [
            types.Posting(
                "I1",
                date(2026, 2, 5),
                types.PostingType.INTEREST_CHARGE,
                Decimal("2400.00"),
                1,
            ),
            types.Posting(
                "N1", date(2026, 2, 7), types.PostingType.PENAL_CHARGE, Decimal("35.00"), 1
            ),
        ],
        date(2026, 3, 1),
    )
    return audit.findings[0]


@require_GET
def landing(request: HttpRequest) -> HttpResponse:
    return render(request, "web/landing.html", {"finding": _preview()})


@require_POST
@limited("start")
def sample_run(request: HttpRequest) -> HttpResponse:
    run = create_sample_run(current_workspace(request))
    services.start_run(run.pk)
    return redirect("run", run.pk)


@require_http_methods(["GET", "POST"])
@limited("upload")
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

    context = {
        "form": form,
        "result": result,
        "slots": _slots(result),
        "versions": products.latest_versions(workspace).values(),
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


def _owned[M: Model](model: type[M], **filters: object) -> M:
    """Another workspace's object is indistinguishable from a missing one."""
    return get_object_or_404(model, **filters)


def owned_run(request: HttpRequest, run_id: int) -> AuditRun:
    return _owned(AuditRun, pk=run_id, workspace=current_workspace(request))


@require_GET
def run_detail(request: HttpRequest, run_id: int) -> HttpResponse:
    run = owned_run(request, run_id)
    context: dict[str, object] = {"run": run, "processed": run.done_loans + run.failed_loans}
    done = run.status in (RunStatus.COMPLETED, RunStatus.COMPLETED_WITH_ERRORS)
    target = request.headers.get("HX-Target")
    if done:
        filters = {
            "code": request.GET.get("type", ""),
            "severity": request.GET.get("severity", ""),
            "loan": request.GET.get("loan", "").strip(),
        }
        page = Paginator(summary.filtered(run, **filters), PAGE_SIZE).get_page(
            request.GET.get("page")
        )
        query = request.GET.copy()
        query.pop("page", None)
        context |= {"filters": filters, "page": page, "query": query.urlencode()}
        if target == "findings":
            return render(request, "web/partials/findings_table.html", context)
        context |= {
            "report": summary.summarise(run),
            "severities": list(types.Severity),  # a class would be called by the template
            "failed": run.results.filter(state=LoanResult.State.FAILED).select_related("loan")[:20],
        }
    if request.headers.get("HX-Request") == "true" and target == "progress":
        response = render(request, "web/partials/progress.html", context)
        if run.finished:
            response["HX-Refresh"] = "true"
        return response
    return render(request, "web/run.html", context)


@require_GET
def loan_detail(request: HttpRequest, run_id: int, loan_ref: str) -> HttpResponse:
    run = owned_run(request, run_id)
    result = _owned(LoanResult, run=run, loan__loan_ref=loan_ref)
    context = {
        "run": run,
        "result": result,
        "loan": result.loan,
        "rate": loan_view.rate_of(result),
        "rules": products.rules_of(result.loan.product_version),
        "rows": loan_view.installments(result),
        "findings": result.findings.order_by("installment_no", "pk"),
        "payments": result.loan.payments.order_by("value_date", "ref"),
    }
    return render(request, "web/loan.html", context)


@require_http_methods(["GET", "POST"])
def finding_detail(request: HttpRequest, finding_id: int) -> HttpResponse:
    finding = _owned(Finding, pk=finding_id, result__run__workspace=current_workspace(request))
    is_htmx = request.headers.get("HX-Request") == "true"
    error = ""
    saved = False
    if request.method == "POST":
        try:
            finding_services.review(
                finding, request.POST.get("status", ""), request.POST.get("note", "")
            )
            saved = True
        except finding_services.ReviewError as exc:
            error = str(exc)
        if saved and not is_htmx:
            return redirect("finding", finding.pk)

    number = finding.installment_no
    loan = finding.result.loan
    rows = loan_view.installments(finding.result)
    context = {
        "finding": finding,
        "loan": loan,
        "run": finding.result.run,
        "row": next(r for r in rows if r.number == number),
        "rate": loan_view.rate_of(finding.result),
        "rules": products.rules_of(loan.product_version),
        "statuses": ReviewStatus.choices,
        "consequences": finding.consequences.order_by("installment_no", "pk"),
        "saved": saved,
        "error": error,
        "in_drawer": is_htmx,
    }
    template = "web/partials/finding_panel.html" if is_htmx else "web/finding.html"
    return render(request, template, context)


@require_GET
def export(request: HttpRequest, run_id: int) -> HttpResponse:
    run = owned_run(request, run_id)
    response = HttpResponse(finding_services.export_csv(run), content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="loanlens-run-{run.pk}.csv"'
    return response


@require_http_methods(["GET", "POST"])
def product_list(request: HttpRequest) -> HttpResponse:
    workspace = current_workspace(request)
    form = ProductForm(request.POST) if request.method == "POST" else ProductForm()
    if form.is_valid():
        data = form.cleaned_data
        products.add_version(workspace, data["code"], data["name"], form.rules())
        return redirect("products")
    context = {
        "form": form,
        "products": workspace.products.prefetch_related("versions"),
    }
    return render(request, "web/products.html", context)


@require_GET
def method(request: HttpRequest) -> HttpResponse:
    return render(request, "web/method.html", {"rules": products.DEFAULT_RULES})


@require_GET
def accuracy(request: HttpRequest) -> HttpResponse:
    """The committed results of `make evaluate`; a test keeps them current."""
    results = json.loads(RESULTS.read_text(encoding="utf-8"))
    return render(request, "web/accuracy.html", {"r": results})


@require_GET
def healthz(request: HttpRequest) -> JsonResponse:
    checks = {"database": health.database_ok(), "redis": health.redis_ok()}
    return JsonResponse(checks, status=200 if all(checks.values()) else 503)


def site(request: HttpRequest) -> dict[str, str]:
    """Context processor: the link to the source code, when configured."""
    return {"repo_url": settings.REPO_URL}
