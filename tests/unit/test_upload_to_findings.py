"""CSV bytes through to findings: a planted error must come out the other end."""

from datetime import date
from decimal import Decimal

from apps.ingestion.book import LOAN_COLUMNS, PAYMENT_COLUMNS, POSTING_COLUMNS, validate_book
from engine.compare import audit_loan
from engine.types import FindingCode, ProductRules


def test_a_planted_penalty_error_is_found() -> None:
    loans = ",".join(LOAN_COLUMNS) + "\nL1,PL-24,120000.00,24,12,2026-01-05,2026-02-05\n"
    payments = ",".join(PAYMENT_COLUMNS) + "\nP1,L1,2026-02-07,11347.15,SUCCESS\n"
    postings = (
        ",".join(POSTING_COLUMNS)
        + "\nX1,L1,2026-02-05,INTEREST_CHARGE,1,2400.00,,"
        + "\nX2,L1,2026-02-07,PENAL_CHARGE,1,35.00,,\n"
    )

    result = validate_book(loans.encode(), payments.encode(), postings.encode(), {"PL-24"})
    (loan,) = result.loans
    audit = audit_loan(
        loan.terms,
        ProductRules(Decimal("24"), 3),
        loan.payments,
        loan.postings,
        date(2026, 3, 1),
    )

    assert [(f.code, f.difference) for f in audit.findings] == [
        (FindingCode.PENAL_IN_GRACE, Decimal("35.00"))
    ]
