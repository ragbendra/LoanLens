"""Reads one uploaded file into numbered rows, enforcing the file-level limits (PRD 5)."""

import csv
import io
from collections.abc import Callable
from dataclasses import dataclass

from apps.ingestion.errors import ErrorList
from apps.ingestion.fields import FieldError

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 20_000


@dataclass
class Row:
    file: str
    number: int
    values: dict[str, str]
    errors: ErrorList
    valid: bool = True

    def get[T](self, column: str, parse: Callable[[str], T]) -> T | None:
        """The parsed cell, or None after recording why it was refused."""
        try:
            return parse(self.values[column])
        except FieldError as error:
            self.reject(column, str(error))
            return None

    def reject(self, column: str, reason: str) -> None:
        self.valid = False
        self.errors.add(self.file, reason, self.number, column)


def read_rows(file: str, data: bytes, columns: tuple[str, ...], errors: ErrorList) -> list[Row]:
    if len(data) > MAX_BYTES:
        errors.add(file, "is larger than 2 MB")
        return []
    try:
        content = data.decode("utf-8-sig")  # Excel adds a byte-order mark
    except UnicodeDecodeError:
        errors.add(file, "is not UTF-8 text")
        return []
    if "\x00" in content:
        errors.add(file, "contains null characters")
        return []

    reader = csv.reader(io.StringIO(content, newline=""), strict=True)
    try:
        header = [name.strip() for name in next(reader, [])]
        if not _header_ok(file, header, columns, errors):
            return []
        rows: list[Row] = []
        for cells in reader:
            if not any(cell.strip() for cell in cells):
                continue
            if len(rows) == MAX_ROWS:
                errors.add(file, f"has more than {MAX_ROWS:,} rows")
                return []
            if len(cells) != len(header):
                errors.add(
                    file, f"has {len(cells)} values, expected {len(header)}", reader.line_num
                )
                continue
            values = dict(zip(header, (cell.strip() for cell in cells), strict=True))
            rows.append(Row(file, reader.line_num, values, errors))
    except csv.Error:
        errors.add(file, "is not valid CSV (check the quotes)", reader.line_num)
        return []
    return rows


def _header_ok(file: str, header: list[str], columns: tuple[str, ...], errors: ErrorList) -> bool:
    if not header:
        errors.add(file, "is empty")
        return False
    missing = [name for name in columns if name not in header]
    for name in missing:
        errors.add(file, "column is missing from the header row", 1, name)
    repeated = sorted({name for name in header if header.count(name) > 1})
    for name in repeated:
        errors.add(file, "column appears more than once", 1, name)
    return not missing and not repeated
