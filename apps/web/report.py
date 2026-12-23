"""Totals a finished run. Over and under are never netted."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from apps.audits.models import AuditRun
from apps.findings.models import Finding
from engine.money import ZERO


@dataclass(frozen=True)
class FindingRow:
    loan_id: str
    label: str
    finding: Finding


@dataclass(frozen=True)
class Report:
    as_of: date
    tolerance: Decimal
    loans_checked: int
    loans_with_errors: int
    overcharged: Decimal
    undercharged: Decimal
    rows: tuple[FindingRow, ...]  # largest difference first


def build_report(run: AuditRun) -> Report:
    findings = Finding.objects.filter(result__run=run).select_related("result__loan")
    rows = [FindingRow(f.result.loan.loan_ref, f.get_code_display(), f) for f in findings]
    rows.sort(key=lambda r: (-abs(r.finding.difference), r.loan_id, r.finding.installment_no))
    # Allocation differences move money between buckets; they are not extra or missing charges.
    differences = [r.finding.difference for r in rows if not r.finding.payment_ref]
    return Report(
        as_of=run.as_of,
        tolerance=run.tolerance,
        loans_checked=run.done_loans,
        loans_with_errors=len({r.loan_id for r in rows}),
        overcharged=sum((d for d in differences if d > 0), ZERO),
        undercharged=sum((-d for d in differences if d < 0), ZERO),
        rows=tuple(rows),
    )
