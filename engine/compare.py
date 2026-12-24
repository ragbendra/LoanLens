"""Compares what the lender billed with what it should have billed (PRD 7)."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from engine.allocation import allocate
from engine.classifiers import CLASSIFIERS
from engine.linking import ALLOCATION_TYPES, link_consequences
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
    PaymentStatus,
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
    Component.FEE: PostingType.BOUNCE_FEE,
}
_SEVERITY_RANK = (Severity.LOW, Severity.MEDIUM, Severity.HIGH)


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
    payments = tuple(payments)
    schedule = build_schedule(terms)
    ledger = allocate(schedule, payments, rules, as_of)

    def recompare(other: Schedule, other_ledger: Ledger) -> tuple[Finding, ...]:
        return compare(terms, rules, other, other_ledger, payments, postings, as_of, tolerance)

    findings = link_consequences(
        terms,
        rules,
        schedule,
        payments,
        live_postings(postings),
        as_of,
        recompare(schedule, ledger),
        recompare,
    )
    return LoanAudit(schedule, ledger, findings)


def live_postings(postings: Sequence[Posting]) -> list[Posting]:
    """Drops reversals and whatever they reverse, whenever the reversal was made."""
    reversed_refs = {p.reverses_ref for p in postings if p.type is PostingType.REVERSAL}
    return [
        p for p in postings if p.type is not PostingType.REVERSAL and p.ref not in reversed_refs
    ]


def compare(
    terms: LoanTerms,
    rules: ProductRules,
    schedule: Schedule,
    ledger: Ledger,
    payments: Sequence[Payment],
    postings: Sequence[Posting],
    as_of: date,
    tolerance: Decimal = DEFAULT_TOLERANCE,
) -> tuple[Finding, ...]:
    """Charges first, then allocations. Only installments due by `as_of` (PRD 6.6)."""
    if tolerance < 0:
        raise ValueError("tolerance cannot be negative")

    live = live_postings(postings)
    due = {i.number: i for i in schedule.installments if i.due_date <= as_of}
    billed: defaultdict[tuple[int | None, PostingType], list[Decimal]] = defaultdict(list)
    for posting in live:
        # A penalty or fee billed after as-of belongs to days this audit does not look at.
        later = posting.posting_date > as_of
        if later and posting.type in (PostingType.PENAL_CHARGE, PostingType.BOUNCE_FEE):
            continue
        billed[posting.installment_no, posting.type].append(posting.amount)

    lender_interest = {
        number: sum(billed[number, PostingType.INTEREST_CHARGE], ZERO)
        for number in due
        if billed.get((number, PostingType.INTEREST_CHARGE))
    }
    penalties = {p.installment_no: p for p in ledger.penalties}
    bounced = frozenset(p.ref for p in payments if p.status is PaymentStatus.BOUNCED)
    # A bounce fee can sit on an installment that is not due yet; it is still checked (PRD 6.4).
    fee_numbers = {f.installment_no for f in ledger.fees} | {
        number for number, kind in billed if kind is PostingType.BOUNCE_FEE and number is not None
    }

    def classify(diff: Difference, posted: tuple[Decimal, ...], expected_count: int) -> Finding:
        number = diff.installment.number
        context = Context(
            terms=terms,
            rules=rules,
            schedule=schedule,
            ledger=ledger,
            paid_on=_paid_on(ledger, number, diff.installment.amount),
            posted=posted,
            expected_postings=expected_count,
            lender_interest=lender_interest,
            penalty=penalties.get(number),
            bounced_refs=bounced,
        )
        classifier = next(c for c in CLASSIFIERS if c.matches(diff, context))
        return Finding(
            code=classifier.code,
            severity=max(
                severity_of(diff.amount), classifier.minimum_severity, key=_SEVERITY_RANK.index
            ),
            installment_no=number,
            component=diff.component,
            expected=diff.expected,
            actual=diff.actual,
            difference=diff.amount,
            explanation=classifier.explain(diff, context),
            payment_ref=diff.payment_ref,
        )

    findings = []
    for installment in schedule.installments:
        number = installment.number
        is_due = number in due
        if not is_due and number not in fee_numbers:
            continue
        fees = [f for f in ledger.fees if f.installment_no == number]
        penalty = penalties[number].amount if is_due else ZERO
        # component to (expected amount, expected number of postings)
        expected = {
            Component.INTEREST: (installment.interest, int(installment.interest > 0)),
            Component.PENAL: (penalty, int(penalty > 0)),
            Component.FEE: (sum((f.amount for f in fees), ZERO), len(fees)),
        }
        for component, posting_type in CHARGE_TYPES.items():
            if not is_due and component is not Component.FEE:
                continue
            amount, count = expected[component]
            posted = tuple(billed.get((number, posting_type), ()))
            diff = Difference(installment, component, amount, sum(posted, ZERO))
            if abs(diff.amount) > tolerance:
                findings.append(classify(diff, posted, count))

    for diff, posted in _allocation_differences(
        schedule, ledger, payments, live, as_of, fee_numbers
    ):
        if abs(diff.amount) > tolerance:
            findings.append(classify(diff, posted, 0))
    return tuple(findings)


def _allocation_differences(
    schedule: Schedule,
    ledger: Ledger,
    payments: Sequence[Payment],
    live: Sequence[Posting],
    as_of: date,
    fee_numbers: set[int],
) -> list[tuple[Difference, tuple[Decimal, ...]]]:
    """Compared only when the lender exported allocation lines for this loan at all.

    A postings file with charges only would otherwise flag every payment.
    """
    lines = [p for p in live if p.type in ALLOCATION_TYPES]
    if not lines:
        return []
    # Bounced payments are included: any money applied from one is a mistake.
    seen = {p.ref for p in payments if p.value_date <= as_of}
    installments = {i.number: i for i in schedule.installments}

    Key = tuple[str, int, Component]
    expected: defaultdict[Key, Decimal] = defaultdict(lambda: ZERO)
    for a in ledger.allocations:
        expected[a.payment_ref, a.installment_no, a.component] += a.amount
    actual: defaultdict[Key, list[Decimal]] = defaultdict(list)
    for p in lines:
        if p.payment_ref in seen and p.installment_no is not None:
            actual[p.payment_ref, p.installment_no, ALLOCATION_TYPES[p.type]].append(p.amount)

    result = []
    for key in sorted(expected.keys() | actual.keys()):
        ref, number, component = key
        is_due = installments[number].due_date <= as_of
        if not is_due and not (component is Component.FEE and number in fee_numbers):
            continue
        posted = tuple(actual.get(key, ()))
        diff = Difference(
            installments[number],
            component,
            expected.get(key, ZERO),
            sum(posted, ZERO),
            payment_ref=ref,
        )
        result.append((diff, posted))
    return result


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
        if a.installment_no == installment_no
        and a.component in (Component.INTEREST, Component.PRINCIPAL)
    ]
    if sum((a.amount for a in dues), ZERO) < owed:
        return None
    return max((a.applied_on for a in dues), default=None)
