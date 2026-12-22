"""Compares what the lender billed with what it should have billed (PRD 7)."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from engine.allocation import allocate
from engine.classifiers import CLASSIFIERS
from engine.money import ZERO
from engine.schedule import build_schedule
from engine.types import (
    Component,
    Context,
    Difference,
    Finding,
    Ledger,
    LoanTerms,
    Payment,
    Posting,
    PostingType,
    ProductRules,
    Schedule,
    Severity,
)

DEFAULT_TOLERANCE = Decimal("1.00")
CHARGE_TYPES = {
    Component.INTEREST: PostingType.INTEREST_CHARGE,
    Component.PENAL: PostingType.PENAL_CHARGE,
}


@dataclass(frozen=True)
class LoanAudit:
    schedule: Schedule
    ledger: Ledger
    findings: tuple[Finding, ...]


def audit_loan(
    terms: LoanTerms,
    rules: ProductRules,
    payments: Iterable[Payment],
    postings: Sequence[Posting],
    as_of: date,
    tolerance: Decimal = DEFAULT_TOLERANCE,
) -> LoanAudit:
    schedule = build_schedule(terms)
    ledger = allocate(schedule, payments, rules, as_of)
    findings = compare_charges(schedule, ledger, rules, postings, as_of, tolerance)
    return LoanAudit(schedule, ledger, findings)


def live_postings(postings: Sequence[Posting]) -> list[Posting]:
    """Drops reversals and whatever they reverse, whenever the reversal was made."""
    reversed_refs = {p.reverses_ref for p in postings if p.type is PostingType.REVERSAL}
    return [
        p for p in postings if p.type is not PostingType.REVERSAL and p.ref not in reversed_refs
    ]


def compare_charges(
    schedule: Schedule,
    ledger: Ledger,
    rules: ProductRules,
    postings: Sequence[Posting],
    as_of: date,
    tolerance: Decimal = DEFAULT_TOLERANCE,
) -> tuple[Finding, ...]:
    if tolerance < 0:
        raise ValueError("tolerance cannot be negative")

    billed: defaultdict[tuple[int | None, PostingType], Decimal] = defaultdict(lambda: ZERO)
    for posting in live_postings(postings):
        # A penalty billed after as-of covers days this audit does not look at.
        if posting.type is PostingType.PENAL_CHARGE and posting.posting_date > as_of:
            continue
        billed[posting.installment_no, posting.type] += posting.amount

    penalties = {p.installment_no: p for p in ledger.penalties}
    findings = []
    for installment in schedule.installments:
        if installment.due_date > as_of:
            continue
        penalty = penalties[installment.number]
        context = Context(
            grace_days=rules.grace_days,
            counted_penalty_days=sum(s.days for s in penalty.segments),
            paid_on=_paid_on(ledger, installment.number, installment.amount),
        )
        expected = {Component.INTEREST: installment.interest, Component.PENAL: penalty.amount}
        for component, posting_type in CHARGE_TYPES.items():
            diff = Difference(
                installment,
                component,
                expected[component],
                billed[installment.number, posting_type],
            )
            if abs(diff.amount) > tolerance:
                findings.append(_classify(diff, context))
    return tuple(findings)


def _classify(diff: Difference, context: Context) -> Finding:
    classifier = next(c for c in CLASSIFIERS if c.matches(diff, context))
    return Finding(
        code=classifier.code,
        severity=severity_of(diff.amount),
        installment_no=diff.installment.number,
        component=diff.component,
        expected=diff.expected,
        actual=diff.actual,
        difference=diff.amount,
        explanation=classifier.explain(diff, context),
    )


def severity_of(difference: Decimal) -> Severity:
    size = abs(difference)
    if size >= 500:
        return Severity.HIGH
    if size >= 50:
        return Severity.MEDIUM
    return Severity.LOW


def _paid_on(ledger: Ledger, installment_no: int, owed: Decimal) -> date | None:
    dues = [
        a
        for a in ledger.allocations
        if a.installment_no == installment_no and a.component is not Component.PENAL
    ]
    if sum((a.amount for a in dues), ZERO) < owed:
        return None
    return max((a.applied_on for a in dues), default=None)
