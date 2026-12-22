"""Validation errors, each pointing at a file, row and column. Values are never echoed."""

from dataclasses import dataclass

MAX_ERRORS = 100


@dataclass(frozen=True)
class RowError:
    file: str
    row: int | None  # line number as a spreadsheet shows it; the header is row 1
    column: str | None
    reason: str


class ErrorList:
    def __init__(self) -> None:
        self.items: list[RowError] = []
        self.total = 0

    def add(
        self, file: str, reason: str, row: int | None = None, column: str | None = None
    ) -> None:
        self.total += 1
        if len(self.items) < MAX_ERRORS:
            self.items.append(RowError(file, row, column, reason))
