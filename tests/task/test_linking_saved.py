"""Links survive into the database, where the dashboard and export read them."""

from datetime import date
from decimal import Decimal

import pytest

from apps.audits import services
from apps.findings import summary
from apps.findings.models import Finding
from apps.ingestion.book import LOAN_COLUMNS, PAYMENT_COLUMNS, POSTING_COLUMNS
from tests.factories import csv_bytes, workspace

pytestmark = pytest.mark.django_db


def test_consequences_point_at_their_root(django_capture_on_commit_callbacks) -> None:
    run, result = services.ingest(
        workspace(),
        csv_bytes(LOAN_COLUMNS, ["L1,PL-24,120000.00,24,12,2026-01-05,2026-02-05"]),
        csv_bytes(PAYMENT_COLUMNS, []),
        csv_bytes(
            POSTING_COLUMNS,
            [
                "I1,L1,2026-02-05,INTEREST_CHARGE,1,2600.00,,",
                "I2,L1,2026-03-05,INTEREST_CHARGE,2,2406.15,,",
            ],
        ),
        date(2026, 3, 6),
        Decimal("1.00"),
    )
    assert result.ok

    with django_capture_on_commit_callbacks(execute=True):
        services.start_run(run.pk)

    children = Finding.objects.filter(result__run=run, parent__isnull=False)
    assert children.filter(code="RATE_MISMATCH").count() == 1
    assert all(c.parent.parent_id is None for c in children)
    report = summary.summarise(run)
    assert report.consequence_count == children.count() > 0
