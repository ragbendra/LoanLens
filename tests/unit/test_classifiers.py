"""One planted mistake per classifier, on small loans with round numbers."""

from datetime import date
from decimal import Decimal

from engine.compare import audit_loan
from engine.types import (
    Component,
    Finding,
    FindingCode,
    LoanTerms,
    Payment,
    PaymentStatus,
    Posting,
    PostingType,
    ProductRules,
    Severity,
)

D = Decimal
C = FindingCode
TERMS = LoanTerms(D("120000.00"), D("24"), 12, date(2026, 2, 5))
RULES = ProductRules(D("24"), 3, bounce_fee=D("500.00"))
AS_OF = date(2026, 3, 1)
EMI = D("11347.15")


def post(
    ref: str,
    kind: PostingType,
    amount: str,
    number: int = 1,
    payment: str | None = None,
    on: date = date(2026, 2, 16),
) -> Posting:
    return Posting(ref, on, kind, D(amount), number, payment)


INTEREST = post("I1", PostingType.INTEREST_CHARGE, "2400.00")
LATE = [Payment("P1", date(2026, 2, 16), EMI)]  # 7 counted days, penalty 52.23
BOUNCE = Payment("B1", date(2026, 2, 5), EMI, PaymentStatus.BOUNCED)


def findings(
    *postings: Posting,
    payments: list[Payment] = LATE,
    as_of: date = AS_OF,
    terms: LoanTerms = TERMS,
) -> list[Finding]:
    return list(audit_loan(terms, RULES, payments, postings, as_of).findings)


def penalty(amount: str, ref: str = "N1") -> Posting:
    return post(ref, PostingType.PENAL_CHARGE, amount)


def test_duplicate_fee_is_at_least_medium() -> None:
    fee = post("F1", PostingType.BOUNCE_FEE, "500.00")
    again = post("F2", PostingType.BOUNCE_FEE, "500.00")

    (found,) = findings(
        INTEREST, fee, again, payments=[BOUNCE, Payment("P1", date(2026, 2, 6), EMI)]
    )

    assert (found.code, found.component, found.difference) == (
        C.DUPLICATE_CHARGE,
        Component.FEE,
        D("500.00"),
    )
    assert found.severity is Severity.HIGH


def test_small_duplicate_is_raised_to_medium() -> None:
    (found,) = findings(INTEREST, penalty("52.23", "N1"), penalty("52.23", "N2"), payments=LATE)
    assert found.severity is Severity.MEDIUM

    (tiny,) = findings(
        INTEREST,
        penalty("5.00", "N1"),
        penalty("5.00", "N2"),
        payments=[Payment("P1", date(2026, 2, 5), EMI)],
    )
    assert (tiny.code, tiny.severity) == (C.DUPLICATE_CHARGE, Severity.MEDIUM)


def test_one_wrong_rate_explains_every_interest_line() -> None:
    # 26% on the correct balances: 120000.00 and 111052.85.
    lines = [
        post("I1", PostingType.INTEREST_CHARGE, "2600.00", 1),
        post("I2", PostingType.INTEREST_CHARGE, "2406.15", 2),
    ]
    paid = [Payment("P1", date(2026, 2, 5), EMI), Payment("P2", date(2026, 3, 5), EMI)]

    found = findings(*lines, payments=paid, as_of=date(2026, 3, 6))

    assert [f.code for f in found] == [C.RATE_MISMATCH] * 2
    assert "26% a year" in found[0].explanation


def test_wrong_rate_with_its_own_schedule_is_also_recognised() -> None:
    lines = [
        post("I1", PostingType.INTEREST_CHARGE, "3000.00", 1),
        post("I2", PostingType.INTEREST_CHARGE, "2779.00", 2),
    ]
    from engine.schedule import build_schedule

    other = build_schedule(LoanTerms(D("120000.00"), D("30"), 12, date(2026, 2, 5)))
    lines[1] = post("I2", PostingType.INTEREST_CHARGE, str(other.installments[1].interest), 2)
    paid = [Payment("P1", date(2026, 2, 5), EMI), Payment("P2", date(2026, 3, 5), EMI)]

    found = findings(*lines, payments=paid, as_of=date(2026, 3, 6))

    assert [f.code for f in found] == [C.RATE_MISMATCH] * 2


def test_interest_lines_no_rate_explains() -> None:
    lines = [
        post("I1", PostingType.INTEREST_CHARGE, "2600.00", 1),
        post("I2", PostingType.INTEREST_CHARGE, "9999.00", 2),
    ]
    paid = [Payment("P1", date(2026, 2, 5), EMI), Payment("P2", date(2026, 3, 5), EMI)]

    found = findings(*lines, payments=paid, as_of=date(2026, 3, 6))

    assert [f.code for f in found] == [C.INTEREST_MISMATCH] * 2


def test_penalty_with_the_bounce_fee_in_the_base() -> None:
    # (11347.15 + 500.00) x 7 days x 24% / 365 = 54.53, expected 52.23.
    fee = post("F1", PostingType.BOUNCE_FEE, "500.00")

    (found,) = findings(INTEREST, fee, penalty("54.53"), payments=[BOUNCE, *LATE])

    assert (found.code, found.severity) == (C.PENAL_ON_PENAL, Severity.MEDIUM)


def test_penalty_on_a_360_day_basis_beyond_tolerance() -> None:
    # 20 counted days: 149.22 on 365, 151.30 on 360.
    paid = [Payment("P1", date(2026, 3, 1), EMI)]
    (found,) = findings(INTEREST, penalty("151.30"), payments=paid)

    assert found.code is C.DAY_COUNT_MISMATCH


def test_penalty_with_no_known_cause() -> None:
    (found,) = findings(INTEREST, penalty("99.00"))

    assert found.code is C.PENAL_MISMATCH


def test_money_applied_to_the_wrong_bucket() -> None:
    bounced = [BOUNCE, Payment("P1", date(2026, 2, 6), D("5000.00"))]
    fee = post("F1", PostingType.BOUNCE_FEE, "500.00", on=date(2026, 2, 5))
    # Correct order is interest 2400.00 then principal 2600.00. The lender took the fee first.
    lender = [
        post("A1", PostingType.ALLOC_FEE, "500.00", payment="P1"),
        post("A2", PostingType.ALLOC_INTEREST, "2400.00", payment="P1"),
        post("A3", PostingType.ALLOC_PRINCIPAL, "2100.00", payment="P1"),
    ]

    found = findings(INTEREST, fee, *lender, payments=bounced, as_of=date(2026, 2, 8))

    assert {(f.code, f.component, f.difference) for f in found} == {
        (C.MISALLOCATION, Component.FEE, D("500.00")),
        (C.MISALLOCATION, Component.PRINCIPAL, D("-500.00")),
    }
    assert all(f.payment_ref == "P1" for f in found)


def test_allocations_are_not_compared_when_the_lender_exports_none() -> None:
    assert findings(INTEREST, penalty("52.23")) == []


def test_fee_never_billed_is_missing_and_unexpected_fee_is_unexplained() -> None:
    on_time = [Payment("P1", date(2026, 2, 6), EMI)]

    (missing,) = findings(INTEREST, payments=[BOUNCE, *on_time])
    (extra,) = findings(INTEREST, post("F1", PostingType.BOUNCE_FEE, "500.00"), payments=on_time)

    assert (missing.code, extra.code) == (C.MISSING_CHARGE, C.UNEXPLAINED)


def test_fee_billed_after_as_of_is_ignored() -> None:
    late_fee = post("F1", PostingType.BOUNCE_FEE, "500.00", on=date(2026, 3, 2))

    assert findings(INTEREST, late_fee, penalty("52.23")) == []
