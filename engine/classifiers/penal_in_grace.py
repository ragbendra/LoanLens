from engine.explain import format_date, format_inr
from engine.types import Component, Context, Difference, FindingCode, Severity


class PenalInGrace:
    """A penalty was billed although not a single day counted."""

    code = FindingCode.PENAL_IN_GRACE
    minimum_severity = Severity.LOW

    def matches(self, diff: Difference, context: Context) -> bool:
        return (
            diff.component is Component.PENAL
            and diff.payment_ref is None
            and diff.expected == 0
            and context.counted_penalty_days == 0
        )

    def explain(self, diff: Difference, context: Context) -> str:
        paid = (
            f"paid {format_date(context.paid_on)}" if context.paid_on else "is still within grace"
        )
        return (
            f"Penalty billed during the grace period. Installment {diff.installment.number} "
            f"was due {format_date(diff.installment.due_date)} and {paid}. "
            f"Grace is {context.grace_days} days, so expected penalty is "
            f"{format_inr(diff.expected)}. Billed {format_inr(diff.actual)}."
        )
