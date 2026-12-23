"""Assembles the loan page: timeline, the arithmetic per installment, and raw postings."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from apps.audits.models import LoanResult, Posting
from apps.findings.models import Finding
from apps.products.services import plain
from engine.money import ZERO
from engine.types import PostingType

STATUS_LABELS = {
    "error": "Has finding",
    "paid": "Paid",
    "part": "Part paid",
    "unpaid": "Unpaid",
    "upcoming": "Upcoming",
}


@dataclass
class Line:
    posting: Posting
    reversed: bool


@dataclass
class InstallmentRow:
    number: int
    due_date: date
    opening: Decimal
    principal: Decimal
    interest: Decimal
    amount: Decimal
    closing: Decimal
    status: str
    status_label: str
    last: bool
    penalty: Decimal
    segments: list[dict[str, Any]]
    fees: list[dict[str, Any]]
    allocations: list[dict[str, Any]]
    lines: list[Line]
    findings: list[Finding]
    difference: Decimal  # net of nothing: the largest single difference, for the timeline


def installments(result: LoanResult) -> list[InstallmentRow]:
    if result.state != LoanResult.State.DONE:
        return []
    schedule = result.expected_schedule["installments"]
    trace = result.trace
    as_of = result.run.as_of
    postings = list(result.loan.postings.order_by("date", "pk"))
    reversed_refs = {p.reverses_ref for p in postings if p.type == PostingType.REVERSAL}
    by_ref = {p.ref: p for p in postings}
    findings = list(result.findings.all())

    rows = []
    for item in schedule:
        number = item["number"]
        due = date.fromisoformat(item["due_date"])
        penalty = trace["penalties"].get(str(number), {"amount": "0.00", "segments": []})
        allocations = [_dated(a, "applied_on") for a in trace["allocations"]]
        allocations = [a for a in allocations if a["installment_no"] == number]
        paid = sum(
            (
                Decimal(a["amount"])
                for a in allocations
                if a["component"] in ("INTEREST", "PRINCIPAL")
            ),
            ZERO,
        )
        lines = []
        for p in postings:
            target = by_ref.get(p.reverses_ref, p) if p.type == PostingType.REVERSAL else p
            if target.installment_no == number:
                lines.append(Line(p, p.ref in reversed_refs))
        mine = [f for f in findings if f.installment_no == number]
        if mine:
            status = "error"
        elif due > as_of:
            status = "upcoming"
        elif paid >= Decimal(item["amount"]):
            status = "paid"
        else:
            status = "part" if paid else "unpaid"
        rows.append(
            InstallmentRow(
                number=number,
                due_date=due,
                opening=Decimal(item["opening"]),
                principal=Decimal(item["principal"]),
                interest=Decimal(item["interest"]),
                amount=Decimal(item["amount"]),
                closing=Decimal(item["closing"]),
                status=status,
                status_label=STATUS_LABELS[status],
                last=number == len(schedule),
                penalty=Decimal(penalty["amount"]),
                segments=[_dated(_dated(s, "first_day"), "last_day") for s in penalty["segments"]],
                fees=[
                    _dated(f, "raised_on") for f in trace["fees"] if f["installment_no"] == number
                ],
                allocations=allocations,
                lines=lines,
                findings=mine,
                difference=max((f.difference for f in mine), key=abs, default=ZERO),
            )
        )
    return rows


def _dated(entry: dict[str, Any], key: str) -> dict[str, Any]:
    return {**entry, key: date.fromisoformat(entry[key])}


def rate_of(result: LoanResult) -> Decimal:
    return plain(result.loan.annual_rate)
