from datetime import date
from decimal import ROUND_DOWN, Decimal, localcontext

import pytest

from engine.money import round_money
from engine.schedule import build_schedule
from engine.types import LoanTerms


def terms(
    principal: str = "1000.00", rate: str = "0", months: int = 3, first_due: date = date(2026, 1, 5)
) -> LoanTerms:
    return LoanTerms(Decimal(principal), Decimal(rate), months, first_due)


@pytest.mark.parametrize(("raw", "rounded"), [("2.005", "2.01"), ("2.004", "2.00")])
def test_money_rounds_half_up(raw: str, rounded: str) -> None:
    assert round_money(Decimal(raw)) == Decimal(rounded)


def test_zero_rate_puts_the_leftover_paisa_on_the_last_installment() -> None:
    installments = build_schedule(terms()).installments

    assert [i.principal for i in installments] == [
        Decimal("333.33"),
        Decimal("333.33"),
        Decimal("333.34"),
    ]
    assert all(i.interest == 0 for i in installments)


def test_due_dates_step_by_month_across_a_year_end() -> None:
    installments = build_schedule(terms(first_due=date(2026, 11, 28))).installments

    assert [i.due_date for i in installments] == [
        date(2026, 11, 28),
        date(2026, 12, 28),
        date(2027, 1, 28),
    ]


def test_tiny_loan_never_goes_below_zero() -> None:
    # The EMI rounds up to 0.28, which would repay 100.00 before month 360.
    installments = build_schedule(terms("100.00", months=360)).installments

    assert all(i.principal >= 0 and i.closing_balance >= 0 for i in installments)
    assert installments[-1].closing_balance == 0


def test_callers_decimal_settings_do_not_change_the_result() -> None:
    loan = terms("120000.00", "24", 12)
    expected = build_schedule(loan)

    with localcontext() as context:
        context.prec = 6
        context.rounding = ROUND_DOWN
        assert build_schedule(loan) == expected


@pytest.mark.parametrize(
    "bad",
    [
        {"principal": "0"},
        {"principal": "10.001"},
        {"rate": "-1"},
        {"rate": "101"},
        {"months": 0},
        {"months": 361},
        {"first_due": date(2026, 1, 29)},
    ],
)
def test_invalid_terms_are_rejected(bad: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        terms(**bad)  # type: ignore[arg-type]
