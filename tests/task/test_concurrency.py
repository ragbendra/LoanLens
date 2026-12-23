"""Real threads, real row locks on PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import connection

from apps.audits import services
from apps.audits.models import LoanResult, RunStatus
from tests.factories import ready_run

pytestmark = pytest.mark.django_db(transaction=True)


def closing(function, *args):
    try:
        return function(*args)
    finally:
        connection.close()  # each thread has its own connection


def test_parallel_starts_and_workers_finalise_exactly_once(monkeypatch) -> None:
    run = ready_run(8)
    sent: list[int] = []
    monkeypatch.setattr(services, "_dispatch", lambda run_id, ids: sent.extend(ids))
    finals: list[str] = []
    real = services.transition

    def spy(target, to):
        real(target, to)
        if to == RunStatus.COMPLETED:
            finals.append(to)

    monkeypatch.setattr(services, "transition", spy)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _: closing(services.start_run, run.pk), range(4)))
        assert len(sent) == 8
        deliveries = sent + sent  # everything arrives twice
        list(pool.map(lambda i: closing(services.audit_one, run.pk, i), deliveries))

    run.refresh_from_db()
    assert (run.status, run.done_loans) == (RunStatus.COMPLETED, 8)
    assert LoanResult.objects.filter(run=run).count() == 8
    assert finals == [RunStatus.COMPLETED]
