from engine.classifiers.base import REPRODUCED
from engine.explain import format_inr
from engine.penal import penalty_amount
from engine.types import Component, Context, Difference, FindingCode, Severity


class DayCountMismatch:
    code = FindingCode.DAY_COUNT_MISMATCH
    minimum_severity = Severity.LOW

    def matches(self, diff: Difference, context: Context) -> bool:
        if diff.component is not Component.PENAL or diff.payment_ref or context.penalty is None:
            return False
        on_360 = penalty_amount(context.penalty.segments, context.rules.penal_rate, 360)
        return on_360 > 0 and abs(on_360 - diff.actual) <= REPRODUCED

    def explain(self, diff: Difference, context: Context) -> str:
        return (
            f"Penalty on installment {diff.installment.number} uses a 360-day year. "
            f"{context.counted_penalty_days} days on a 365-day year give "
            f"{format_inr(diff.expected)}; billed {format_inr(diff.actual)}."
        )
