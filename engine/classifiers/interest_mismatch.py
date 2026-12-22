from engine.explain import format_inr
from engine.types import Component, Context, Difference, FindingCode


class InterestMismatch:
    code = FindingCode.INTEREST_MISMATCH

    def matches(self, diff: Difference, context: Context) -> bool:
        return diff.component is Component.INTEREST

    def explain(self, diff: Difference, context: Context) -> str:
        return (
            f"Interest on installment {diff.installment.number} does not match the schedule. "
            f"Expected {format_inr(diff.expected)} on an opening balance of "
            f"{format_inr(diff.installment.opening_balance)}, billed {format_inr(diff.actual)}."
        )
