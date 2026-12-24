"""Plain dataclasses passed into and out of the engine."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from engine.money import ZERO, round_money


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


class PaymentStatus(StrEnum):
    SUCCESS = "SUCCESS"
    BOUNCED = "BOUNCED"


class Component(StrEnum):
    INTEREST = "INTEREST"
    PRINCIPAL = "PRINCIPAL"
    PENAL = "PENAL"
    FEE = "FEE"

    @property
    def label(self) -> str:
        return {"PENAL": "Penalty", "FEE": "Bounce fee"}.get(self.value, self.value.title())


class AllocationOrder(StrEnum):
    DUES_THEN_CHARGES = "DUES_THEN_CHARGES"
    CHARGES_FIRST = "CHARGES_FIRST"


@dataclass(frozen=True)
class ProductRules:
    penal_rate: Decimal  # annual percent
    grace_days: int
    bounce_fee: Decimal = ZERO
    allocation_order: AllocationOrder = AllocationOrder.DUES_THEN_CHARGES

    def __post_init__(self) -> None:
        if self.penal_rate < 0 or self.grace_days < 0:
            raise ValueError("penal_rate and grace_days cannot be negative")
        if self.bounce_fee < 0 or self.bounce_fee != round_money(self.bounce_fee):
            raise ValueError("bounce_fee cannot be negative and has at most 2 decimals")


@dataclass(frozen=True)
class Payment:
    ref: str
    value_date: date
    amount: Decimal
    status: PaymentStatus = PaymentStatus.SUCCESS

    def __post_init__(self) -> None:
        if self.amount <= 0 or self.amount != round_money(self.amount):
            raise ValueError("amount must be positive with at most 2 decimals")


@dataclass(frozen=True)
class Allocation:
    payment_ref: str
    applied_on: date
    installment_no: int
    component: Component
    amount: Decimal


@dataclass(frozen=True)
class PenaltySegment:
    """A run of counted days during which the unpaid amount did not change."""

    first_day: date
    last_day: date
    unpaid: Decimal

    @property
    def days(self) -> int:
        return (self.last_day - self.first_day).days + 1


@dataclass(frozen=True)
class Penalty:
    installment_no: int
    amount: Decimal
    segments: tuple[PenaltySegment, ...]


@dataclass(frozen=True)
class Fee:
    """One bounce fee. `payment_ref` is the bounced payment that caused it."""

    payment_ref: str
    raised_on: date
    installment_no: int
    amount: Decimal


@dataclass(frozen=True)
class Ledger:
    """What should have happened up to the as-of date."""

    allocations: tuple[Allocation, ...]
    penalties: tuple[Penalty, ...]
    advance: Decimal  # money received but not yet due
    fees: tuple[Fee, ...] = ()


class PostingType(StrEnum):
    INTEREST_CHARGE = "INTEREST_CHARGE"
    PENAL_CHARGE = "PENAL_CHARGE"
    BOUNCE_FEE = "BOUNCE_FEE"
    ALLOC_INTEREST = "ALLOC_INTEREST"
    ALLOC_PRINCIPAL = "ALLOC_PRINCIPAL"
    ALLOC_PENAL = "ALLOC_PENAL"
    ALLOC_FEE = "ALLOC_FEE"
    REVERSAL = "REVERSAL"


@dataclass(frozen=True)
class Posting:
    """One line from the lender's system."""

    ref: str
    posting_date: date
    type: PostingType
    amount: Decimal
    installment_no: int | None = None
    payment_ref: str | None = None
    reverses_ref: str | None = None

    def __post_init__(self) -> None:
        if self.amount <= 0 or self.amount != round_money(self.amount):
            raise ValueError("amount must be positive with at most 2 decimals")
        if self.type is PostingType.REVERSAL:
            if not self.reverses_ref:
                raise ValueError("REVERSAL needs reverses_ref")
        elif self.installment_no is None:
            raise ValueError(f"{self.type} needs installment_no")


class FindingCode(StrEnum):
    """Declared in classification order (PRD 7.2)."""

    DUPLICATE_CHARGE = "DUPLICATE_CHARGE"
    RATE_MISMATCH = "RATE_MISMATCH"
    INTEREST_MISMATCH = "INTEREST_MISMATCH"
    PENAL_IN_GRACE = "PENAL_IN_GRACE"
    PENAL_ON_PENAL = "PENAL_ON_PENAL"
    DAY_COUNT_MISMATCH = "DAY_COUNT_MISMATCH"
    PENAL_MISMATCH = "PENAL_MISMATCH"
    MISALLOCATION = "MISALLOCATION"
    MISSING_CHARGE = "MISSING_CHARGE"
    UNEXPLAINED = "UNEXPLAINED"

    @property
    def label(self) -> str:
        return _LABELS[self]


_LABELS = {
    FindingCode.DUPLICATE_CHARGE: "Duplicate charge",
    FindingCode.RATE_MISMATCH: "Wrong interest rate",
    FindingCode.INTEREST_MISMATCH: "Interest mismatch",
    FindingCode.PENAL_IN_GRACE: "Penalty in grace period",
    FindingCode.PENAL_ON_PENAL: "Penalty on charges",
    FindingCode.DAY_COUNT_MISMATCH: "Day-count mismatch",
    FindingCode.PENAL_MISMATCH: "Penalty mismatch",
    FindingCode.MISALLOCATION: "Misallocation",
    FindingCode.MISSING_CHARGE: "Missing charge",
    FindingCode.UNEXPLAINED: "Unexplained",
}


class Severity(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


@dataclass(frozen=True)
class Difference:
    """Expected against billed for one installment and component.

    `payment_ref` is set for allocation differences and None for charge differences.
    """

    installment: Installment
    component: Component
    expected: Decimal
    actual: Decimal
    payment_ref: str | None = None

    @property
    def amount(self) -> Decimal:
        """Positive when the lender charged (or applied) too much."""
        return self.actual - self.expected


@dataclass(frozen=True)
class Context:
    """What a classifier may look at besides the difference itself."""

    terms: LoanTerms
    rules: ProductRules
    schedule: Schedule
    ledger: Ledger
    paid_on: date | None  # when principal and interest of this installment were fully paid
    posted: tuple[Decimal, ...]  # live posting amounts behind `Difference.actual`
    expected_postings: int
    lender_interest: Mapping[int, Decimal]  # installment number to billed interest
    penalty: Penalty | None
    bounced_refs: frozenset[str] = frozenset()

    @property
    def grace_days(self) -> int:
        return self.rules.grace_days

    @property
    def counted_penalty_days(self) -> int:
        return sum(s.days for s in self.penalty.segments) if self.penalty else 0


@dataclass(frozen=True)
class Finding:
    code: FindingCode
    severity: Severity
    installment_no: int
    component: Component
    expected: Decimal
    actual: Decimal
    difference: Decimal
    explanation: str
    payment_ref: str | None = None

    @property
    def key(self) -> str:
        """Stable within one loan: identifies the unit that was compared (PRD 7.1)."""
        return f"{self.payment_ref or ''}/{self.installment_no}/{self.component}"

    consequence_of: int | None = None  # index of the root finding that explains this one
