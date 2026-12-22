"""Invariants that must hold for any valid loan (PRD 15.2)."""

from datetime import date
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from engine.schedule import build_schedule
from engine.types import LoanTerms

money = st.decimals(min_value=Decimal("0.01"), max_value=Decimal("100000000"), places=2)
rates = st.decimals(min_value=Decimal("0"), max_value=Decimal("100"), places=2)
due_dates = st.dates(min_value=date(2000, 1, 1), max_value=date(2100, 12, 31)).map(
    lambda d: d.replace(day=min(d.day, 28))
)
loans = st.builds(LoanTerms, money, rates, st.integers(1, 360), due_dates)


@settings(deadline=None)
@given(loans)
def test_schedule_repays_exactly_the_principal(terms: LoanTerms) -> None:
    installments = build_schedule(terms).installments

    assert len(installments) == terms.tenure_months
    assert sum(i.principal for i in installments) == terms.principal
    assert installments[-1].closing_balance == 0
    assert all(i.principal >= 0 and i.interest >= 0 for i in installments)
