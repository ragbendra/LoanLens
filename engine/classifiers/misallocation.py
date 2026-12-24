from engine.explain import format_inr
from engine.types import Context, Difference, FindingCode, Severity


class Misallocation:
    code = FindingCode.MISALLOCATION
    minimum_severity = Severity.LOW

    def matches(self, diff: Difference, context: Context) -> bool:
        return diff.payment_ref is not None

    def explain(self, diff: Difference, context: Context) -> str:
        if diff.payment_ref in context.bounced_refs:
            return (
                f"Payment {diff.payment_ref} bounced, so no money arrived, yet the lender applied "
                f"{format_inr(diff.actual)} to {diff.component.label.lower()} of installment "
                f"{diff.installment.number}."
            )
        order = context.rules.allocation_order.value.replace("_", " ").lower()
        return (
            f"Payment {diff.payment_ref} was not applied in the product order ({order}). "
            f"{diff.component.label} of installment {diff.installment.number} should receive "
            f"{format_inr(diff.expected)}, the lender applied {format_inr(diff.actual)}."
        )
