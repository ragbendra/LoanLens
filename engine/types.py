"""Plain dataclasses passed into and out of the engine."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from engine.money import round_money


@dataclass(frozen=True)
class LoanTerms:
    principal: Decimal
    annual_rate: Decimal  # percent, for example Decimal("24")
    tenure_months: int
    first_due_date: date

    def __post_init__(self) -> None:
        if self.principal <= 0 or self.principal != round_money(self.principal):
            raise ValueError("principal must be positive with at most 2 decimals")
        if not 0 <= self.annual_rate <= 100:
            raise ValueError("annual_rate must be between 0 and 100")
        if not 1 <= self.tenure_months <= 360:
            raise ValueError("tenure_months must be between 1 and 360")
        if self.first_due_date.day > 28:
            raise ValueError("first_due_date must fall on day 1 to 28")


@dataclass(frozen=True)
class Installment:
    number: int
    due_date: date
    opening_balance: Decimal
    principal: Decimal
    interest: Decimal
    closing_balance: Decimal

    @property
    def amount(self) -> Decimal:
        """Total due. The last one can differ from the EMI by a few paise."""
        return self.principal + self.interest


@dataclass(frozen=True)
class Schedule:
    emi: Decimal
    installments: tuple[Installment, ...]
