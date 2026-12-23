"""Six more cases with the arithmetic written out (PRD 15.1).

Check each in a spreadsheet before relying on it. Never change an expected number
to make a test pass.
"""

from datetime import date
from decimal import Decimal

from engine.allocation import allocate
from engine.schedule import build_schedule
from engine.types import (
    AllocationOrder,
    Component,
    LoanTerms,
    Payment,
    PaymentStatus,
    ProductRules,
)

D = Decimal


def test_g5_zero_rate_schedule() -> None:
    # 1000.00 / 3 = 333.333..., so EMI 333.33 and the last installment takes 333.34.
    schedule = build_schedule(LoanTerms(D("1000.00"), D("0"), 3, date(2026, 2, 5)))

    assert [i.amount for i in schedule.installments] == [D("333.33"), D("333.33"), D("333.34")]


def test_g6_two_month_loan_at_12_percent() -> None:
    # r = 0.01. EMI = 1000 x 0.01 x 1.0201 / 0.0201 = 507.51.
    # Month 1: interest 10.00, principal 497.51, closing 502.49.
    # Month 2: interest 502.49 x 0.01 = 5.02, principal 502.49.
    one, two = build_schedule(LoanTerms(D("1000.00"), D("12"), 2, date(2026, 2, 5))).installments

    assert (one.interest, one.principal) == (D("10.00"), D("497.51"))
    assert (two.interest, two.principal) == (D("5.02"), D("502.49"))


def test_g7_part_payment_splits_the_penalty_into_two_runs() -> None:
    # 1000.00 due 5 Feb, grace 3, 36.5% a year = 0.001 a day.
    # 9 and 10 Feb on 1000.00 = 2.00; 11 to 15 Feb on 600.00 = 3.00.
    schedule = build_schedule(LoanTerms(D("1000.00"), D("0"), 1, date(2026, 2, 5)))
    rules = ProductRules(D("36.5"), 3)

    ledger = allocate(
        schedule, [Payment("P1", date(2026, 2, 11), D("400.00"))], rules, date(2026, 2, 15)
    )

    assert ledger.penalties[0].amount == D("5.00")


def test_g8_penalty_uses_365_days_in_a_leap_year() -> None:
    # 2028 is a leap year. 10000.00 x 36.5% / 365 = 10.00 a day; 9 to 29 Feb = 21 days.
    schedule = build_schedule(LoanTerms(D("10000.00"), D("0"), 1, date(2028, 2, 5)))

    ledger = allocate(schedule, [], ProductRules(D("36.5"), 3), date(2028, 2, 29))

    assert ledger.penalties[0].amount == D("210.00")


def test_g9_bounce_fee_is_paid_after_dues() -> None:
    # Bounce on 5 Feb raises 500.00. Payment of 1400.00 on 7 Feb: 1000.00 dues, then 400.00 fee.
    schedule = build_schedule(LoanTerms(D("1000.00"), D("0"), 1, date(2026, 2, 5)))
    rules = ProductRules(D("24"), 3, bounce_fee=D("500.00"))
    payments = [
        Payment("B1", date(2026, 2, 5), D("1000.00"), PaymentStatus.BOUNCED),
        Payment("P1", date(2026, 2, 7), D("1400.00")),
    ]

    ledger = allocate(schedule, payments, rules, date(2026, 3, 1))

    assert [(f.installment_no, f.amount) for f in ledger.fees] == [(1, D("500.00"))]
    assert [(a.component, a.amount) for a in ledger.allocations] == [
        (Component.PRINCIPAL, D("1000.00")),
        (Component.FEE, D("400.00")),
    ]


def test_g10_charges_first_pays_penalty_and_fee_before_dues() -> None:
    # 1000.00 due 5 Feb at 36.5% = 1.00 a day; 9 to 18 Feb = 10 days = 10.00 payable on 19 Feb.
    schedule = build_schedule(LoanTerms(D("1000.00"), D("0"), 1, date(2026, 2, 5)))
    rules = ProductRules(D("36.5"), 3, D("500.00"), allocation_order=AllocationOrder.CHARGES_FIRST)
    payments = [
        Payment("B1", date(2026, 2, 5), D("1000.00"), PaymentStatus.BOUNCED),
        Payment("P1", date(2026, 2, 19), D("800.00")),
    ]

    ledger = allocate(schedule, payments, rules, date(2026, 2, 19))

    assert [(a.component, a.amount) for a in ledger.allocations] == [
        (Component.PENAL, D("10.00")),
        (Component.FEE, D("500.00")),
        (Component.PRINCIPAL, D("290.00")),
    ]
