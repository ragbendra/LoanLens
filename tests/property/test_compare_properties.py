"""PRD 15.2: postings produced from a correct ledger must give zero findings."""

from datetime import date, timedelta
from decimal import Decimal
from random import Random

from hypothesis import given, settings
from hypothesis import strategies as st

from engine.compare import ALLOCATION_TYPES, audit_loan
from engine.types import (
    AllocationOrder,
    LoanTerms,
    Payment,
    PaymentStatus,
    Posting,
    PostingType,
    ProductRules,
)

START = date(2026, 1, 5)
AS_OF = date(2027, 6, 30)
orders = st.sampled_from(AllocationOrder)

loans = st.builds(
    LoanTerms,
    st.decimals(min_value=Decimal("100"), max_value=Decimal("500000"), places=2),
    st.decimals(min_value=Decimal("0"), max_value=Decimal("60"), places=2),
    st.integers(1, 18),
    st.just(START),
)
payment_lists = st.lists(
    st.tuples(
        st.integers(-10, 500),
        st.decimals(min_value=Decimal("1"), max_value=50000, places=2),
        st.sampled_from(PaymentStatus),
    ),
    max_size=8,
).map(
    lambda rows: [
        Payment(f"P{i}", START + timedelta(days=offset), amount, status)
        for i, (offset, amount, status) in enumerate(rows)
    ]
)


def correct_postings(
    terms: LoanTerms, rules: ProductRules, payments: list[Payment]
) -> list[Posting]:
    audit = audit_loan(terms, rules, payments, [], AS_OF)
    charges = (
        [
            (PostingType.INTEREST_CHARGE, i.number, i.interest, None)
            for i in audit.schedule.installments
            if i.due_date <= AS_OF
        ]
        + [
            (PostingType.PENAL_CHARGE, p.installment_no, p.amount, None)
            for p in audit.ledger.penalties
        ]
        + [(PostingType.BOUNCE_FEE, f.installment_no, f.amount, None) for f in audit.ledger.fees]
    )
    types = {component: kind for kind, component in ALLOCATION_TYPES.items()}
    charges += [
        (types[a.component], a.installment_no, a.amount, a.payment_ref)
        for a in audit.ledger.allocations
    ]
    return [
        Posting(f"X{index}", START, kind, amount, number, payment_ref)
        for index, (kind, number, amount, payment_ref) in enumerate(charges)
        if amount > 0
    ]


@settings(deadline=None)
@given(loans, payment_lists, orders, st.randoms())
def test_correct_postings_are_clean_in_any_order(
    terms: LoanTerms, payments: list[Payment], order: AllocationOrder, random: Random
) -> None:
    rules = ProductRules(Decimal("24"), 3, Decimal("500.00"), order)
    postings = correct_postings(terms, rules, payments)
    shuffled = random.sample(postings, len(postings))

    assert audit_loan(terms, rules, payments, shuffled, AS_OF, Decimal("0")).findings == ()
