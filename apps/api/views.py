"""REST API (PRD 11). Views check ownership and call the same services as the web pages."""

from dataclasses import asdict
from typing import Any

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import serializers as fields
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.exceptions import Throttled
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api import serializers
from apps.api.errors import Conflict, UploadRejected
from apps.audits import services
from apps.audits.models import AuditRun, LoanResult, RunStatus
from apps.audits.state import IllegalTransition
from apps.findings import services as finding_services
from apps.findings import summary
from apps.findings.models import Finding
from apps.products import services as products
from apps.web import health
from apps.web.forms import ProductForm, UploadForm
from apps.web.ratelimit import seconds_to_wait
from apps.web.sample import create_sample_run
from apps.web.workspace import current_workspace
from engine.compare import DEFAULT_TOLERANCE

RUN = serializers.RunSerializer


def _limit(scope: str, request: Request) -> None:
    wait = seconds_to_wait(scope, request._request)
    if wait is not None:
        raise Throttled(wait)


def _run(request: Request, run_id: int) -> AuditRun:
    """Another workspace's run is indistinguishable from a missing one."""
    return get_object_or_404(AuditRun, pk=run_id, workspace=current_workspace(request._request))


def _finished_run(request: Request, run_id: int) -> AuditRun:
    run = _run(request, run_id)
    if run.status not in (RunStatus.COMPLETED, RunStatus.COMPLETED_WITH_ERRORS):
        raise Conflict(f"The run is {run.status}; results are not available.", code="not_ready")
    return run


def _form_errors(form: Any) -> fields.ValidationError:
    return fields.ValidationError({name: list(errors) for name, errors in form.errors.items()})


class Runs(APIView):
    parser_classes = [MultiPartParser]

    @extend_schema(request=serializers.UploadSerializer, responses={201: RUN})
    def post(self, request: Request) -> Response:
        _limit("upload", request)
        data = {
            "as_of": timezone.localdate().isoformat(),
            "tolerance": str(DEFAULT_TOLERANCE),
            **request.POST.dict(),
        }
        form = UploadForm(data, request.FILES)
        if not form.is_valid():
            raise _form_errors(form)
        run, result = services.ingest(
            current_workspace(request._request),
            form.contents("loans"),
            form.contents("payments"),
            form.contents("postings"),
            form.cleaned_data["as_of"],
            form.cleaned_data["tolerance"],
        )
        if not result.ok:
            raise UploadRejected(
                f"{result.error_count} errors. Nothing was processed.",
                [asdict(error) for error in result.errors],
            )
        return Response(RUN(run).data, status=status.HTTP_201_CREATED)


@extend_schema(request=None, responses={201: RUN})
@api_view(["POST"])
def sample_run(request: Request) -> Response:
    _limit("start", request)
    run = create_sample_run(current_workspace(request._request))
    return Response(RUN(run).data, status=status.HTTP_201_CREATED)


@extend_schema(responses=RUN)
@api_view(["GET"])
def run_detail(request: Request, run_id: int) -> Response:
    return Response(RUN(_run(request, run_id)).data)


@extend_schema(request=None, responses=RUN)
@api_view(["POST"])
def start(request: Request, run_id: int) -> Response:
    run = _run(request, run_id)
    _limit("start", request)
    try:
        run = services.start_run(run.pk)
    except IllegalTransition:
        raise Conflict(f"A {run.status} run cannot be started.") from None
    run.refresh_from_db()
    return Response(RUN(run).data)


@extend_schema(responses=serializers.SummarySerializer)
@api_view(["GET"])
def run_summary(request: Request, run_id: int) -> Response:
    report = summary.summarise(_finished_run(request, run_id))
    return Response(serializers.SummarySerializer(report).data)


class Pages(PageNumberPagination):
    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100


@extend_schema(
    parameters=[
        OpenApiParameter(name, str, description=text)
        for name, text in (
            ("code", "Finding type"),
            ("severity", "HIGH, MEDIUM or LOW"),
            ("loan", "Part of a loan ID"),
        )
    ]
    + [OpenApiParameter("page", int), OpenApiParameter("page_size", int)],
    responses=serializers.FindingSerializer(many=True),
)
@api_view(["GET"])
def findings(request: Request, run_id: int) -> Response:
    """Root causes, each with its knock-on findings nested."""
    query = request.query_params
    found = summary.filtered(
        _finished_run(request, run_id),
        query.get("code", ""),
        query.get("severity", ""),
        query.get("loan", "").strip(),
    )
    pages = Pages()
    page = pages.paginate_queryset(found, request)
    return pages.get_paginated_response(serializers.FindingSerializer(page, many=True).data)


@extend_schema(responses=serializers.LoanDetailSerializer)
@api_view(["GET"])
def loan_detail(request: Request, run_id: int, loan_ref: str) -> Response:
    result = get_object_or_404(
        LoanResult.objects.select_related("loan"),
        run=_run(request, run_id),
        loan__loan_ref=loan_ref,
    )
    loan = result.loan
    data = {
        "loan_id": loan.loan_ref,
        "state": result.state,
        "error": result.error,
        "schedule": result.expected_schedule,
        "trace": result.trace,
        "payments": [
            {
                "ref": p.ref,
                "value_date": p.value_date.isoformat(),
                "amount": str(p.amount),
                "status": p.status,
            }
            for p in loan.payments.order_by("value_date", "ref")
        ],
        "postings": [
            {
                "ref": p.ref,
                "date": p.date.isoformat(),
                "type": p.type,
                "installment_no": p.installment_no,
                "amount": str(p.amount),
                "payment_ref": p.payment_ref,
                "reverses_ref": p.reverses_ref,
            }
            for p in loan.postings.order_by("date", "pk")
        ],
        "findings": result.findings.order_by("installment_no", "pk"),
    }
    return Response(serializers.LoanDetailSerializer(data).data)


@extend_schema(request=serializers.ReviewSerializer, responses=serializers.ConsequenceSerializer)
@api_view(["PATCH"])
def finding_review(request: Request, finding_id: int) -> Response:
    finding = get_object_or_404(
        Finding,
        pk=finding_id,
        result__run__workspace=current_workspace(request._request),
    )
    body = serializers.ReviewSerializer(data=request.data)
    body.is_valid(raise_exception=True)
    finding_services.review(
        finding,
        body.validated_data.get("status", finding.review_status),
        body.validated_data.get("note", finding.note),
    )
    return Response(serializers.ConsequenceSerializer(finding).data)


@extend_schema(responses={(200, "text/csv"): OpenApiTypes.STR})
@api_view(["GET"])
def export(request: Request, run_id: int) -> HttpResponse:
    run = _finished_run(request, run_id)
    response = HttpResponse(finding_services.export_csv(run), content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="loanlens-run-{run.pk}.csv"'
    return response


class Products(APIView):
    @extend_schema(responses=serializers.ProductSerializer(many=True))
    def get(self, request: Request) -> Response:
        owned = current_workspace(request._request).products.prefetch_related("versions")
        return Response(serializers.ProductSerializer(owned.order_by("code"), many=True).data)

    @extend_schema(
        request=serializers.NewVersionSerializer, responses={201: serializers.VersionSerializer}
    )
    def post(self, request: Request) -> Response:
        form = ProductForm(request.data)
        if not form.is_valid():
            raise _form_errors(form)
        version = products.add_version(
            current_workspace(request._request),
            form.cleaned_data["code"],
            form.cleaned_data["name"],
            form.rules(),
        )
        version.refresh_from_db()
        return Response(serializers.VersionSerializer(version).data, status=status.HTTP_201_CREATED)


_HEALTH = inline_serializer(
    "Health", {"database": fields.BooleanField(), "redis": fields.BooleanField()}
)


@extend_schema(responses={200: _HEALTH, 503: _HEALTH})
@api_view(["GET"])
def healthz(request: Request) -> Response:
    checks = {"database": health.database_ok(), "redis": health.redis_ok()}
    return Response(checks, status=200 if all(checks.values()) else 503)
