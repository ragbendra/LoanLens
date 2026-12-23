"""Validates the three files together. Any error rejects the whole upload."""

from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import date
from functools import partial

from apps.ingestion import fields
from apps.ingestion.errors import ErrorList, RowError
from apps.ingestion.reader import Row, read_rows
from engine.types import LoanTerms, Payment, PaymentStatus, Posting, PostingType

LOANS = "loans.csv"
PAYMENTS = "payments.csv"
POSTINGS = "postings.csv"
MAX_LOANS = 500

LOAN_COLUMNS = (
    "loan_id",
    "product_code",
    "principal",
    "annual_rate",
    "tenure_months",
    "disbursement_date",
    "first_due_date",
)
PAYMENT_COLUMNS = ("payment_ref", "loan_id", "value_date", "amount", "status")
POSTING_COLUMNS = (
    "posting_ref",
    "loan_id",
    "posting_date",
    "type",
    "installment_no",
    "amount",
    "payment_ref",
    "reverses_ref",
)


@dataclass
class LoanRecord:
    loan_id: str
    product_code: str
    disbursement_date: date
    terms: LoanTerms
    payments: list[Payment] = field(default_factory=list)
    postings: list[Posting] = field(default_factory=list)


@dataclass(frozen=True)
class ValidationResult:
    loans: tuple[LoanRecord, ...]  # empty whenever there is any error
    errors: tuple[RowError, ...]
    error_count: int
    row_counts: dict[str, int]

    @property
    def ok(self) -> bool:
        return self.error_count == 0


def validate_book(
    loans_csv: bytes, payments_csv: bytes, postings_csv: bytes, product_codes: Collection[str]
) -> ValidationResult:
    errors = ErrorList()
    loan_rows = read_rows(LOANS, loans_csv, LOAN_COLUMNS, errors)
    if len(loan_rows) > MAX_LOANS:
        errors.add(LOANS, f"has more than {MAX_LOANS} loans")
        loan_rows = []
    elif not loan_rows and not errors.total:
        errors.add(LOANS, "has no loans")

    # Every ID that appears, so a bad loan row does not also flag all its payments as unknown.
    known_ids = {row.values["loan_id"] for row in loan_rows}
    loans = _read_loans(loan_rows, product_codes)
    payment_rows = read_rows(PAYMENTS, payments_csv, PAYMENT_COLUMNS, errors)
    payments = _read_payments(payment_rows, loans, known_ids)
    posting_rows = read_rows(POSTINGS, postings_csv, POSTING_COLUMNS, errors)
    _read_postings(posting_rows, loans, known_ids, payments)
    counts = {LOANS: len(loan_rows), PAYMENTS: len(payment_rows), POSTINGS: len(posting_rows)}

    accepted = () if errors.total else tuple(loans.values())
    return ValidationResult(accepted, tuple(errors.items), errors.total, counts)


def _unique(row: Row, column: str, seen: set[str]) -> str | None:
    value = row.get(column, fields.identifier)
    if value in seen:
        row.reject(column, "is used more than once")
        return None
    if value:
        seen.add(value)
    return value


def _loan_of(
    row: Row, loans: dict[str, LoanRecord], known_ids: set[str]
) -> tuple[str | None, LoanRecord | None]:
    loan_id = row.get("loan_id", fields.identifier)
    if loan_id and loan_id not in known_ids:
        row.reject("loan_id", f"does not exist in {LOANS}")
    return loan_id, loans.get(loan_id or "")


def _read_loans(rows: list[Row], product_codes: Collection[str]) -> dict[str, LoanRecord]:
    loans: dict[str, LoanRecord] = {}
    seen: set[str] = set()
    for row in rows:
        loan_id = _unique(row, "loan_id", seen)
        product_code = row.get("product_code", fields.text)
        principal = row.get("principal", fields.amount)
        annual_rate = row.get("annual_rate", fields.rate)
        tenure = row.get("tenure_months", partial(fields.whole_number, low=1, high=360))
        disbursed = row.get("disbursement_date", fields.iso_date)
        first_due = row.get("first_due_date", fields.iso_date)

        if product_code and product_code not in product_codes:
            row.reject("product_code", "is not a known product")
        if disbursed and first_due:
            if first_due.day > 28:
                row.reject("first_due_date", "must fall on day 1 to 28")
            elif not _one_month_apart(disbursed, first_due):
                row.reject("first_due_date", "must be one calendar month after disbursement_date")

        if row.valid:
            assert loan_id and product_code and principal and disbursed and first_due
            assert annual_rate is not None and tenure
            terms = LoanTerms(principal, annual_rate, tenure, first_due)
            loans[loan_id] = LoanRecord(loan_id, product_code, disbursed, terms)
    return loans


def _one_month_apart(start: date, end: date) -> bool:
    months = (end.year - start.year) * 12 + end.month - start.month
    return months == 1 and end.day == start.day


def _read_payments(
    rows: list[Row], loans: dict[str, LoanRecord], known_ids: set[str]
) -> dict[str, str | None]:
    """Returns payment_ref to loan_id, which allocation postings are checked against."""
    owners: dict[str, str | None] = {}
    seen: set[str] = set()
    for row in rows:
        ref = _unique(row, "payment_ref", seen)
        loan_id, loan = _loan_of(row, loans, known_ids)
        value_date = row.get("value_date", fields.iso_date)
        amount = row.get("amount", fields.amount)
        status = row.get("status", partial(fields.choice, options=PaymentStatus))

        if loan and value_date and value_date < loan.disbursement_date:
            row.reject("value_date", "is before the loan was disbursed")
        if ref:
            owners[ref] = loan_id
        if row.valid and loan:
            assert ref and value_date and amount and status
            loan.payments.append(Payment(ref, value_date, amount, status))
    return owners


def _read_postings(
    rows: list[Row],
    loans: dict[str, LoanRecord],
    known_ids: set[str],
    payment_owners: dict[str, str | None],
) -> None:
    seen: set[str] = set()
    parsed: list[tuple[Row, str, Posting]] = []
    for row in rows:
        ref = _unique(row, "posting_ref", seen)
        loan_id, loan = _loan_of(row, loans, known_ids)
        posting_date = row.get("posting_date", fields.iso_date)
        kind = row.get("type", partial(fields.choice, options=PostingType))
        amount = row.get("amount", fields.amount)
        payment_ref = row.values["payment_ref"] or None
        reverses_ref = row.values["reverses_ref"] or None

        number = None
        if row.values["installment_no"] or (kind and kind is not PostingType.REVERSAL):
            tenure = loan.terms.tenure_months if loan else 360
            number = row.get("installment_no", partial(fields.whole_number, low=1, high=tenure))

        if kind and kind.startswith("ALLOC_"):
            if not payment_ref:
                row.reject("payment_ref", f"is required for {kind}")
            elif payment_owners.get(payment_ref, "") != loan_id:
                row.reject("payment_ref", f"is not a payment for this loan in {PAYMENTS}")
        if kind is PostingType.REVERSAL and not reverses_ref:
            row.reject("reverses_ref", "is required for REVERSAL")

        if row.valid and loan:
            assert ref and posting_date and kind and amount
            posting = Posting(ref, posting_date, kind, amount, number, payment_ref, reverses_ref)
            parsed.append((row, loan.loan_id, posting))

    _check_reversals(parsed, seen)
    for _, loan_id, posting in parsed:
        loans[loan_id].postings.append(posting)


def _check_reversals(parsed: list[tuple[Row, str, Posting]], all_refs: set[str]) -> None:
    """A second pass, so a reversal may appear above the posting it reverses."""
    by_ref = {posting.ref: (loan_id, posting) for _, loan_id, posting in parsed}
    reversed_refs: set[str] = set()
    for row, loan_id, posting in parsed:
        if posting.type is not PostingType.REVERSAL:
            continue
        assert posting.reverses_ref
        if posting.reverses_ref not in all_refs:
            row.reject("reverses_ref", "does not match any posting_ref")
            continue
        if posting.reverses_ref not in by_ref:
            continue  # the target row already has its own error
        target_loan, target = by_ref[posting.reverses_ref]
        if target_loan != loan_id:
            row.reject("reverses_ref", "belongs to another loan")
        elif target.type is PostingType.REVERSAL:
            row.reject("reverses_ref", "cannot reverse a reversal")
        elif target.amount != posting.amount:
            row.reject("amount", "must equal the amount being reversed")
        elif posting.reverses_ref in reversed_refs:
            row.reject("reverses_ref", "has already been reversed")
        reversed_refs.add(posting.reverses_ref)
