"""Review status and CSV export."""

import csv
import io

from apps.audits.models import AuditRun
from apps.findings import summary
from apps.findings.models import Finding, ReviewStatus

MAX_NOTE = 1000
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")

EXPORT_COLUMNS = (
    "loan_id",
    "type",
    "installment_no",
    "component",
    "payment_ref",
    "expected",
    "billed",
    "difference",
    "severity",
    "review_status",
    "note",
    "consequence_of",
    "explanation",
)


class ReviewError(ValueError):
    pass


def review(finding: Finding, status: str, note: str) -> Finding:
    if status not in ReviewStatus.values:
        raise ReviewError(f"status must be one of {', '.join(ReviewStatus.values)}")
    if len(note) > MAX_NOTE:
        raise ReviewError(f"note must be at most {MAX_NOTE} characters")
    finding.review_status = status
    finding.note = note.strip()
    finding.save(update_fields=["review_status", "note"])
    return finding


def safe_cell(value: str) -> str:
    """Stops a spreadsheet from running uploaded text as a formula (PRD 13)."""
    return f"'{value}" if value.startswith(_FORMULA_START) else value


def export_csv(run: AuditRun) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(EXPORT_COLUMNS)
    for f in summary.of_run(run).order_by("result__loan__loan_ref", "installment_no", "pk"):
        writer.writerow(
            [
                safe_cell(f.result.loan.loan_ref),
                f.code,
                f.installment_no,
                f.component,
                safe_cell(f.payment_ref),
                f.expected,  # our own numbers: a leading minus is a number, not a formula
                f.actual,
                f.difference,
                f.severity,
                f.review_status,
                safe_cell(f.note),
                f.parent_id or "",
                safe_cell(f.explanation),
            ]
        )
    return out.getvalue()
