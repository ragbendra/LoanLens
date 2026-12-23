"""Fake loan books with planted errors and the ground truth for them (PRD 16.1).

Clean postings come from the engine. Each injector then edits one loan's postings
using its own arithmetic and never calls classifier code (PRD 16.3).
"""

import csv
import io
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from random import Random

from engine.allocation import allocate
from engine.money import ZERO, round_money
from engine.schedule import build_schedule
from engine.types import (
    Allocation,
    Component,
    Ledger,
    LoanTerms,
    Payment,
    PaymentStatus,
    Posting,
    PostingType,
    ProductRules,
    Schedule,
)

AS_OF = date(2026, 12, 1)
PRODUCT_CODE = "PL-24"
RULES = ProductRules(Decimal("24"), 3, bounce_fee=Decimal("500.00"))
BEHAVIOURS = ("on_time", "in_grace", "late", "partial", "advance", "bounced", "missed")
TRUTH_COLUMNS = ("loan_id", "code", "component", "installment_no", "payment_ref", "difference")


@dataclass(frozen=True)
class Truth:
    loan_id: str
    code: str
    component: str  # empty for a misallocation, which spans components
    installment_no: int | None
    payment_ref: str
    difference: Decimal


@dataclass
class GeneratedLoan:
    loan_id: str
    disbursed: date
    terms: LoanTerms
    schedule: Schedule
    payments: list[Payment]
    ledger: Ledger
    postings: list[Posting]
    refs: int = 0

    def next_ref(self) -> str:
        self.refs += 1
        return f"{self.loan_id}-{self.refs}"  # refs are limited to 40 characters


@dataclass(frozen=True)
class GeneratedBook:
    loans_csv: bytes
    payments_csv: bytes
    postings_csv: bytes
    truth: tuple[Truth, ...]


def generate(loans: int = 200, seed: int = 42, error_rate: float = 0.3) -> GeneratedBook:
    rng = Random(seed)
    book = [_loan(f"LN-{n:04}", rng) for n in range(1, loans + 1)]
    injected = rng.sample(range(loans), round(loans * error_rate))
    queue = list(INJECTORS)
    rng.shuffle(queue)

    truth: list[Truth] = []
    for index in injected:
        # The first injector that fits this loan; it then goes to the back of the queue.
        for injector in list(queue):
            planted = injector(book[index], rng)
            if planted:
                truth += planted
                queue.remove(injector)
                queue.append(injector)
                break
    return GeneratedBook(*_files(book), tuple(truth))


def _add_month(day: date) -> date:
    return date(day.year + day.month // 12, day.month % 12 + 1, day.day)


def _loan(loan_id: str, rng: Random) -> GeneratedLoan:
    disbursed = date(2026, rng.randint(1, 8), rng.randint(1, 28))
    terms = LoanTerms(
        Decimal(rng.randrange(20_000, 500_001, 500)),
        Decimal(rng.choice((12, 15, 18, 21, 24, 30))),
        rng.choice((6, 12, 18, 24, 36)),
        _add_month(disbursed),
    )
    schedule = build_schedule(terms)
    payments = _payments(loan_id, schedule, rng.choice(BEHAVIOURS), rng)
    ledger = allocate(schedule, payments, RULES, AS_OF)
    loan = GeneratedLoan(loan_id, disbursed, terms, schedule, payments, ledger, [])
    loan.postings = _clean_postings(loan, ledger)
    if rng.random() < 0.08:
        _add_corrected_mistake(loan)
    return loan


def _payments(loan_id: str, schedule: Schedule, behaviour: str, rng: Random) -> list[Payment]:
    made: list[tuple[date, Decimal, PaymentStatus]] = []
    ok, bounced = PaymentStatus.SUCCESS, PaymentStatus.BOUNCED
    carried = ZERO
    for item in schedule.installments:
        due, amount = item.due_date, item.amount + carried
        carried = ZERO
        kind = behaviour if rng.random() < 0.45 else "on_time"
        if kind == "in_grace":
            made.append((due + timedelta(days=rng.randint(1, 3)), amount, ok))
        elif kind == "late":
            made.append((due + timedelta(days=rng.randint(8, 25)), amount, ok))
        elif kind == "partial":
            first = round_money(amount * Decimal("0.6"))
            made.append((due, first, ok))
            made.append((due + timedelta(days=rng.randint(10, 40)), amount - first, ok))
        elif kind == "advance":
            made.append((due - timedelta(days=rng.randint(2, 9)), amount, ok))
        elif kind == "bounced":
            made.append((due, amount, bounced))
            retry = due + timedelta(days=rng.randint(5, 15))
            made.append((retry, amount + RULES.bounce_fee, ok))
        elif kind == "missed":
            carried = amount  # paid together with the next one
        else:
            made.append((due, amount, ok))
    made.sort(key=lambda row: row[0])
    return [
        Payment(f"PAY-{loan_id}-{n:02}", on, amount, status)
        for n, (on, amount, status) in enumerate(made, 1)
        if on <= AS_OF
    ]


_ALLOC_TYPES = {
    Component.INTEREST: PostingType.ALLOC_INTEREST,
    Component.PRINCIPAL: PostingType.ALLOC_PRINCIPAL,
    Component.PENAL: PostingType.ALLOC_PENAL,
    Component.FEE: PostingType.ALLOC_FEE,
}


def _posting(
    loan: GeneratedLoan,
    kind: PostingType,
    on: date,
    number: int,
    amount: Decimal,
    payment_ref: str | None = None,
) -> Posting:
    return Posting(loan.next_ref(), on, kind, amount, number, payment_ref)


def _penalty_date(loan: GeneratedLoan, ledger: Ledger, number: int) -> date:
    segments = next(p.segments for p in ledger.penalties if p.installment_no == number)
    return min(segments[-1].last_day + timedelta(days=1), AS_OF)


def _clean_postings(loan: GeneratedLoan, ledger: Ledger) -> list[Posting]:
    lines = [
        _posting(loan, PostingType.INTEREST_CHARGE, i.due_date, i.number, i.interest)
        for i in loan.schedule.installments
        if i.due_date <= AS_OF and i.interest > 0
    ]
    lines += [
        _posting(
            loan,
            PostingType.PENAL_CHARGE,
            _penalty_date(loan, ledger, p.installment_no),
            p.installment_no,
            p.amount,
        )
        for p in ledger.penalties
        if p.amount > 0
    ]
    lines += [
        _posting(loan, PostingType.BOUNCE_FEE, f.raised_on, f.installment_no, f.amount)
        for f in ledger.fees
    ]
    return lines + _allocation_postings(loan, ledger.allocations)


def _allocation_postings(loan: GeneratedLoan, allocations: tuple[Allocation, ...]) -> list[Posting]:
    return [
        _posting(
            loan,
            _ALLOC_TYPES[a.component],
            a.applied_on,
            a.installment_no,
            a.amount,
            a.payment_ref,
        )
        for a in allocations
    ]


def _add_corrected_mistake(loan: GeneratedLoan) -> None:
    """A wrong penalty that the lender already reversed. It must not be reported."""
    first = loan.schedule.installments[0]
    if first.due_date > AS_OF:
        return
    wrong = _posting(loan, PostingType.PENAL_CHARGE, first.due_date, 1, Decimal("250.00"))
    undo = Posting(
        loan.next_ref(),
        first.due_date,
        PostingType.REVERSAL,
        wrong.amount,
        reverses_ref=wrong.ref,
    )
    loan.postings += [wrong, undo]


# Injectors: edit one loan's postings and return what was planted, or nothing if unfit.


def _find(loan: GeneratedLoan, kind: PostingType) -> list[Posting]:
    due = {i.number for i in loan.schedule.installments if i.due_date <= AS_OF}
    reversed_refs = {p.reverses_ref for p in loan.postings}
    return [
        p
        for p in loan.postings
        if p.type is kind and p.installment_no in due and p.ref not in reversed_refs
    ]


def _swap(loan: GeneratedLoan, old: Posting, amount: Decimal) -> None:
    loan.postings[loan.postings.index(old)] = replace(old, amount=amount)


def _truth(
    loan: GeneratedLoan, code: str, component: str, number: int | None, difference: Decimal
) -> Truth:
    return Truth(loan.loan_id, code, component, number, "", difference)


def wrong_rate(loan: GeneratedLoan, rng: Random) -> list[Truth]:
    lines = _find(loan, PostingType.INTEREST_CHARGE)
    if len(lines) < 2:
        return []
    rate = loan.terms.annual_rate + rng.choice((2, 3))
    planted = []
    for line in lines:
        assert line.installment_no
        opening = loan.schedule.installments[line.installment_no - 1].opening_balance
        amount = round_money(opening * rate / 1200)
        _swap(loan, line, amount)
        planted.append(
            _truth(loan, "RATE_MISMATCH", "INTEREST", line.installment_no, amount - line.amount)
        )
    return planted


def duplicate_fee(loan: GeneratedLoan, rng: Random) -> list[Truth]:
    fees = _find(loan, PostingType.BOUNCE_FEE)
    if not fees:
        return []
    fee = rng.choice(fees)
    loan.postings.append(replace(fee, ref=loan.next_ref()))
    return [_truth(loan, "DUPLICATE_CHARGE", "FEE", fee.installment_no, fee.amount)]


def penalty_in_grace(loan: GeneratedLoan, rng: Random) -> list[Truth]:
    successful = [p for p in loan.payments if p.status is PaymentStatus.SUCCESS]
    charged = {p.installment_no for p in loan.ledger.penalties if p.amount > 0}
    choices = [
        (item, (p.value_date - item.due_date).days)
        for item in loan.schedule.installments
        for p in successful
        if item.number not in charged and 0 < (p.value_date - item.due_date).days <= 3
    ]
    if not choices:
        return []
    item, days = rng.choice(choices)
    amount = round_money(item.amount * RULES.penal_rate / 36500 * days)
    if amount <= 0:
        return []
    on = item.due_date + timedelta(days=days)
    loan.postings.append(_posting(loan, PostingType.PENAL_CHARGE, on, item.number, amount))
    return [_truth(loan, "PENAL_IN_GRACE", "PENAL", item.number, amount)]


def penalty_on_penalty(loan: GeneratedLoan, rng: Random) -> list[Truth]:
    """The lender adds unpaid fees and earlier penalties to the base."""
    charges = {(p.installment_no, p.amount) for p in _find(loan, PostingType.PENAL_CHARGE)}
    for line in _find(loan, PostingType.PENAL_CHARGE):
        number = line.installment_no
        assert number
        penalty = next(p for p in loan.ledger.penalties if p.installment_no == number)
        total = ZERO
        for segment in penalty.segments:
            for offset in range(segment.days):
                day = segment.first_day + timedelta(days=offset)
                fees = sum((f.amount for f in loan.ledger.fees if f.raised_on <= day), ZERO)
                earlier = sum(
                    (amount for n, amount in charges if n is not None and n < number), ZERO
                )
                paid = sum(
                    (
                        a.amount
                        for a in loan.ledger.allocations
                        if a.applied_on <= day
                        and (
                            a.component is Component.FEE
                            or (a.component is Component.PENAL and a.installment_no < number)
                        )
                    ),
                    ZERO,
                )
                total += segment.unpaid + max(fees + earlier - paid, ZERO)
        amount = round_money(total * RULES.penal_rate / 36500)
        if amount > line.amount:
            _swap(loan, line, amount)
            return [_truth(loan, "PENAL_ON_PENAL", "PENAL", number, amount - line.amount)]
    return []


def day_count_360(loan: GeneratedLoan, rng: Random) -> list[Truth]:
    lines = _find(loan, PostingType.PENAL_CHARGE)
    if not lines:
        return []
    line = max(lines, key=lambda p: p.amount)
    penalty = next(p for p in loan.ledger.penalties if p.installment_no == line.installment_no)
    unpaid_days = sum((s.unpaid * s.days for s in penalty.segments), ZERO)
    amount = round_money(unpaid_days * RULES.penal_rate / 36000)
    _swap(loan, line, amount)
    return [_truth(loan, "DAY_COUNT_MISMATCH", "PENAL", line.installment_no, amount - line.amount)]


def misallocation(loan: GeneratedLoan, rng: Random) -> list[Truth]:
    """One payment pays a charge out of turn; everything after follows from it."""
    by_payment: dict[str, list[Allocation]] = {}
    for a in loan.ledger.allocations:
        by_payment.setdefault(a.payment_ref, []).append(a)
    for payment in loan.payments:
        lines = by_payment.get(payment.ref, [])
        principal = [a for a in lines if a.component is Component.PRINCIPAL]
        if not principal:
            continue
        source = principal[-1]
        owed = _penalty_owed(loan, payment.value_date)
        moved = min(source.amount, owed[1])
        if moved <= 1:
            continue
        forced = [
            (a.installment_no, a.component, a.amount - moved if a is source else a.amount)
            for a in lines
            if not (a is source and a.amount == moved)
        ]
        forced.insert(0, (owed[0], Component.PENAL, moved))
        lender = allocate(loan.schedule, loan.payments, RULES, AS_OF, forced={payment.ref: forced})
        keep = {PostingType.INTEREST_CHARGE, PostingType.BOUNCE_FEE, PostingType.REVERSAL}
        reversed_refs = {p.reverses_ref for p in loan.postings}
        kept = [p for p in loan.postings if p.type in keep or p.ref in reversed_refs]
        relevant = _clean_postings(loan, lender)
        loan.postings = kept + [p for p in relevant if p.type not in keep]
        return [Truth(loan.loan_id, "MISALLOCATION", "", None, payment.ref, moved)]
    return []


def _penalty_owed(loan: GeneratedLoan, day: date) -> tuple[int, Decimal]:
    """The oldest installment with penalty accrued before `day` and still unpaid."""
    for penalty in loan.ledger.penalties:
        unpaid_days = sum(
            (
                s.unpaid * max((min(s.last_day, day - timedelta(1)) - s.first_day).days + 1, 0)
                for s in penalty.segments
            ),
            ZERO,
        )
        paid = sum(
            (
                a.amount
                for a in loan.ledger.allocations
                if a.component is Component.PENAL
                and a.installment_no == penalty.installment_no
                and a.applied_on <= day
            ),
            ZERO,
        )
        owed = round_money(unpaid_days * RULES.penal_rate / 36500) - paid
        if owed > 0:
            return penalty.installment_no, owed
    return 0, ZERO


def missing_charge(loan: GeneratedLoan, rng: Random) -> list[Truth]:
    lines = _find(loan, PostingType.PENAL_CHARGE) or _find(loan, PostingType.BOUNCE_FEE)
    lines = lines or _find(loan, PostingType.INTEREST_CHARGE)
    if not lines:
        return []
    line = rng.choice(lines)
    loan.postings.remove(line)
    component = {"PENAL_CHARGE": "PENAL", "BOUNCE_FEE": "FEE", "INTEREST_CHARGE": "INTEREST"}
    return [_truth(loan, "MISSING_CHARGE", component[line.type], line.installment_no, -line.amount)]


INJECTORS = (
    wrong_rate,
    duplicate_fee,
    penalty_in_grace,
    penalty_on_penalty,
    day_count_360,
    misallocation,
    missing_charge,
)


def _csv(header: tuple[str, ...], rows: list[list[object]]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue().encode()


def truth_csv(truth: tuple[Truth, ...]) -> bytes:
    return _csv(
        TRUTH_COLUMNS,
        [["" if (v := getattr(t, c)) is None else v for c in TRUTH_COLUMNS] for t in truth],
    )


def _files(book: list[GeneratedLoan]) -> tuple[bytes, bytes, bytes]:
    loans = _csv(
        (
            "loan_id",
            "product_code",
            "principal",
            "annual_rate",
            "tenure_months",
            "disbursement_date",
            "first_due_date",
        ),
        [
            [
                loan.loan_id,
                PRODUCT_CODE,
                loan.terms.principal,
                loan.terms.annual_rate,
                loan.terms.tenure_months,
                loan.disbursed,
                loan.terms.first_due_date,
            ]
            for loan in book
        ],
    )
    payments = _csv(
        ("payment_ref", "loan_id", "value_date", "amount", "status"),
        [
            [p.ref, loan.loan_id, p.value_date, p.amount, p.status]
            for loan in book
            for p in loan.payments
        ],
    )
    postings = _csv(
        (
            "posting_ref",
            "loan_id",
            "posting_date",
            "type",
            "installment_no",
            "amount",
            "payment_ref",
            "reverses_ref",
        ),
        [
            [
                p.ref,
                loan.loan_id,
                p.posting_date,
                p.type,
                p.installment_no or "",
                p.amount,
                p.payment_ref or "",
                p.reverses_ref or "",
            ]
            for loan in book
            for p in loan.postings
        ],
    )
    return loans, payments, postings
