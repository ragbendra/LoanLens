"""Applies payments to dues and charges (PRD 6.4, 6.5) and tracks the late penalty."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from engine.money import ZERO
from engine.penal import penalty_amount, penalty_segment
from engine.types import (
    Allocation,
    AllocationOrder,
    Component,
    Fee,
    Installment,
    Ledger,
    Payment,
    PaymentStatus,
    Penalty,
    PenaltySegment,
    ProductRules,
    Schedule,
)

# payment_ref to (installment, component, amount): what another system says it did with a payment.
Forced = Mapping[str, Iterable[tuple[int, Component, Decimal]]]


@dataclass
class _Due:
    installment: Installment
    interest_left: Decimal
    principal_left: Decimal
    penalty_paid: Decimal = ZERO
    segments: list[PenaltySegment] = field(default_factory=list)


@dataclass
class _Fee:
    fee: Fee
    left: Decimal


@dataclass
class _Money:
    payment_ref: str
    left: Decimal
    pending: list[tuple[int, Component, Decimal]]  # forced lines still waiting to apply


def allocate(
    schedule: Schedule,
    payments: Iterable[Payment],
    rules: ProductRules,
    as_of: date,
    forced: Forced | None = None,
) -> Ledger:
    """Walks forward through due dates and payment dates; balances only change on those days.

    `forced` replays payments the way the lender applied them, which is how knock-on
    differences are told apart from new mistakes (PRD 7.3).
    """
    installments = [i for i in schedule.installments if i.due_date <= as_of]
    seen = sorted(
        (p for p in payments if p.value_date <= as_of), key=lambda p: (p.value_date, p.ref)
    )
    event_days = sorted({i.due_date for i in installments} | {p.value_date for p in seen})

    dues: list[_Due] = []
    fees: list[_Fee] = []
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
                _apply(money, dues, fees, rules, day, allocations)

        for payment in (p for p in seen if p.value_date == day):
            if payment.status is PaymentStatus.BOUNCED:
                # A bounce moves no money; it only raises a fee.
                if rules.bounce_fee > 0:
                    number = _fee_installment(schedule, dues, day)
                    fee = Fee(payment.ref, day, number, rules.bounce_fee)
                    fees.append(_Fee(fee, fee.amount))
                continue
            lines = list(forced.get(payment.ref, ())) if forced else []
            money = _Money(payment.ref, payment.amount, lines)
            _apply(money, dues, fees, rules, day, allocations)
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
        fees=tuple(f.fee for f in fees),
    )


def _fee_installment(schedule: Schedule, dues: list[_Due], day: date) -> int:
    """Oldest unpaid installment already due, else the next one to fall due (PRD 6.4)."""
    for due in dues:
        if due.interest_left + due.principal_left > 0:
            return due.installment.number
    upcoming = (i.number for i in schedule.installments if i.due_date > day)
    return next(upcoming, schedule.installments[-1].number)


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
    money: _Money,
    dues: list[_Due],
    fees: list[_Fee],
    rules: ProductRules,
    day: date,
    out: list[Allocation],
) -> None:
    _apply_forced(money, dues, fees, day, out)
    if money.pending:
        return  # the rest is held for the installments the forced lines name

    def take(owed: Decimal, number: int, component: Component) -> Decimal:
        amount = min(owed, money.left)
        if amount > 0:
            money.left -= amount
            out.append(Allocation(money.payment_ref, day, number, component, amount))
        return max(amount, ZERO)

    def pay_dues() -> None:
        for due in dues:
            number = due.installment.number
            due.interest_left -= take(due.interest_left, number, Component.INTEREST)
            due.principal_left -= take(due.principal_left, number, Component.PRINCIPAL)

    def pay_charges() -> None:
        for due in dues:
            # Segments stop the day before `day`, which is all that is payable today.
            payable = penalty_amount(due.segments, rules.penal_rate) - due.penalty_paid
            due.penalty_paid += take(payable, due.installment.number, Component.PENAL)
        for item in fees:
            item.left -= take(item.left, item.fee.installment_no, Component.FEE)

    if rules.allocation_order is AllocationOrder.CHARGES_FIRST:
        pay_charges()
        pay_dues()
    else:
        pay_dues()
        pay_charges()


def _apply_forced(
    money: _Money, dues: list[_Due], fees: list[_Fee], day: date, out: list[Allocation]
) -> None:
    """Money leaves even when we think nothing is owed there; only real debt goes down."""
    due_by_number = {due.installment.number: due for due in dues}
    waiting = []
    for number, component, wanted in money.pending:
        due = due_by_number.get(number)
        fee_items = [f for f in fees if f.fee.installment_no == number]
        if due is None and not (component is Component.FEE and fee_items):
            waiting.append((number, component, wanted))
            continue
        amount = min(wanted, money.left)
        if amount <= 0:
            continue
        money.left -= amount
        out.append(Allocation(money.payment_ref, day, number, component, amount))
        if component is Component.FEE:
            for item in fee_items:
                part = min(item.left, amount)
                item.left -= part
                amount -= part
        elif due:
            if component is Component.INTEREST:
                due.interest_left -= min(due.interest_left, amount)
            elif component is Component.PRINCIPAL:
                due.principal_left -= min(due.principal_left, amount)
            else:
                due.penalty_paid += amount
    money.pending = waiting
