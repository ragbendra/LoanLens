from decimal import Decimal
from typing import Protocol

from engine.types import Context, Difference, FindingCode, Severity


class Classifier(Protocol):
    code: FindingCode
    minimum_severity: Severity

    def matches(self, diff: Difference, context: Context) -> bool: ...

    def explain(self, diff: Difference, context: Context) -> str: ...


# How close a reconstructed lender figure must be to count as "reproduced".
REPRODUCED = Decimal("0.01")
