"""Applies payments to dues (PRD 6.5, DUES_THEN_CHARGES) and tracks the late penalty."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from engine.money import ZERO
from engine.penal import penalty_amount, penalty_segment
from engine.types import (
    Allocation,
    Component,
    Installment,
    Ledger,
    Payment,
    PaymentStatus,
    Penalty,
    PenaltySegment,
    ProductRules,
    Schedule,
)


@dataclass
class _Due:
    installment: Installment
    interest_left: Decimal
    principal_left: Decimal
    penalty_paid: Decimal = ZERO
    segments: list[PenaltySegment] = field(default_factory=list)


@dataclass
class _Money:
    payment_ref: str
    left: Decimal


def allocate(
    schedule: Schedule, payments: Iterable[Payment], rules: ProductRules, as_of: date
) -> Ledger:
    """Walks forward through due dates and payment dates; balances only change on those days."""
    installments = [i for i in schedule.installments if i.due_date <= as_of]
    received = sorted(
        (p for p in payments if p.status is PaymentStatus.SUCCESS and p.value_date <= as_of),
        key=lambda p: (p.value_date, p.ref),
    )
    event_days = sorted({i.due_date for i in installments} | {p.value_date for p in received})

    dues: list[_Due] = []
    advances: list[_Money] = []
    allocations: list[Allocation] = []
    previous: date | None = None

    for day in event_days:
        if previous:
            _accrue(dues, rules, previous, day)

        fallen_due = [_Due(i, i.interest, i.principal) for i in installments if i.due_date == day]
        if fallen_due:
            dues.extend(fallen_due)
            for money in advances:
                _apply(money, dues, rules, day, allocations)

        for payment in (p for p in received if p.value_date == day):
            money = _Money(payment.ref, payment.amount)
            _apply(money, dues, rules, day, allocations)
            advances.append(money)

        advances = [money for money in advances if money.left > 0]
        previous = day

    if previous:
        _accrue(dues, rules, previous, as_of + timedelta(days=1))

    return Ledger(
        allocations=tuple(allocations),
        penalties=tuple(
            Penalty(
                due.installment.number,
                penalty_amount(due.segments, rules.penal_rate),
                tuple(due.segments),
            )
            for due in dues
        ),
        advance=sum((money.left for money in advances), ZERO),
    )


def _accrue(dues: list[_Due], rules: ProductRules, start: date, end: date) -> None:
    for due in dues:
        segment = penalty_segment(
            due.installment.due_date,
            rules.grace_days,
            due.interest_left + due.principal_left,
            start,
            end,
        )
        if segment:
            due.segments.append(segment)


def _apply(
    money: _Money, dues: list[_Due], rules: ProductRules, day: date, out: list[Allocation]
) -> None:
    """Dues first, oldest first, interest before principal. Then penalties, oldest first."""

    def take(owed: Decimal, due: _Due, component: Component) -> Decimal:
        amount = min(owed, money.left)
        if amount > 0:
            money.left -= amount
            out.append(
                Allocation(money.payment_ref, day, due.installment.number, component, amount)
            )
        return amount

    for due in dues:
        due.interest_left -= take(due.interest_left, due, Component.INTEREST)
        due.principal_left -= take(due.principal_left, due, Component.PRINCIPAL)

    for due in dues:
        # Segments stop the day before `day`, which is all that is payable today.
        payable = penalty_amount(due.segments, rules.penal_rate) - due.penalty_paid
        due.penalty_paid += take(payable, due, Component.PENAL)
