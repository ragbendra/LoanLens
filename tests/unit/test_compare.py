"""One installment of 1000.00 at 12% (10.00 interest); penalty at 36.5% is about 1.01 a day."""

from datetime import date
from decimal import Decimal

import pytest

from engine.compare import LoanAudit, audit_loan, severity_of
from engine.types import (
    FindingCode,
    LoanTerms,
    Payment,
    Posting,
    PostingType,
    ProductRules,
    Severity,
)

TERMS = LoanTerms(Decimal("1000.00"), Decimal("12"), 1, date(2026, 1, 5))
RULES = ProductRules(Decimal("36.5"), 3)


def jan(day: int) -> date:
    return date(2026, 1, day)


def interest(amount: str = "10.00", ref: str = "I1") -> Posting:
    return Posting(ref, jan(5), PostingType.INTEREST_CHARGE, Decimal(amount), 1)


def penalty(amount: str, ref: str = "N1", on: date = date(2026, 1, 15)) -> Posting:
    return Posting(ref, on, PostingType.PENAL_CHARGE, Decimal(amount), 1)


def audit(
    *postings: Posting, paid_on: date | None = date(2026, 1, 5), tolerance: str = "1.00"
) -> LoanAudit:
    payments = [Payment("P1", paid_on, Decimal("1010.00"))] if paid_on else []
    return audit_loan(TERMS, RULES, payments, postings, date(2026, 1, 15), Decimal(tolerance))


def codes(result: LoanAudit) -> list[FindingCode]:
    return [f.code for f in result.findings]


def test_correct_postings_give_no_findings() -> None:
    assert audit(interest()).findings == ()


def test_overcharged_interest() -> None:
    (finding,) = audit(interest("70.00")).findings

    assert finding.code is FindingCode.INTEREST_MISMATCH
    assert (finding.difference, finding.severity) == (Decimal("60.00"), Severity.MEDIUM)
    assert "₹1,000.00" in finding.explanation


def test_interest_never_billed() -> None:
    (finding,) = audit().findings

    assert finding.code is FindingCode.MISSING_CHARGE
    assert finding.difference == Decimal("-10.00")
    assert finding.explanation.startswith("Interest on installment 1 is short.")


def test_penalty_billed_although_paid_within_grace() -> None:
    (finding,) = audit(interest(), penalty("35.00"), paid_on=jan(7)).findings

    assert finding.code is FindingCode.PENAL_IN_GRACE
    assert finding.explanation == (
        "Penalty billed during the grace period. Installment 1 was due 5 Jan 2026 and "
        "paid 7 Jan 2026. Grace is 3 days, so expected penalty is ₹0.00. Billed ₹35.00."
    )


def test_penalty_billed_while_still_inside_grace() -> None:
    result = audit_loan(TERMS, RULES, [], [interest(), penalty("35.00", on=jan(7))], jan(7))

    assert codes(result) == [FindingCode.PENAL_IN_GRACE]
    assert "is still within grace" in result.findings[0].explanation


def test_wrong_and_missing_late_penalty() -> None:
    # Paid 15 Jan: days 9 to 14 count, so 1010.00 x 6 x 36.5% / 365 = 6.06.
    over = audit(interest(), penalty("20.00"), paid_on=jan(15))
    short = audit(interest(), paid_on=jan(15))

    assert codes(over) == [FindingCode.PENAL_MISMATCH]
    assert "6 days count" in over.findings[0].explanation
    assert codes(short) == [FindingCode.MISSING_CHARGE]
    assert short.findings[0].explanation.startswith("Penalty on installment 1 is short.")


@pytest.mark.parametrize(("billed", "found"), [("11.00", False), ("11.01", True)])
def test_a_difference_equal_to_the_tolerance_is_not_a_finding(billed: str, found: bool) -> None:
    assert bool(audit(interest(billed)).findings) is found


def test_split_postings_are_added_up() -> None:
    assert audit(interest("4.00", "I1"), interest("6.00", "I2")).findings == ()


def test_reversed_posting_and_its_reversal_drop_out() -> None:
    reversal = Posting(
        "R1", date(2026, 2, 1), PostingType.REVERSAL, Decimal("35.00"), reverses_ref="N1"
    )

    assert audit(interest(), penalty("35.00"), reversal).findings == ()


def test_penalty_billed_after_as_of_is_ignored() -> None:
    assert audit(interest(), penalty("35.00", on=jan(16))).findings == ()


def test_installments_not_yet_due_are_not_compared() -> None:
    assert audit_loan(TERMS, RULES, [], [interest("999.00")], jan(4)).findings == ()


@pytest.mark.parametrize(
    ("difference", "severity"),
    [("49.99", "LOW"), ("50", "MEDIUM"), ("-499.99", "MEDIUM"), ("-500", "HIGH")],
)
def test_severity_uses_the_size_of_the_difference(difference: str, severity: str) -> None:
    assert severity_of(Decimal(difference)) == Severity(severity)


def test_negative_tolerance_is_rejected() -> None:
    with pytest.raises(ValueError):
        audit(interest(), tolerance="-0.01")


@pytest.mark.parametrize(
    ("kind", "amount", "number"),
    [
        (PostingType.INTEREST_CHARGE, "0", 1),
        (PostingType.INTEREST_CHARGE, "1.001", 1),
        (PostingType.INTEREST_CHARGE, "1", None),
        (PostingType.REVERSAL, "1", None),
    ],
)
def test_bad_postings_are_rejected(kind: PostingType, amount: str, number: int | None) -> None:
    with pytest.raises(ValueError):
        Posting("X", jan(5), kind, Decimal(amount), number)
