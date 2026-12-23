"""Audits an accepted upload and totals the result. Over and under are never netted."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from apps.ingestion.book import LoanRecord
from apps.web.products import PRODUCTS
from engine.compare import audit_loan
from engine.money import ZERO
from engine.types import Finding, FindingCode

LABELS = {
    FindingCode.PENAL_IN_GRACE: "Penalty in grace period",
    FindingCode.MISSING_CHARGE: "Missing charge",
    FindingCode.INTEREST_MISMATCH: "Interest mismatch",
    FindingCode.PENAL_MISMATCH: "Penalty mismatch",
}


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


def build_report(loans: Sequence[LoanRecord], as_of: date, tolerance: Decimal) -> Report:
    rows: list[FindingRow] = []
    for loan in loans:
        audit = audit_loan(
            loan.terms,
            PRODUCTS[loan.product_code],
            loan.payments,
            loan.postings,
            as_of,
            tolerance,
        )
        rows += [FindingRow(loan.loan_id, LABELS[f.code], f) for f in audit.findings]

    rows.sort(key=lambda r: (-abs(r.finding.difference), r.loan_id, r.finding.installment_no))
    differences = [r.finding.difference for r in rows]
    return Report(
        as_of=as_of,
        tolerance=tolerance,
        loans_checked=len(loans),
        loans_with_errors=len({r.loan_id for r in rows}),
        overcharged=sum((d for d in differences if d > 0), ZERO),
        undercharged=sum((-d for d in differences if d < 0), ZERO),
        rows=tuple(rows),
    )
