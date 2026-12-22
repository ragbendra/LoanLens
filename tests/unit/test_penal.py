from datetime import date
from decimal import Decimal

from engine.penal import penalty_amount, penalty_segment
from engine.types import PenaltySegment


def test_segment_starts_the_day_after_grace() -> None:
    segment = penalty_segment(
        date(2026, 1, 5), 3, Decimal("10"), date(2026, 1, 5), date(2026, 1, 11)
    )

    assert segment == PenaltySegment(date(2026, 1, 9), date(2026, 1, 10), Decimal("10"))
    assert segment.days == 2


def test_no_segment_inside_grace_or_with_nothing_unpaid() -> None:
    due = date(2026, 1, 5)

    assert penalty_segment(due, 3, Decimal("10"), due, date(2026, 1, 9)) is None
    assert penalty_segment(due, 3, Decimal("0"), due, date(2026, 2, 1)) is None


def test_total_is_rounded_once_not_per_segment() -> None:
    # Each day is worth 0.005. Rounding each would give 0.02 instead of 0.01.
    day = date(2026, 1, 9)
    segments = [PenaltySegment(day, day, Decimal("5.00"))] * 2

    assert penalty_amount(segments, Decimal("36.5")) == Decimal("0.01")


def test_leap_day_still_divides_by_365() -> None:
    segment = PenaltySegment(date(2028, 2, 28), date(2028, 3, 1), Decimal("1000"))

    assert segment.days == 3
    assert penalty_amount([segment], Decimal("36.5")) == Decimal("3.00")
