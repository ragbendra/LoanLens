"""Golden case G4 (PRD 7.2) at the default tolerance. Never change an expected number."""

from datetime import date
from decimal import Decimal

from engine.compare import audit_loan
from engine.types import LoanTerms, Payment, Posting, PostingType, ProductRules


def test_360_day_penalty_stays_below_the_default_tolerance() -> None:
    terms = LoanTerms(Decimal("120000.00"), Decimal("24"), 12, date(2026, 2, 5))
    rules = ProductRules(Decimal("24"), 3)
    paid = date(2026, 2, 16)
    postings = [
        Posting("I1", date(2026, 2, 5), PostingType.INTEREST_CHARGE, Decimal("2400.00"), 1),
        Posting("N1", paid, PostingType.PENAL_CHARGE, Decimal("52.95"), 1),
    ]

    audit = audit_loan(
        terms, rules, [Payment("P1", paid, Decimal("11347.15"))], postings, date(2026, 3, 1)
    )

    assert audit.ledger.penalties[0].amount == Decimal("52.23")
    assert audit.findings == ()
