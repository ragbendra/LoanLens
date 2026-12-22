"""Golden case G1 (PRD 6.2). Never change an expected number to make this pass."""

from datetime import date
from decimal import Decimal

from engine.schedule import build_schedule
from engine.types import LoanTerms

# number, principal, interest, total due, closing balance
G1 = """
1  8947.15 2400.00 11347.15 111052.85
2  9126.09 2221.06 11347.15 101926.76
3  9308.61 2038.54 11347.15 92618.15
4  9494.79 1852.36 11347.15 83123.36
5  9684.68 1662.47 11347.15 73438.68
6  9878.38 1468.77 11347.15 63560.30
7  10075.94 1271.21 11347.15 53484.36
8  10277.46 1069.69 11347.15 43206.90
9  10483.01 864.14 11347.15 32723.89
10 10692.67 654.48 11347.15 22031.22
11 10906.53 440.62 11347.15 11124.69
12 11124.69 222.49 11347.18 0.00
"""


def test_g1_schedule() -> None:
    schedule = build_schedule(LoanTerms(Decimal("120000.00"), Decimal("24"), 12, date(2026, 2, 5)))

    actual = [
        (i.number, i.principal, i.interest, i.amount, i.closing_balance)
        for i in schedule.installments
    ]
    expected = [
        (int(n), *map(Decimal, rest)) for n, *rest in (row.split() for row in G1.split("\n") if row)
    ]

    assert schedule.emi == Decimal("11347.15")
    assert actual == expected
    assert sum(i.interest for i in schedule.installments) == Decimal("16165.83")
