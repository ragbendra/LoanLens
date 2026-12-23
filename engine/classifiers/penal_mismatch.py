from engine.explain import format_inr
from engine.types import Component, Context, Difference, FindingCode, Severity


class PenalMismatch:
    """Over-billed penalty with no known cause. Short penalty is a missing charge."""

    code = FindingCode.PENAL_MISMATCH
    minimum_severity = Severity.LOW

    def matches(self, diff: Difference, context: Context) -> bool:
        return diff.component is Component.PENAL and diff.payment_ref is None and diff.amount > 0

    def explain(self, diff: Difference, context: Context) -> str:
        return (
            f"Penalty on installment {diff.installment.number} does not match. "
            f"{context.counted_penalty_days} days count, giving {format_inr(diff.expected)}. "
            f"Billed {format_inr(diff.actual)}."
        )
