"""Money invariants from PRD 15.2, checked on random loans and payments."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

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

START = date(2026, 1, 5)
AS_OF = date(2028, 6, 30)
RULES = ProductRules(penal_rate=Decimal("24"), grace_days=3)
all_rules = st.builds(
    ProductRules,
    st.just(Decimal("24")),
    st.just(3),
    st.sampled_from([Decimal("0"), Decimal("500.00")]),
    st.sampled_from(AllocationOrder),
)


def money(low: str, high: str) -> st.SearchStrategy[Decimal]:
    return st.decimals(min_value=Decimal(low), max_value=Decimal(high), places=2)


loans = st.builds(
    LoanTerms, money("100", "500000"), money("0", "60"), st.integers(1, 24), st.just(START)
)
dates = st.integers(-30, 900).map(lambda offset: START + timedelta(days=offset))
payment_lists = st.lists(
    st.tuples(dates, money("0.01", "100000"), st.sampled_from(PaymentStatus)), max_size=12
).map(
    lambda rows: [
        Payment(f"P{i:02}", on, amount, status) for i, (on, amount, status) in enumerate(rows)
    ]
)


@settings(deadline=None)
@given(loans, payment_lists, all_rules)
def test_money_is_conserved_and_nothing_is_overpaid(
    terms: LoanTerms, payments: list[Payment], rules: ProductRules
) -> None:
    schedule = build_schedule(terms)
    ledger = allocate(schedule, payments, rules, AS_OF)

    allocated = sum((a.amount for a in ledger.allocations), Decimal(0))
    received = sum(
        (p.amount for p in payments if p.value_date <= AS_OF and p.status is PaymentStatus.SUCCESS),
        Decimal(0),
    )
    assert allocated + ledger.advance == received

    paid: defaultdict[tuple[int, Component], Decimal] = defaultdict(Decimal)
    for a in ledger.allocations:
        paid[a.installment_no, a.component] += a.amount
    for item, penalty in zip(schedule.installments, ledger.penalties, strict=False):
        assert paid[item.number, Component.INTEREST] <= item.interest
        assert paid[item.number, Component.PRINCIPAL] <= item.principal
        assert paid[item.number, Component.PENAL] <= penalty.amount
    for item in schedule.installments:
        raised = sum((f.amount for f in ledger.fees if f.installment_no == item.number), Decimal(0))
        assert paid[item.number, Component.FEE] <= raised


@settings(deadline=None)
@given(loans, payment_lists, st.randoms())
def test_row_order_changes_nothing(terms: LoanTerms, payments: list[Payment], random) -> None:
    schedule = build_schedule(terms)
    shuffled = random.sample(payments, len(payments))

    assert allocate(schedule, shuffled, RULES, AS_OF) == allocate(schedule, payments, RULES, AS_OF)


@settings(deadline=None)
@given(loans, st.integers(0, 200), st.integers(0, 200))
def test_paying_later_never_lowers_the_penalty(terms: LoanTerms, first: int, second: int) -> None:
    schedule = build_schedule(terms)
    installment = schedule.installments[0]

    def penalty(offset: int) -> Decimal:
        payment = Payment("P1", START + timedelta(days=offset), installment.amount)
        return allocate(schedule, [payment], RULES, AS_OF).penalties[0].amount

    early, late = sorted((first, second))
    assert penalty(early) <= penalty(late)
    if late <= RULES.grace_days:
        assert penalty(late) == 0
