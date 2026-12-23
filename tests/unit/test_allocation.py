"""Small loans with round numbers: at 36.5% a year, 1000.00 unpaid costs 1.00 a day."""

from datetime import date
from decimal import Decimal

import pytest

from engine.allocation import allocate
from engine.schedule import build_schedule
from engine.types import Component, Ledger, LoanTerms, Payment, PaymentStatus, ProductRules

RULES = ProductRules(penal_rate=Decimal("36.5"), grace_days=3)


def jan(day: int) -> date:
    return date(2026, 1, day)


AS_OF = jan(15)


def pay(ref: str, on: date, amount: str, status: PaymentStatus = PaymentStatus.SUCCESS) -> Payment:
    return Payment(ref, on, Decimal(amount), status)


def run(
    *payments: Payment,
    as_of: date = AS_OF,
    principal: str = "3000.00",
    rate: str = "0",
    months: int = 3,
) -> Ledger:
    terms = LoanTerms(Decimal(principal), Decimal(rate), months, jan(5))
    return allocate(build_schedule(terms), payments, RULES, as_of)


def split(ledger: Ledger) -> list[tuple[str, int, Component, Decimal]]:
    return [(a.payment_ref, a.installment_no, a.component, a.amount) for a in ledger.allocations]


def test_interest_is_paid_before_principal() -> None:
    ledger = run(pay("P1", jan(5), "15.00"), principal="1000.00", rate="12", months=1)

    assert split(ledger) == [
        ("P1", 1, Component.INTEREST, Decimal("10.00")),
        ("P1", 1, Component.PRINCIPAL, Decimal("5.00")),
    ]


def test_all_dues_are_paid_oldest_first_before_any_penalty() -> None:
    ledger = run(pay("P1", date(2026, 2, 20), "2001.00"), as_of=date(2026, 2, 20))

    assert split(ledger) == [
        ("P1", 1, Component.PRINCIPAL, Decimal("1000.00")),
        ("P1", 2, Component.PRINCIPAL, Decimal("1000.00")),
        ("P1", 1, Component.PENAL, Decimal("1.00")),
    ]


def test_part_payment_lowers_the_penalty_base_from_its_value_date() -> None:
    ledger = run(pay("P1", jan(11), "400.00"))

    # 2 days on 1000.00, then 5 days on 600.00.
    assert ledger.penalties[0].amount == Decimal("5.00")
    assert [(s.unpaid, s.days) for s in ledger.penalties[0].segments] == [
        (Decimal("1000.00"), 2),
        (Decimal("600.00"), 5),
    ]


def test_only_penalty_up_to_the_previous_day_is_payable() -> None:
    ledger = run(pay("P1", jan(11), "1005.00"))

    assert split(ledger)[-1] == ("P1", 1, Component.PENAL, Decimal("2.00"))
    assert ledger.advance == Decimal("3.00")


@pytest.mark.parametrize(("day", "penalty"), [(8, "0.00"), (9, "0.00"), (10, "1.00")])
def test_a_day_counts_only_if_still_unpaid_when_it_ends(day: int, penalty: str) -> None:
    assert run(pay("P1", jan(day), "1000.00")).penalties[0].amount == Decimal(penalty)


def test_advance_waits_for_the_next_due_date_and_keeps_its_reference() -> None:
    ledger = run(pay("P1", jan(2), "1500.00"), as_of=date(2026, 2, 5))

    assert [(a.applied_on, a.installment_no, a.amount) for a in ledger.allocations] == [
        (jan(5), 1, Decimal("1000.00")),
        (date(2026, 2, 5), 2, Decimal("500.00")),
    ]
    assert {a.payment_ref for a in ledger.allocations} == {"P1"}
    assert ledger.advance == 0


def test_same_day_payments_apply_in_reference_order() -> None:
    ledger = run(pay("B", jan(5), "600.00"), pay("A", jan(5), "600.00"))

    assert [(ref, amount) for ref, _, _, amount in split(ledger)] == [
        ("A", Decimal("600.00")),
        ("B", Decimal("400.00")),
    ]
    assert ledger.advance == Decimal("200.00")


def test_bounced_and_future_payments_move_no_money() -> None:
    ledger = run(pay("P1", jan(5), "1000.00", PaymentStatus.BOUNCED), pay("P2", jan(20), "1000.00"))

    assert ledger.allocations == ()
    assert ledger.advance == 0


def test_nothing_is_charged_before_the_first_due_date() -> None:
    ledger = run(as_of=jan(4))

    assert ledger.penalties == ()


@pytest.mark.parametrize("amount", ["0", "-1", "1.001"])
def test_bad_payment_amounts_are_rejected(amount: str) -> None:
    with pytest.raises(ValueError):
        pay("P1", jan(5), amount)


@pytest.mark.parametrize(("rate", "grace"), [("-1", 0), ("1", -1)])
def test_negative_rules_are_rejected(rate: str, grace: int) -> None:
    with pytest.raises(ValueError):
        ProductRules(Decimal(rate), grace)


def test_bounce_fee_goes_to_the_oldest_unpaid_installment_else_the_next_due() -> None:
    terms = LoanTerms(Decimal("3000.00"), Decimal("0"), 3, jan(5))
    rules = ProductRules(Decimal("0"), 3, bounce_fee=Decimal("10.00"))
    payments = [
        pay("B0", jan(2), "1.00", PaymentStatus.BOUNCED),  # nothing due yet: next is 1
        pay("B1", jan(20), "1.00", PaymentStatus.BOUNCED),  # 1 is unpaid: 1
        pay("P1", jan(21), "1000.00"),
        pay("B2", jan(22), "1.00", PaymentStatus.BOUNCED),  # 1 is paid: next is 2
        pay("B3", date(2026, 4, 1), "1.00", PaymentStatus.BOUNCED),  # 2 and 3 unpaid: 2
    ]

    ledger = allocate(build_schedule(terms), payments, rules, date(2026, 4, 1))

    assert [f.installment_no for f in ledger.fees] == [1, 1, 2, 2]


def test_forced_lines_wait_for_their_installment_and_the_rest_follows_the_order() -> None:
    terms = LoanTerms(Decimal("3000.00"), Decimal("0"), 3, jan(5))
    forced = {"P1": [(2, Component.PRINCIPAL, Decimal("300.00"))]}

    ledger = allocate(
        build_schedule(terms), [pay("P1", jan(5), "1500.00")], RULES, date(2026, 2, 5), forced
    )

    assert [(a.applied_on, a.installment_no, a.amount) for a in ledger.allocations] == [
        (date(2026, 2, 5), 2, Decimal("300.00")),
        (date(2026, 2, 5), 1, Decimal("1000.00")),
        (date(2026, 2, 5), 2, Decimal("200.00")),
    ]


@pytest.mark.parametrize("fee", ["-1", "1.001"])
def test_bad_bounce_fee_is_rejected(fee: str) -> None:
    with pytest.raises(ValueError):
        ProductRules(Decimal("1"), 0, bounce_fee=Decimal(fee))
