"""Business logic for runs. Views and tasks call these and nothing else."""

import hashlib
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from functools import partial

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from kombu.exceptions import OperationalError as BrokerError

from apps.audits import serialize
from apps.audits.models import AuditRun, Loan, LoanResult, Payment, Posting, RunStatus
from apps.audits.state import transition
from apps.findings.models import Finding
from apps.ingestion.book import ValidationResult, validate_book
from apps.products.models import ProductVersion, Workspace
from apps.products.services import latest_versions, plain, rules_of
from engine import types
from engine.compare import LoanAudit, audit_loan

logger = logging.getLogger(__name__)

STUCK_AFTER = timedelta(minutes=5)
MAX_REAPS = 3
_BATCH = 1000


def ingest(
    workspace: Workspace,
    loans_csv: bytes,
    payments_csv: bytes,
    postings_csv: bytes,
    as_of: date,
    tolerance: Decimal,
    versions: dict[str, ProductVersion] | None = None,
) -> tuple[AuditRun, ValidationResult]:
    """Creates a run that ends READY or REJECTED. The files themselves are not kept."""
    versions = versions or latest_versions(workspace)
    with transaction.atomic():
        run = AuditRun.objects.create(workspace=workspace, as_of=as_of, tolerance=tolerance)
        transition(run, RunStatus.VALIDATING)
        result = validate_book(loans_csv, payments_csv, postings_csv, versions.keys())
        if not result.ok:
            transition(run, RunStatus.REJECTED)
            return run, result
        _insert_rows(run, result, versions)
        digest = hashlib.sha256()
        for part in (loans_csv, payments_csv, postings_csv):
            digest.update(hashlib.sha256(part).digest())
        run.total_loans = len(result.loans)
        run.input_hash = digest.hexdigest()
        run.save(update_fields=["total_loans", "input_hash"])
        transition(run, RunStatus.READY)
    return run, result


def _insert_rows(
    run: AuditRun, result: ValidationResult, versions: dict[str, ProductVersion]
) -> None:
    loans = Loan.objects.bulk_create(
        [
            Loan(
                run=run,
                loan_ref=r.loan_id,
                product_version=versions[r.product_code],
                principal=r.terms.principal,
                annual_rate=r.terms.annual_rate,
                tenure_months=r.terms.tenure_months,
                disbursement_date=r.disbursement_date,
                first_due_date=r.terms.first_due_date,
            )
            for r in result.loans
        ],
        batch_size=_BATCH,
    )
    pairs = list(zip(loans, result.loans, strict=True))
    Payment.objects.bulk_create(
        [
            Payment(loan=loan, ref=p.ref, value_date=p.value_date, amount=p.amount, status=p.status)
            for loan, record in pairs
            for p in record.payments
        ],
        batch_size=_BATCH,
    )
    Posting.objects.bulk_create(
        [
            Posting(
                loan=loan,
                ref=p.ref,
                date=p.posting_date,
                type=p.type,
                installment_no=p.installment_no,
                amount=p.amount,
                payment_ref=p.payment_ref or "",
                reverses_ref=p.reverses_ref or "",
            )
            for loan, record in pairs
            for p in record.postings
        ],
        batch_size=_BATCH,
    )


def start_run(run_id: int) -> AuditRun:
    """READY to RUNNING. A repeat call (double click, retry) returns the run unchanged."""
    with transaction.atomic():
        run = AuditRun.objects.select_for_update().get(pk=run_id)
        if run.status == RunStatus.RUNNING or (run.finished and run.status != RunStatus.REJECTED):
            return run
        transition(run, RunStatus.RUNNING)
        run.heartbeat_at = timezone.now()
        run.save(update_fields=["heartbeat_at"])
        loan_ids = list(run.loans.order_by("pk").values_list("pk", flat=True))
        transaction.on_commit(partial(_dispatch, run.pk, loan_ids))
    return run


def _dispatch(run_id: int, loan_ids: Sequence[int]) -> None:
    from apps.audits.tasks import audit_loan_task  # tasks import this module

    try:
        for loan_id in loan_ids:
            audit_loan_task.delay(run_id, loan_id)
    except BrokerError:
        logger.exception("Dispatch failed, the reaper will retry", extra={"run_id": run_id})


@dataclass(frozen=True)
class LoanInputs:
    terms: types.LoanTerms
    rules: types.ProductRules
    payments: list[types.Payment]
    postings: list[types.Posting]


def inputs_of(loan: Loan) -> LoanInputs:
    return LoanInputs(
        types.LoanTerms(
            loan.principal, plain(loan.annual_rate), loan.tenure_months, loan.first_due_date
        ),
        rules_of(loan.product_version),
        [
            types.Payment(p.ref, p.value_date, p.amount, types.PaymentStatus(p.status))
            for p in loan.payments.order_by("value_date", "ref")
        ],
        [
            types.Posting(
                p.ref,
                p.date,
                types.PostingType(p.type),
                p.amount,
                p.installment_no,
                p.payment_ref or None,
                p.reverses_ref or None,
            )
            for p in loan.postings.order_by("date", "pk")
        ],
    )


def audit_one(run_id: int, loan_id: int) -> None:
    """Safe to deliver twice: the unique row plus replace-in-transaction gives one result."""
    started = time.monotonic()
    loan = (
        Loan.objects.select_related("run", "product_version")
        .filter(pk=loan_id, run_id=run_id)
        .first()
    )
    if loan is None or loan.run.status != RunStatus.RUNNING:
        return
    inputs = inputs_of(loan)

    audit: LoanAudit | None = None
    error = ""
    try:
        audit = audit_loan(
            inputs.terms,
            inputs.rules,
            inputs.payments,
            inputs.postings,
            loan.run.as_of,
            loan.run.tolerance,
        )
    except Exception as exc:  # recorded on the loan and never retried (PRD 10)
        error = f"{type(exc).__name__}: the calculation failed"
        logger.exception("Loan audit failed", extra={"run_id": run_id, "loan_id": loan_id})

    _save_result(run_id, loan_id, audit, error)
    logger.info(
        "Loan audited",
        extra={
            "run_id": run_id,
            "loan_id": loan_id,
            "duration_ms": round((time.monotonic() - started) * 1000),
        },
    )


@transaction.atomic
def _save_result(run_id: int, loan_id: int, audit: LoanAudit | None, error: str) -> None:
    # The lock makes "count, then finalise" happen for one worker at a time.
    run = AuditRun.objects.select_for_update().get(pk=run_id)
    if run.status != RunStatus.RUNNING:
        return
    result, _ = LoanResult.objects.update_or_create(
        run=run,
        loan_id=loan_id,
        defaults={
            "state": LoanResult.State.DONE if audit else LoanResult.State.FAILED,
            "expected_schedule": serialize.schedule_json(audit) if audit else {},
            "trace": serialize.trace_json(audit) if audit else {},
            "error": error,
        },
    )
    result.findings.all().delete()
    if audit:
        _save_findings(result, audit)
    _record_progress(run)


def _save_findings(result: LoanResult, audit: LoanAudit) -> None:
    saved = Finding.objects.bulk_create(
        [
            Finding(
                result=result,
                code=f.code,
                severity=f.severity,
                installment_no=f.installment_no,
                component=f.component,
                payment_ref=f.payment_ref or "",
                expected=f.expected,
                actual=f.actual,
                difference=f.difference,
                explanation=f.explanation,
            )
            for f in audit.findings
        ]
    )
    # Parents are set afterwards, once every finding has its primary key.
    children = []
    for row, found in zip(saved, audit.findings, strict=True):
        if found.consequence_of is not None:
            row.parent = saved[found.consequence_of]
            children.append(row)
    Finding.objects.bulk_update(children, ["parent"])


def _record_progress(run: AuditRun) -> None:
    counts = run.results.aggregate(
        done=Count("pk", filter=Q(state=LoanResult.State.DONE)),
        failed=Count("pk", filter=Q(state=LoanResult.State.FAILED)),
    )
    run.done_loans, run.failed_loans = counts["done"], counts["failed"]
    run.heartbeat_at = timezone.now()
    run.save(update_fields=["done_loans", "failed_loans", "heartbeat_at"])
    if run.done_loans + run.failed_loans >= run.total_loans:
        transition(
            run, RunStatus.COMPLETED_WITH_ERRORS if run.failed_loans else RunStatus.COMPLETED
        )


def reap_stuck_runs() -> int:
    """Re-dispatches loans a dead worker never finished; gives up after MAX_REAPS."""
    cutoff = timezone.now() - STUCK_AFTER
    stuck = AuditRun.objects.filter(status=RunStatus.RUNNING, heartbeat_at__lt=cutoff)
    reaped = 0
    for run_id in list(stuck.values_list("pk", flat=True)):
        with transaction.atomic():
            run = stuck.select_for_update(skip_locked=True).filter(pk=run_id).first()
            if run is None:
                continue
            reaped += 1
            if run.reap_count >= MAX_REAPS:
                transition(run, RunStatus.FAILED)
                continue
            run.reap_count += 1
            run.heartbeat_at = timezone.now()
            run.save(update_fields=["reap_count", "heartbeat_at"])
            missing = list(run.loans.exclude(results__run=run).values_list("pk", flat=True))
            transaction.on_commit(partial(_dispatch, run.pk, missing))
    return reaped


def delete_expired_workspaces() -> int:
    """Removes each expired workspace with its products, runs and findings (PRD 13)."""
    expired = Workspace.objects.filter(expires_at__lte=timezone.now())
    count = expired.count()
    expired.delete()
    return count
