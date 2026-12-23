from engine.explain import format_inr
from engine.types import Context, Difference, FindingCode, Severity


class MissingCharge:
    """The lender charged nothing, or less than it should have."""

    code = FindingCode.MISSING_CHARGE
    minimum_severity = Severity.LOW

    def matches(self, diff: Difference, context: Context) -> bool:
        return diff.payment_ref is None and diff.amount < 0

    def explain(self, diff: Difference, context: Context) -> str:
        return (
            f"{diff.component.label} on installment {diff.installment.number} is short. "
            f"Expected {format_inr(diff.expected)}, billed {format_inr(diff.actual)}."
        )
