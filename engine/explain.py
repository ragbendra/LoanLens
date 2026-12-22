"""Plain-English wording for money and dates (PRD 12.5). Templates only."""

from datetime import date
from decimal import Decimal

from engine.money import round_money

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def format_inr(amount: Decimal) -> str:
    """Indian digit grouping: 120000 becomes ₹1,20,000.00."""
    sign = "-" if amount < 0 else ""
    whole, paise = f"{round_money(abs(amount)):.2f}".split(".")
    head, groups = whole[:-3], [whole[-3:]]
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return f"{sign}₹{','.join(groups)}.{paise}"


def format_date(day: date) -> str:
    return f"{day.day} {_MONTHS[day.month - 1]} {day.year}"
