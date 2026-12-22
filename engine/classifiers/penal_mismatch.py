from engine.explain import format_inr
from engine.types import Component, Context, Difference, FindingCode


class PenalMismatch:
    code = FindingCode.PENAL_MISMATCH

    def matches(self, diff: Difference, context: Context) -> bool:
        return diff.component is Component.PENAL

    def explain(self, diff: Difference, context: Context) -> str:
        return (
            f"Penalty on installment {diff.installment.number} does not match. "
            f"{context.counted_penalty_days} days count, giving {format_inr(diff.expected)}. "
            f"Billed {format_inr(diff.actual)}."
        )
