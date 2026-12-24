"""Ten loans with two mistakes each (PRD 16.3). Both must be reported as separate root causes.

The figures are written out by hand: 120000.00 at 24%, EMI 11347.15, interest 2400.00, 2221.06
and 2038.54 for the first three months.
"""

from datetime import date
from decimal import Decimal

import pytest

from engine.compare import audit_loan
from engine.types import (
    LoanTerms,
    Payment,
    PaymentStatus,
    Posting,
    PostingType,
    ProductRules,
)

TERMS = LoanTerms(Decimal("120000.00"), Decimal("24"), 12, date(2026, 2, 5))
RULES = ProductRules(Decimal("24"), 3, bounce_fee=Decimal("500.00"))
EMI = Decimal("11347.15")
MAR_1, APR_1 = date(2026, 3, 1), date(2026, 4, 1)


def pay(ref: str, on: date, bounced: bool = False) -> Payment:
    status = PaymentStatus.BOUNCED if bounced else PaymentStatus.SUCCESS
    return Payment(ref, on, EMI, status)


def post(ref: str, kind: str, amount: str, number: int = 1, payment: str | None = None) -> Posting:
    on = date(2026, 2, 16) if number == 1 else date(2026, 3, 5)
    return Posting(ref, on, PostingType[kind], Decimal(amount), number, payment)


def interest(amount: str = "2400.00", number: int = 1) -> Posting:
    return post(f"I{number}", "INTEREST_CHARGE", amount, number)


def misapplied(ref: str, number: int, to_interest: str, to_principal: str) -> list[Posting]:
    return [
        post(f"A{number}", "ALLOC_INTEREST", to_interest, number, ref),
        post(f"C{number}", "ALLOC_PRINCIPAL", to_principal, number, ref),
    ]


ON_TIME = [pay("P1", date(2026, 2, 5))]
TWICE = [*ON_TIME, pay("P2", date(2026, 3, 5))]
LATE = [pay("P1", date(2026, 2, 16))]  # penalty 52.23
BOUNCED = [pay("B1", date(2026, 2, 5), bounced=True), pay("P1", date(2026, 2, 16))]
BOUNCED_TWICE = [*BOUNCED, pay("P2", date(2026, 3, 5))]
GRACE_PENALTY = post("N1", "PENAL_CHARGE", "35.00")
PENALTY = post("N1", "PENAL_CHARGE", "52.23")
PENALTY_360 = post("N1", "PENAL_CHARGE", "52.95")
# A wrong rate needs two interest lines to be told apart from a one-off mistake.
WRONG_RATE = [interest("2600.00"), interest("2406.15", 2)]
FEES = [post("F1", "BOUNCE_FEE", "500.00"), post("F2", "BOUNCE_FEE", "500.00")]
TOL, FINE = "1.00", "0.50"

# payments, lender postings, as of, tolerance, the two root causes planted
CASES = {
    "wrong-rate+grace-penalty": (
        TWICE, [*WRONG_RATE, GRACE_PENALTY], APR_1, TOL,
        ["PENAL_IN_GRACE", "RATE_MISMATCH"],
    ),
    "wrong-rate+duplicate-fee": (
        BOUNCED_TWICE, [*WRONG_RATE, PENALTY, *FEES], APR_1, TOL,
        ["DUPLICATE_CHARGE", "RATE_MISMATCH"],
    ),
    "360-day-basis+duplicate-fee": (
        BOUNCED, [interest(), PENALTY_360, *FEES], MAR_1, FINE,
        ["DAY_COUNT_MISMATCH", "DUPLICATE_CHARGE"],
    ),
    "penalty-on-charges+duplicate-fee": (
        BOUNCED, [interest(), post("N1", "PENAL_CHARGE", "54.53"), *FEES], MAR_1, TOL,
        ["DUPLICATE_CHARGE", "PENAL_ON_PENAL"],
    ),
    "360-day-basis+missing-interest": (
        LATE, [PENALTY_360], MAR_1, FINE,
        ["DAY_COUNT_MISMATCH", "MISSING_CHARGE"],
    ),
    "misallocation+grace-penalty": (
        TWICE,
        [interest(), interest("2221.06", 2), GRACE_PENALTY,
         *misapplied("P1", 1, "2400.00", "8947.15"), *misapplied("P2", 2, "2000.00", "9347.15")],
        APR_1, TOL,
        ["MISALLOCATION", "PENAL_IN_GRACE"],
    ),
    "misallocation+wrong-interest": (
        ON_TIME, [interest("2450.00"), *misapplied("P1", 1, "2000.00", "9347.15")], MAR_1, TOL,
        ["INTEREST_MISMATCH", "MISALLOCATION"],
    ),
    "grace-penalty+missing-interest": (
        TWICE, [interest(), GRACE_PENALTY], APR_1, TOL,
        ["MISSING_CHARGE", "PENAL_IN_GRACE"],
    ),
    "wrong-rate+missing-bounce-fee": (
        BOUNCED_TWICE, [*WRONG_RATE, PENALTY], APR_1, TOL,
        ["MISSING_CHARGE", "RATE_MISMATCH"],
    ),
    "two-separate-misallocations": (
        TWICE,
        [interest(), interest("2221.06", 2), *misapplied("P1", 1, "2000.00", "9347.15"),
         *misapplied("P2", 2, "1800.00", "9547.15")],
        APR_1, TOL,
        ["MISALLOCATION", "MISALLOCATION"],
    ),
}  # fmt: skip


@pytest.mark.parametrize(
    ("payments", "postings", "as_of", "tolerance", "expected"), CASES.values(), ids=CASES.keys()
)
def test_both_mistakes_are_reported(
    payments: list[Payment],
    postings: list[Posting],
    as_of: date,
    tolerance: str,
    expected: list[str],
) -> None:
    findings = audit_loan(TERMS, RULES, payments, postings, as_of, Decimal(tolerance)).findings

    assert sorted(f.code.value for f in findings if f.consequence_of is None) == expected
