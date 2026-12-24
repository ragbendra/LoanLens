"""Tells root causes from their knock-on effects (PRD 7.3).

The lender's mistake is replayed. A difference that disappears once the engine makes
the same mistake was caused by it, and is marked as a consequence.
"""

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal

from engine.allocation import allocate
from engine.classifiers.rate_mismatch import infer_rate
from engine.money import ZERO, round_money
from engine.schedule import build_schedule
from engine.types import (
    Component,
    Finding,
    FindingCode,
    Ledger,
    LoanTerms,
    Payment,
    PaymentStatus,
    Posting,
    PostingType,
    ProductRules,
    Schedule,
)

ALLOCATION_TYPES = {
    PostingType.ALLOC_INTEREST: Component.INTEREST,
    PostingType.ALLOC_PRINCIPAL: Component.PRINCIPAL,
    PostingType.ALLOC_PENAL: Component.PENAL,
    PostingType.ALLOC_FEE: Component.FEE,
}

Recompare = Callable[[Schedule, Ledger], Sequence[Finding]]
_Key = tuple[int, Component, str | None]


def _key(finding: Finding) -> _Key:
    return finding.installment_no, finding.component, finding.payment_ref


def link_consequences(
    terms: LoanTerms,
    rules: ProductRules,
    schedule: Schedule,
    payments: Sequence[Payment],
    live: Sequence[Posting],
    as_of: date,
    findings: Sequence[Finding],
    recompare: Recompare,
) -> tuple[Finding, ...]:
    parents: dict[int, int] = {}
    remaining = list(range(len(findings)))

    def still_found(world: Schedule, ledger: Ledger) -> set[_Key]:
        return {_key(f) for f in recompare(world, ledger)}

    # One wrong rate is one root cause, however many installments it touches.
    rate_lines = [i for i in remaining if findings[i].code is FindingCode.RATE_MISMATCH]
    if rate_lines:
        root = min(rate_lines, key=lambda i: findings[i].installment_no)
        remaining.remove(root)
        worlds = [
            (world, still_found(world, allocate(world, payments, rules, as_of)))
            for world in _lender_schedules(terms, schedule, live, as_of)
        ]
        world, present = min(
            worlds, key=lambda w: sum(_key(findings[i]) in w[1] for i in remaining)
        )
        for i in list(remaining):
            if i in rate_lines or _key(findings[i]) not in present:
                parents[i] = root
                remaining.remove(i)
        schedule = world

    # Then misapplied payments, oldest first, each replayed on top of the earlier ones.
    lines: dict[str, list[tuple[int, Component, Decimal]]] = {}
    for p in live:
        if p.type in ALLOCATION_TYPES and p.payment_ref and p.installment_no is not None:
            lines.setdefault(p.payment_ref, []).append(
                (p.installment_no, ALLOCATION_TYPES[p.type], p.amount)
            )
    by_ref = {p.ref: p for p in payments}
    forced: dict[str, list[tuple[int, Component, Decimal]]] = {}
    while misapplied := [i for i in remaining if findings[i].payment_ref]:
        ref = min(
            (findings[i].payment_ref or "" for i in misapplied),
            key=lambda r: (by_ref[r].value_date, r),
        )
        mine = [i for i in misapplied if findings[i].payment_ref == ref]
        root = max(mine, key=lambda i: abs(findings[i].difference))
        remaining.remove(root)
        forced[ref] = lines.get(ref, [])
        replayed = [_as_the_lender_saw_it(p, forced.get(p.ref)) for p in payments]
        present = still_found(schedule, allocate(schedule, replayed, rules, as_of, forced))
        for i in list(remaining):
            if i in mine or _key(findings[i]) not in present:
                parents[i] = root
                remaining.remove(i)

    return tuple(replace(f, consequence_of=parents.get(i)) for i, f in enumerate(findings))


def _as_the_lender_saw_it(
    payment: Payment, applied: list[tuple[int, Component, Decimal]] | None
) -> Payment:
    """A bounced payment the lender applied is replayed as if the money had arrived."""
    if payment.status is PaymentStatus.BOUNCED and applied:
        total = sum((amount for _, _, amount in applied), ZERO)
        return replace(payment, status=PaymentStatus.SUCCESS, amount=total)
    return payment


def _lender_schedules(
    terms: LoanTerms, schedule: Schedule, live: Sequence[Posting], as_of: date
) -> list[Schedule]:
    """The two ways a lender can carry a wrong rate: rebuilt schedule, or interest only."""
    due = {i.number for i in schedule.installments if i.due_date <= as_of}
    billed: dict[int, Decimal] = {}
    for p in live:
        if p.type is PostingType.INTEREST_CHARGE and p.installment_no in due:
            assert p.installment_no is not None
            billed[p.installment_no] = billed.get(p.installment_no, ZERO) + p.amount
    rate = infer_rate(terms, schedule, billed)
    assert rate is not None  # a RATE_MISMATCH finding exists only when a rate was inferred
    rebuilt = build_schedule(replace(terms, annual_rate=rate))
    interest_only = replace(
        schedule,
        installments=tuple(
            replace(i, interest=round_money(i.opening_balance * rate / 1200))
            for i in schedule.installments
        ),
    )
    return [rebuilt, interest_only]
