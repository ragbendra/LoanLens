"""Dashboard totals for a run. Over and under are never netted (PRD 7.5)."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import QuerySet
from django.db.models.functions import Abs

from apps.audits.models import AuditRun
from apps.findings.models import Finding
from engine.money import ZERO
from engine.types import FindingCode

STRIP_LIMIT = 80


@dataclass(frozen=True)
class TypeRow:
    code: str
    label: str
    count: int
    count_percent: int
    impact: Decimal
    impact_percent: int


@dataclass(frozen=True)
class Bar:
    loan_ref: str
    over: Decimal
    under: Decimal
    over_percent: int
    under_percent: int


@dataclass(frozen=True)
class Summary:
    loans_checked: int
    loans_with_errors: int
    overcharged: Decimal
    undercharged: Decimal
    misallocated: Decimal  # moved between buckets, so in neither total above
    root_count: int
    consequence_count: int
    types: tuple[TypeRow, ...]
    strip: tuple[Bar, ...]


def of_run(run: AuditRun) -> QuerySet[Finding]:
    return Finding.objects.filter(result__run=run).select_related("result__loan")


def summarise(run: AuditRun) -> Summary:
    rows = list(
        of_run(run).values_list(
            "pk", "parent_id", "code", "difference", "payment_ref", "result__loan__loan_ref"
        )
    )
    parents = {pk: parent for pk, parent, *_ in rows}

    def root_of(pk: int) -> int:
        while parents[pk]:
            pk = parents[pk]
        return pk

    over: defaultdict[str, Decimal] = defaultdict(lambda: ZERO)
    under: defaultdict[str, Decimal] = defaultdict(lambda: ZERO)
    impact: defaultdict[int, Decimal] = defaultdict(lambda: ZERO)  # per root, consequences in
    misallocated = ZERO
    for pk, _, _, difference, payment_ref, loan in rows:
        if payment_ref:
            misallocated += max(difference, ZERO)
            if parents[pk] is None:
                impact[pk] += abs(difference)
        else:
            impact[root_of(pk)] += abs(difference)
            (over if difference > 0 else under)[loan] += abs(difference)

    roots = [(pk, code) for pk, parent, code, *_ in rows if parent is None]
    counts: defaultdict[str, int] = defaultdict(int)
    by_type: defaultdict[str, Decimal] = defaultdict(lambda: ZERO)
    for pk, code in roots:
        counts[code] += 1
        by_type[code] += impact[pk]
    top_count = max(counts.values(), default=1)
    top_impact = max(by_type.values(), default=ZERO) or Decimal(1)
    types = tuple(
        TypeRow(
            code,
            FindingCode(code).label,
            count,
            _percent(Decimal(count), Decimal(top_count)),
            by_type[code],
            _percent(by_type[code], top_impact),
        )
        for code, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    )

    loans = sorted(
        over.keys() | under.keys(), key=lambda k: (under[k] > over[k], -over[k], under[k])
    )
    biggest = sorted(loans, key=lambda k: -max(over[k], under[k]))[:STRIP_LIMIT]
    peak = max((max(over[k], under[k]) for k in biggest), default=ZERO) or Decimal(1)
    strip = tuple(
        Bar(k, over[k], under[k], _percent(over[k], peak), _percent(under[k], peak))
        for k in loans
        if k in set(biggest)
    )
    return Summary(
        loans_checked=run.done_loans,
        loans_with_errors=len({row[5] for row in rows}),
        overcharged=sum(over.values(), ZERO),
        undercharged=sum(under.values(), ZERO),
        misallocated=misallocated,
        root_count=len(roots),
        consequence_count=len(rows) - len(roots),
        types=types,
        strip=strip,
    )


def _percent(value: Decimal, top: Decimal) -> int:
    """At least 4 when not zero, so a small bar is still visible."""
    return max(int(value * 100 / top), 4) if value else 0


def filtered(run: AuditRun, code: str, severity: str, loan: str) -> QuerySet[Finding]:
    """Root findings, largest first. Consequences are listed under their root."""
    found = of_run(run).filter(parent__isnull=True).prefetch_related("consequences__result__loan")
    if code:
        found = found.filter(code=code)
    if severity:
        found = found.filter(severity=severity)
    if loan:
        found = found.filter(result__loan__loan_ref__icontains=loan)
    return found.order_by(
        Abs("difference").desc(), "result__loan__loan_ref", "installment_no", "pk"
    )
