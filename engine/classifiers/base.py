from typing import Protocol

from engine.types import Context, Difference, FindingCode


class Classifier(Protocol):
    code: FindingCode

    def matches(self, diff: Difference, context: Context) -> bool: ...

    def explain(self, diff: Difference, context: Context) -> str: ...
