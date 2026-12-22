"""Repayment schedule: fixed rate, reducing balance, monthly rest (PRD 6.1)."""

from datetime import date
from decimal import Context, Decimal, localcontext

from engine.money import ZERO, round_money
from engine.types import Installment, LoanTerms, Schedule


def build_schedule(terms: LoanTerms) -> Schedule:
    # A private context, so the caller's decimal settings cannot change results.
    with localcontext(Context(prec=28)):
        monthly_rate = terms.annual_rate / 1200
        emi = _emi(terms.principal, monthly_rate, terms.tenure_months)

        installments: list[Installment] = []
        balance = terms.principal
        for number in range(1, terms.tenure_months + 1):
            interest = round_money(balance * monthly_rate)
            if number == terms.tenure_months:
                principal = balance
            else:
                # Capped: on tiny loans a rounded-up EMI could repay more than is owed.
                principal = min(emi - interest, balance)
            installments.append(
                Installment(
                    number=number,
                    due_date=_add_months(terms.first_due_date, number - 1),
                    opening_balance=balance,
                    principal=principal,
                    interest=interest,
                    closing_balance=balance - principal,
                )
            )
            balance -= principal

    return Schedule(emi=emi, installments=tuple(installments))


def _emi(principal: Decimal, monthly_rate: Decimal, months: int) -> Decimal:
    if monthly_rate == ZERO:
        return round_money(principal / months)
    growth = (1 + monthly_rate) ** months
    return round_money(principal * monthly_rate * growth / (growth - 1))


def _add_months(start: date, months: int) -> date:
    """Safe because due days are limited to 1 to 28."""
    years, month_index = divmod(start.month - 1 + months, 12)
    return date(start.year + years, month_index + 1, start.day)
