from collections import Counter

from engine.explain import format_inr
from engine.types import Context, Difference, FindingCode, Severity


class DuplicateCharge:
    """More live postings of one charge than expected, at least two of them identical."""

    code = FindingCode.DUPLICATE_CHARGE
    minimum_severity = Severity.MEDIUM

    def matches(self, diff: Difference, context: Context) -> bool:
        return (
            diff.payment_ref is None
            and diff.amount > 0
            and len(context.posted) > context.expected_postings
            and max(Counter(context.posted).values(), default=0) > 1
        )

    def explain(self, diff: Difference, context: Context) -> str:
        amount, times = Counter(context.posted).most_common(1)[0]
        return (
            f"{diff.component.label} on installment {diff.installment.number} was posted "
            f"{times} times at {format_inr(amount)}. Expected {format_inr(diff.expected)} in "
            f"total, billed {format_inr(diff.actual)}."
        )
