"""PRD 15.2: postings produced from a correct ledger must give zero findings."""

from datetime import date, timedelta
from decimal import Decimal
from random import Random

from hypothesis import given, settings
from hypothesis import strategies as st

from engine.compare import audit_loan
from engine.types import LoanTerms, Payment, Posting, PostingType, ProductRules

START = date(2026, 1, 5)
AS_OF = date(2027, 6, 30)
RULES = ProductRules(Decimal("24"), 3)

loans = st.builds(
    LoanTerms,
    st.decimals(min_value=Decimal("100"), max_value=Decimal("500000"), places=2),
    st.decimals(min_value=Decimal("0"), max_value=Decimal("60"), places=2),
    st.integers(1, 18),
    st.just(START),
)
payment_lists = st.lists(
    st.tuples(
        st.integers(-10, 500), st.decimals(min_value=Decimal("1"), max_value=50000, places=2)
    ),
    max_size=8,
).map(
    lambda rows: [
        Payment(f"P{i}", START + timedelta(days=offset), amount)
        for i, (offset, amount) in enumerate(rows)
    ]
)


def correct_postings(terms: LoanTerms, payments: list[Payment]) -> list[Posting]:
    audit = audit_loan(terms, RULES, payments, [], AS_OF)
    charges = [
        (PostingType.INTEREST_CHARGE, i.number, i.interest)
        for i in audit.schedule.installments
        if i.due_date <= AS_OF
    ] + [(PostingType.PENAL_CHARGE, p.installment_no, p.amount) for p in audit.ledger.penalties]
    return [
        Posting(f"{kind}-{number}", AS_OF, kind, amount, number)
        for kind, number, amount in charges
        if amount > 0
    ]


@settings(deadline=None)
@given(loans, payment_lists, st.randoms())
def test_correct_postings_are_clean_in_any_order(
    terms: LoanTerms, payments: list[Payment], random: Random
) -> None:
    postings = correct_postings(terms, payments)
    shuffled = random.sample(postings, len(postings))

    assert audit_loan(terms, RULES, payments, shuffled, AS_OF, Decimal("0")).findings == ()
