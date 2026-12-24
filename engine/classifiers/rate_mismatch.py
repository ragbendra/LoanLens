from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal

from engine.explain import format_inr
from engine.money import round_money
from engine.schedule import build_schedule
from engine.types import Component, Context, Difference, FindingCode, LoanTerms, Schedule, Severity


class RateMismatch:
    """A single other rate reproduces every interest line the lender billed."""

    code = FindingCode.RATE_MISMATCH
    minimum_severity = Severity.LOW

    def matches(self, diff: Difference, context: Context) -> bool:
        return (
            diff.component is Component.INTEREST
            and diff.payment_ref is None
            and (_rate(context) is not None)
        )

    def explain(self, diff: Difference, context: Context) -> str:
        return (
            f"Interest was billed at {_rate(context)}% a year instead of the contracted "
            f"{context.terms.annual_rate}%. That rate reproduces all "
            f"{len(context.lender_interest)} interest lines. Installment "
            f"{diff.installment.number}: expected {format_inr(diff.expected)}, billed "
            f"{format_inr(diff.actual)}."
        )


def _rate(context: Context) -> Decimal | None:
    return infer_rate(context.terms, context.schedule, context.lender_interest)


def infer_rate(
    terms: LoanTerms, schedule: Schedule, lines: Mapping[int, Decimal]
) -> Decimal | None:
    """The other rate, or None. One line alone proves nothing, so two are required.

    Two ways a lender can be wrong are tried: the whole schedule built at the other
    rate, or the right balances multiplied by the other rate.
    """
    if len(lines) < 2:
        return None
    first = min(lines)
    installments = schedule.installments
    opening = installments[first - 1].opening_balance
    estimate = lines[first] * 1200 / opening

    candidates: list[Decimal] = []
    for places in ("1", "0.1", "0.01", "0.001", "0.0001"):
        rate = estimate.quantize(Decimal(places), rounding=ROUND_HALF_UP)
        if 0 <= rate <= 100 and rate != terms.annual_rate and rate not in candidates:
            candidates.append(rate)

    for rate in candidates:
        if all(
            round_money(installments[n - 1].opening_balance * rate / 1200) == billed
            for n, billed in lines.items()
        ):
            return rate
        other = build_schedule(
            LoanTerms(terms.principal, rate, terms.tenure_months, terms.first_due_date)
        ).installments
        if all(other[n - 1].interest == billed for n, billed in lines.items()):
            return rate
    return None
