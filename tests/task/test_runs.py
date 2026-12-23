"""PRD 15.1 task layer: duplicate delivery, mid-task crash, one poisoned loan, the reaper."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.db import OperationalError
from django.utils import timezone

from apps.audits import services
from apps.audits.models import AuditRun, LoanResult, RunStatus
from apps.audits.state import IllegalTransition, transition
from apps.findings.models import Finding
from tests.factories import book, ready_run, workspace

pytestmark = pytest.mark.django_db


@pytest.fixture
def held(monkeypatch):
    """Records dispatches instead of running them, so a test controls delivery."""
    sent: list[tuple[int, int]] = []
    monkeypatch.setattr(
        services, "_dispatch", lambda run_id, ids: sent.extend((run_id, i) for i in ids)
    )
    return sent


def start(run: AuditRun, capture) -> None:
    with capture(execute=True):
        services.start_run(run.pk)


def snapshot(run: AuditRun) -> list[tuple]:
    return sorted(
        Finding.objects.filter(result__run=run).values_list(
            "result__loan__loan_ref", "code", "installment_no", "difference"
        )
    )


def test_a_run_completes_with_one_finding_per_loan(django_capture_on_commit_callbacks) -> None:
    run = ready_run(3)

    start(run, django_capture_on_commit_callbacks)

    run.refresh_from_db()
    assert (run.status, run.done_loans, run.failed_loans) == (RunStatus.COMPLETED, 3, 0)
    assert [row[1] for row in snapshot(run)] == ["PENAL_IN_GRACE"] * 3
    result = run.results.first()
    assert result.expected_schedule["emi"] == "11347.15"
    assert result.trace["allocations"][0]["payment_ref"].startswith("P-")


def test_a_bad_upload_is_rejected_and_stores_no_rows() -> None:
    loans, payments, postings = book(1)

    run, result = services.ingest(
        workspace(),
        loans,
        payments.replace(b"11347.15", b"-1"),
        postings,
        date(2026, 3, 1),
        Decimal(1),
    )

    assert not result.ok
    assert run.status == RunStatus.REJECTED
    assert run.loans.count() == 0
    with pytest.raises(IllegalTransition):
        services.start_run(run.pk)


def test_starting_twice_dispatches_once(held, django_capture_on_commit_callbacks) -> None:
    run = ready_run(2)

    start(run, django_capture_on_commit_callbacks)
    start(run, django_capture_on_commit_callbacks)

    assert len(held) == 2


def test_delivering_a_task_twice_changes_nothing(held, django_capture_on_commit_callbacks) -> None:
    run = ready_run(2)
    start(run, django_capture_on_commit_callbacks)
    first, second = held

    services.audit_one(*first)
    services.audit_one(*first)  # duplicate while the run is still going
    services.audit_one(*second)
    before = snapshot(run)
    services.audit_one(*second)  # duplicate after the run finished

    run.refresh_from_db()
    assert (run.status, run.done_loans, snapshot(run)) == (RunStatus.COMPLETED, 2, before)
    assert len(before) == 2


def test_a_crash_during_the_write_leaves_no_half_result(
    held, django_capture_on_commit_callbacks, monkeypatch
) -> None:
    run = ready_run(1)
    start(run, django_capture_on_commit_callbacks)

    with monkeypatch.context() as patch:
        patch.setattr(services, "_record_progress", _raise_database_error)
        with pytest.raises(OperationalError):
            services.audit_one(*held[0])
    assert (LoanResult.objects.count(), Finding.objects.count()) == (0, 0)

    services.audit_one(*held[0])  # redelivery
    run.refresh_from_db()
    assert run.status == RunStatus.COMPLETED


def _raise_database_error(run: AuditRun) -> None:
    raise OperationalError("connection lost")


def test_one_poisoned_loan_does_not_fail_the_run(
    django_capture_on_commit_callbacks, monkeypatch
) -> None:
    run = ready_run(3)
    real = services.audit_loan

    def poisoned(terms, rules, payments, *rest):
        if payments[0].ref == "P-L2":
            raise ZeroDivisionError
        return real(terms, rules, payments, *rest)

    monkeypatch.setattr(services, "audit_loan", poisoned)
    start(run, django_capture_on_commit_callbacks)

    run.refresh_from_db()
    assert (run.status, run.done_loans, run.failed_loans) == (
        RunStatus.COMPLETED_WITH_ERRORS,
        2,
        1,
    )
    assert "ZeroDivisionError" in run.results.get(state=LoanResult.State.FAILED).error


def make_stale(run: AuditRun) -> None:
    AuditRun.objects.filter(pk=run.pk).update(heartbeat_at=timezone.now() - timedelta(minutes=6))


def test_the_reaper_sends_only_missing_loans_then_gives_up(
    held, django_capture_on_commit_callbacks
) -> None:
    run = ready_run(2)
    start(run, django_capture_on_commit_callbacks)
    services.audit_one(*held[0])
    assert services.reap_stuck_runs() == 0  # progress is recent

    for attempt in range(1, services.MAX_REAPS + 1):
        held.clear()
        make_stale(run)
        with django_capture_on_commit_callbacks(execute=True):
            assert services.reap_stuck_runs() == 1
        run.refresh_from_db()
        assert (run.reap_count, len(held)) == (attempt, 1)

    make_stale(run)
    services.reap_stuck_runs()
    run.refresh_from_db()
    assert run.status == RunStatus.FAILED


def test_illegal_transitions_raise() -> None:
    run = ready_run(1)

    with pytest.raises(IllegalTransition):
        transition(run, RunStatus.COMPLETED)


def test_a_product_version_cannot_be_edited() -> None:
    version = workspace("v").products.get().versions.get()
    version.grace_days = 30

    with pytest.raises(ValueError):
        version.save()


def test_expired_workspaces_are_deleted_with_their_runs() -> None:
    run = ready_run(1)
    keep = workspace("fresh")
    type(keep).objects.filter(pk=run.workspace_id).update(expires_at=timezone.now())

    assert services.delete_expired_workspaces() == 1
    assert not AuditRun.objects.exists()
    assert list(type(keep).objects.all()) == [keep]
