from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_http_methods

from apps.ingestion import book
from apps.web import health
from apps.web.forms import UploadForm
from apps.web.products import DEFAULT_CODE, DEFAULT_NAME, PRODUCTS
from apps.web.report import build_report

FILES = (
    ("loans", book.LOANS, book.LOAN_COLUMNS),
    ("payments", book.PAYMENTS, book.PAYMENT_COLUMNS),
    ("postings", book.POSTINGS, book.POSTING_COLUMNS),
)


@require_http_methods(["GET", "POST"])
def upload(request: HttpRequest) -> HttpResponse:
    """Nothing is stored: files are parsed, audited and forgotten within the request."""
    is_htmx = request.headers.get("HX-Request") == "true"
    result = None
    form = UploadForm(request.POST, request.FILES) if request.method == "POST" else UploadForm()

    if form.is_valid():
        result = book.validate_book(
            form.contents("loans"),
            form.contents("payments"),
            form.contents("postings"),
            PRODUCTS.keys(),
        )
        if result.ok:
            report = build_report(
                result.loans, form.cleaned_data["as_of"], form.cleaned_data["tolerance"]
            )
            if not is_htmx:
                return render(request, "web/results.html", {"report": report})
            response = render(request, "web/partials/results.html", {"report": report})
            response["HX-Retarget"] = "#content"
            response["HX-Reswap"] = "innerHTML"
            return response

    context = {
        "form": form,
        "result": result,
        "slots": _slots(result),
        "product_code": DEFAULT_CODE,
        "product_name": DEFAULT_NAME,
        "rules": PRODUCTS[DEFAULT_CODE],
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


@require_GET
def healthz(request: HttpRequest) -> JsonResponse:
    checks = {"database": health.database_ok(), "redis": health.redis_ok()}
    return JsonResponse(checks, status=200 if all(checks.values()) else 503)
