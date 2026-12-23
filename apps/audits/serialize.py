"""Turns engine results into JSON for LoanResult. Money is always a string."""

from typing import Any

from engine.compare import LoanAudit


def schedule_json(audit: LoanAudit) -> dict[str, Any]:
    return {
        "emi": str(audit.schedule.emi),
        "installments": [
            {
                "number": i.number,
                "due_date": i.due_date.isoformat(),
                "opening": str(i.opening_balance),
                "principal": str(i.principal),
                "interest": str(i.interest),
                "amount": str(i.amount),
                "closing": str(i.closing_balance),
            }
            for i in audit.schedule.installments
        ],
    }


def trace_json(audit: LoanAudit) -> dict[str, Any]:
    ledger = audit.ledger
    return {
        "penalties": {
            str(p.installment_no): {
                "amount": str(p.amount),
                "segments": [
                    {
                        "first_day": s.first_day.isoformat(),
                        "last_day": s.last_day.isoformat(),
                        "days": s.days,
                        "unpaid": str(s.unpaid),
                    }
                    for s in p.segments
                ],
            }
            for p in ledger.penalties
        },
        "fees": [
            {
                "payment_ref": f.payment_ref,
                "raised_on": f.raised_on.isoformat(),
                "installment_no": f.installment_no,
                "amount": str(f.amount),
            }
            for f in ledger.fees
        ],
        "allocations": [
            {
                "payment_ref": a.payment_ref,
                "applied_on": a.applied_on.isoformat(),
                "installment_no": a.installment_no,
                "component": a.component.value,
                "amount": str(a.amount),
            }
            for a in ledger.allocations
        ],
        "advance": str(ledger.advance),
    }
