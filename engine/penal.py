"""Late penalty (PRD 6.3): charged on unpaid principal and interest, never on charges."""

from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Context, Decimal, localcontext

from engine.money import ZERO, round_money
from engine.types import PenaltySegment


def penalty_segment(
    due_date: date, grace_days: int, unpaid: Decimal, start: date, end: date
) -> PenaltySegment | None:
    """Counted days from `start` up to but not including `end`, with `unpaid` owed throughout."""
    first_day = max(start, due_date + timedelta(days=grace_days + 1))
    if unpaid <= 0 or first_day >= end:
        return None
    return PenaltySegment(first_day, end - timedelta(days=1), unpaid)


def penalty_amount(
    segments: Sequence[PenaltySegment], penal_rate: Decimal, year_days: int = 365
) -> Decimal:
    """Rounded once, on the running total, so part payments cannot drift by paise.

    The product uses a 365-day year, leap years included. Other values exist only so
    that a lender's wrong basis can be reproduced.
    """
    with localcontext(Context(prec=28)):
        unpaid_days = sum((s.unpaid * s.days for s in segments), ZERO)
        return round_money(unpaid_days * penal_rate / (100 * year_days))
