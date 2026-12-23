"""A tiny book with one planted error per loan, for app-level tests."""

from datetime import date, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.audits import services
from apps.audits.models import AuditRun
from apps.ingestion.book import LOAN_COLUMNS, PAYMENT_COLUMNS, POSTING_COLUMNS
from apps.products.models import Workspace
from apps.products.services import ensure_default_product


def csv_bytes(columns: tuple[str, ...], rows: list[str]) -> bytes:
    return "\n".join((",".join(columns), *rows, "")).encode()


def book(loans: int = 1) -> tuple[bytes, bytes, bytes]:
    """Each loan pays within grace and is still billed a 35.00 penalty."""
    ids = [f"L{n}" for n in range(1, loans + 1)]
    return (
        csv_bytes(LOAN_COLUMNS, [f"{i},PL-24,120000.00,24,12,2026-01-05,2026-02-05" for i in ids]),
        csv_bytes(PAYMENT_COLUMNS, [f"P-{i},{i},2026-02-07,11347.15,SUCCESS" for i in ids]),
        csv_bytes(
            POSTING_COLUMNS,
            [f"I-{i},{i},2026-02-05,INTEREST_CHARGE,1,2400.00,," for i in ids]
            + [f"N-{i},{i},2026-02-07,PENAL_CHARGE,1,35.00,," for i in ids],
        ),
    )


def workspace(key: str = "test") -> Workspace:
    created = Workspace.objects.create(
        session_key=key, expires_at=timezone.now() + timedelta(hours=1)
    )
    ensure_default_product(created)
    return created


def ready_run(loans: int = 3, owner: Workspace | None = None) -> AuditRun:
    run, result = services.ingest(
        owner or workspace(), *book(loans), date(2026, 3, 1), Decimal("1.00")
    )
    assert result.ok
    return run
