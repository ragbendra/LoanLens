from engine.explain import format_inr
from engine.types import Context, Difference, FindingCode, Severity


class Unexplained:
    code = FindingCode.UNEXPLAINED
    minimum_severity = Severity.LOW

    def matches(self, diff: Difference, context: Context) -> bool:
        return True

    def explain(self, diff: Difference, context: Context) -> str:
        return (
            f"{diff.component.label} on installment {diff.installment.number} differs and no "
            f"known cause fits. Expected {format_inr(diff.expected)}, billed "
            f"{format_inr(diff.actual)}."
        )
