from datetime import date
from decimal import Decimal

import pytest

from engine.explain import format_date, format_inr


@pytest.mark.parametrize(
    ("amount", "text"),
    [
        ("0", "₹0.00"),
        ("999.5", "₹999.50"),
        ("1000", "₹1,000.00"),
        ("120000", "₹1,20,000.00"),
        ("12345678.90", "₹1,23,45,678.90"),
        ("-1500", "-₹1,500.00"),
    ],
)
def test_money_uses_indian_grouping(amount: str, text: str) -> None:
    assert format_inr(Decimal(amount)) == text


def test_dates_read_the_same_on_any_machine() -> None:
    assert format_date(date(2026, 4, 5)) == "5 Apr 2026"
