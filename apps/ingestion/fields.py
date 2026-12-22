"""Turns one CSV cell into a typed value, or says why it cannot."""

import re
from datetime import date
from decimal import Decimal
from enum import StrEnum

# Twelve whole digits is far above any real loan and keeps Decimal arithmetic exact.
_AMOUNT = re.compile(r"\d{1,12}(\.\d{1,2})?")
_RATE = re.compile(r"\d{1,3}(\.\d{1,4})?")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class FieldError(ValueError):
    pass


def text(value: str) -> str:
    if not value:
        raise FieldError("is required")
    return value


def identifier(value: str) -> str:
    if len(text(value)) > 40:
        raise FieldError("must be at most 40 characters")
    return value


def amount(value: str) -> Decimal:
    text(value)
    if value.startswith("-"):
        raise FieldError("must be greater than 0")
    if not _AMOUNT.fullmatch(value):
        raise FieldError("must be a number with at most 2 decimals and no thousands separators")
    parsed = Decimal(value)
    if parsed <= 0:
        raise FieldError("must be greater than 0")
    return parsed


def rate(value: str) -> Decimal:
    if not _RATE.fullmatch(text(value)) or Decimal(value) > 100:
        raise FieldError("must be a percent from 0 to 100")
    return Decimal(value)


def whole_number(value: str, low: int, high: int) -> int:
    if not (text(value).isascii() and value.isdigit() and len(value) <= 6):
        raise FieldError("must be a whole number")
    if not low <= int(value) <= high:
        raise FieldError(f"must be from {low} to {high}")
    return int(value)


def iso_date(value: str) -> date:
    if _DATE.fullmatch(text(value)):
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            pass
        else:
            if 1900 <= parsed.year <= 2200:
                return parsed
    raise FieldError("must be a real date written as YYYY-MM-DD")


def choice[E: StrEnum](value: str, options: type[E]) -> E:
    text(value)
    try:
        return options(value)
    except ValueError:
        raise FieldError(f"must be one of {', '.join(options)}") from None
