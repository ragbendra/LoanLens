from engine.explain import format_inr
from engine.types import Component, Context, Difference, FindingCode, Severity


class InterestMismatch:
    """Over-billed interest that no single rate explains. Short interest is a missing charge."""

    code = FindingCode.INTEREST_MISMATCH
    minimum_severity = Severity.LOW

    def matches(self, diff: Difference, context: Context) -> bool:
        return diff.component is Component.INTEREST and diff.payment_ref is None and diff.amount > 0

    def explain(self, diff: Difference, context: Context) -> str:
        return (
            f"Interest on installment {diff.installment.number} does not match the schedule. "
            f"Expected {format_inr(diff.expected)} on an opening balance of "
            f"{format_inr(diff.installment.opening_balance)}, billed {format_inr(diff.actual)}."
        )
