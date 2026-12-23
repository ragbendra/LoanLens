"""Reproduces a penalty whose base wrongly included charges.

Lenders can get this wrong in several ways, so each is tried: unpaid bounce fees in
the base, unpaid penalty of other installments in the base, and either of those with
the penalty also compounding on itself.
"""

from datetime import date, timedelta
from decimal import Context as DecimalContext
from decimal import Decimal, localcontext

from engine.classifiers.base import REPRODUCED
from engine.explain import format_inr
from engine.money import ZERO, round_money
from engine.types import Component, Context, Difference, FindingCode, Ledger, Severity


class PenalOnPenal:
    code = FindingCode.PENAL_ON_PENAL
    minimum_severity = Severity.MEDIUM

    def matches(self, diff: Difference, context: Context) -> bool:
        if diff.component is not Component.PENAL or diff.payment_ref or diff.amount <= 0:
            return False
        if context.penalty is None or not context.penalty.segments:
            return False
        return any(
            abs(amount - diff.actual) <= REPRODUCED and abs(amount - diff.expected) > REPRODUCED
            for amount in _variants(context, diff.installment.number)
        )

    def explain(self, diff: Difference, context: Context) -> str:
        return (
            f"Penalty on installment {diff.installment.number} was charged on a base that "
            f"includes other charges. On unpaid principal and interest only it is "
            f"{format_inr(diff.expected)}, billed {format_inr(diff.actual)}."
        )


def _variants(context: Context, number: int) -> list[Decimal]:
    assert context.penalty
    days: list[tuple[date, Decimal]] = [
        (segment.first_day + timedelta(days=offset), segment.unpaid)
        for segment in context.penalty.segments
        for offset in range(segment.days)
    ]
    results = []
    for fees, other_penalty, compound in (
        (True, False, False),
        (False, True, False),
        (True, True, False),
        (False, False, True),
        (True, False, True),
        (False, True, True),
        (True, True, True),
    ):
        with localcontext(DecimalContext(prec=28)):
            accrued = ZERO
            for day, unpaid in days:
                base = unpaid
                if fees:
                    base += _fees_owed(context.ledger, day)
                if other_penalty:
                    base += _other_penalty_owed(context, number, day)
                if compound:
                    base += accrued
                accrued += base * context.rules.penal_rate / 36500
            results.append(round_money(accrued))
    return results


def _paid(ledger: Ledger, component: Component, day: date, skip: int | None = None) -> Decimal:
    return sum(
        (
            a.amount
            for a in ledger.allocations
            if a.component is component and a.applied_on <= day and a.installment_no != skip
        ),
        ZERO,
    )


def _fees_owed(ledger: Ledger, day: date) -> Decimal:
    raised = sum((f.amount for f in ledger.fees if f.raised_on <= day), ZERO)
    return max(raised - _paid(ledger, Component.FEE, day), ZERO)


def _other_penalty_owed(context: Context, number: int, day: date) -> Decimal:
    accrued = ZERO
    for penalty in context.ledger.penalties:
        if penalty.installment_no == number:
            continue
        unpaid_days = sum(
            (
                s.unpaid * max((min(s.last_day, day) - s.first_day).days + 1, 0)
                for s in penalty.segments
            ),
            ZERO,
        )
        accrued += round_money(unpaid_days * context.rules.penal_rate / 36500)
    return max(accrued - _paid(context.ledger, Component.PENAL, day, skip=number), ZERO)
