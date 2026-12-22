"""Golden cases G2 and G3 (PRD 6.3). Never change an expected number to make these pass."""

from datetime import date
from decimal import Decimal

import pytest

from engine.allocation import allocate
from engine.schedule import build_schedule
from engine.types import LoanTerms, Payment, ProductRules


@pytest.mark.parametrize(
    ("paid_on", "penalty", "days"),
    [(date(2026, 2, 16), "52.23", 7), (date(2026, 2, 8), "0.00", 0)],
    ids=["G2-after-grace", "G3-within-grace"],
)
def test_penalty_on_the_first_installment(paid_on: date, penalty: str, days: int) -> None:
    schedule = build_schedule(LoanTerms(Decimal("120000.00"), Decimal("24"), 12, date(2026, 2, 5)))
    payment = Payment("P1", paid_on, Decimal("11347.15"))
    rules = ProductRules(penal_rate=Decimal("24"), grace_days=3)

    ledger = allocate(schedule, [payment], rules, as_of=date(2026, 3, 1))

    first = ledger.penalties[0]
    assert first.amount == Decimal(penalty)
    assert sum(segment.days for segment in first.segments) == days
