import pytest

from apps.ingestion import book, errors, reader
from apps.ingestion.book import ValidationResult, validate_book

PRODUCTS = {"PL-24"}
LOAN = "L1,PL-24,120000.00,24,12,2026-01-05,2026-02-05"
PAYMENT = "P1,L1,2026-02-16,11347.15,SUCCESS"
POSTING = "X1,L1,2026-02-05,INTEREST_CHARGE,1,2400.00,,"


def table(columns: tuple[str, ...], rows: tuple[str, ...]) -> bytes:
    return "\n".join((",".join(columns), *rows, "")).encode()


def check(
    loans: tuple[str, ...] = (LOAN,),
    payments: tuple[str, ...] = (PAYMENT,),
    postings: tuple[str, ...] = (POSTING,),
) -> ValidationResult:
    return validate_book(
        table(book.LOAN_COLUMNS, loans),
        table(book.PAYMENT_COLUMNS, payments),
        table(book.POSTING_COLUMNS, postings),
        PRODUCTS,
    )


def problems(result: ValidationResult) -> list[tuple[str, int | None, str | None]]:
    return [(e.file, e.row, e.column) for e in result.errors]


def replace(row: str, position: int, value: str) -> str:
    cells = row.split(",")
    cells[position] = value
    return ",".join(cells)


def test_a_clean_book_is_accepted() -> None:
    result = check()

    assert result.ok
    (loan,) = result.loans
    assert (loan.loan_id, len(loan.payments), len(loan.postings)) == ("L1", 1, 1)


def test_one_negative_amount_rejects_the_whole_upload_and_names_the_row() -> None:
    result = check(payments=(PAYMENT, "P2,L1,2026-03-05,-5,SUCCESS"))

    assert not result.ok
    assert result.loans == ()
    assert result.errors == (
        errors.RowError("payments.csv", 3, "amount", "must be greater than 0"),
    )


@pytest.mark.parametrize(
    ("position", "value", "column"),
    [
        (0, "", "loan_id"),
        (0, "L" * 41, "loan_id"),
        (1, "PL-99", "product_code"),
        (2, "0", "principal"),
        (2, "1.001", "principal"),
        (2, "1e5", "principal"),
        (2, "9" * 13, "principal"),
        (3, "101", "annual_rate"),
        (3, "NaN", "annual_rate"),
        (4, "0", "tenure_months"),
        (4, "361", "tenure_months"),
        (4, "12.5", "tenure_months"),
        (5, "05-01-2026", "disbursement_date"),
        (5, "2026-02-30", "disbursement_date"),
        (5, "9999-01-05", "disbursement_date"),
        (6, "2026-03-05", "first_due_date"),
        (6, "2026-02-06", "first_due_date"),
        (6, "2026-01-29", "first_due_date"),
    ],
)
def test_loan_rules(position: int, value: str, column: str) -> None:
    result = check(loans=(replace(LOAN, position, value),), payments=(), postings=())

    assert problems(result) == [("loans.csv", 2, column)]


@pytest.mark.parametrize(
    ("position", "value", "column"),
    [
        (1, "L9", "loan_id"),
        (2, "2026-01-04", "value_date"),
        (3, "0.00", "amount"),
        (3, "", "amount"),
        (4, "PENDING", "status"),
        (4, "", "status"),
    ],
)
def test_payment_rules(position: int, value: str, column: str) -> None:
    result = check(payments=(replace(PAYMENT, position, value),), postings=())

    assert problems(result) == [("payments.csv", 2, column)]


@pytest.mark.parametrize(
    ("row", "column"),
    [
        (replace(POSTING, 1, "L9"), "loan_id"),
        (replace(POSTING, 3, "DISCOUNT"), "type"),
        (replace(POSTING, 4, ""), "installment_no"),
        (replace(POSTING, 4, "13"), "installment_no"),
        ("X1,L1,2026-02-05,ALLOC_INTEREST,1,2400.00,,", "payment_ref"),
        ("X1,L1,2026-02-05,ALLOC_INTEREST,1,2400.00,P9,", "payment_ref"),
        ("X1,L1,2026-02-05,REVERSAL,,2400.00,,", "reverses_ref"),
        ("X1,L1,2026-02-05,REVERSAL,,2400.00,,X9", "reverses_ref"),
    ],
)
def test_posting_rules(row: str, column: str) -> None:
    assert problems(check(postings=(row,))) == [("postings.csv", 2, column)]


def test_a_payment_of_another_loan_cannot_be_allocated() -> None:
    result = check(
        loans=(LOAN, replace(LOAN, 0, "L2")),
        postings=("X1,L2,2026-02-16,ALLOC_INTEREST,1,2400.00,P1,",),
    )

    assert problems(result) == [("postings.csv", 2, "payment_ref")]


def test_a_reversal_may_come_before_its_target() -> None:
    result = check(postings=("R1,L1,2026-02-06,REVERSAL,,2400.00,,X1", POSTING))

    assert result.ok
    assert len(result.loans[0].postings) == 2


@pytest.mark.parametrize(
    ("rows", "column", "row_number"),
    [
        (("R1,L1,2026-02-06,REVERSAL,,100.00,,X1",), "amount", 3),
        (("R1,L2,2026-02-06,REVERSAL,,2400.00,,X1",), "reverses_ref", 3),
        (
            (
                "R1,L1,2026-02-06,REVERSAL,,2400.00,,X1",
                "R2,L1,2026-02-07,REVERSAL,,2400.00,,X1",
            ),
            "reverses_ref",
            4,
        ),
        (
            (
                "R1,L1,2026-02-06,REVERSAL,,2400.00,,X1",
                "R2,L1,2026-02-07,REVERSAL,,2400.00,,R1",
            ),
            "reverses_ref",
            4,
        ),
    ],
)
def test_impossible_reversals(rows: tuple[str, ...], column: str, row_number: int) -> None:
    result = check(loans=(LOAN, replace(LOAN, 0, "L2")), postings=(POSTING, *rows))

    assert problems(result) == [("postings.csv", row_number, column)]


def test_reversing_a_broken_row_reports_only_the_broken_row() -> None:
    broken = replace(POSTING, 5, "-1")
    result = check(postings=(broken, "R1,L1,2026-02-06,REVERSAL,,2400.00,,X1"))

    assert problems(result) == [("postings.csv", 2, "amount")]


@pytest.mark.parametrize(
    ("kwargs", "column"),
    [
        ({"loans": (LOAN, LOAN)}, "loan_id"),
        ({"payments": (PAYMENT, PAYMENT)}, "payment_ref"),
        ({"postings": (POSTING, POSTING)}, "posting_ref"),
    ],
)
def test_references_must_be_unique(kwargs: dict[str, tuple[str, ...]], column: str) -> None:
    result = check(**kwargs)

    assert [(e.row, e.column) for e in result.errors] == [(3, column)]


def test_a_bad_loan_row_does_not_cascade_to_its_payments() -> None:
    result = check(loans=(replace(LOAN, 2, "-1"),))

    assert problems(result) == [("loans.csv", 2, "principal")]


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"", "is empty"),
        (b"\xff\xfe", "is not UTF-8 text"),
        (b"a\x00b", "contains null characters"),
        (b"loan_id\n", "column is missing from the header row"),
        (b"x" * (reader.MAX_BYTES + 1), "is larger than 2 MB"),
    ],
)
def test_unreadable_files_are_rejected(data: bytes, reason: str) -> None:
    result = validate_book(data, table(book.PAYMENT_COLUMNS, ()), b"", PRODUCTS)

    assert result.errors[0].reason == reason


def test_broken_quoting_is_reported() -> None:
    data = table(book.LOAN_COLUMNS, ('"L1"x,PL-24,1,1,1,2026-01-05,2026-02-05',))

    result = validate_book(data, b"", b"", PRODUCTS)

    assert result.errors[0].reason == "is not valid CSV (check the quotes)"


def test_repeated_header_column_is_rejected() -> None:
    data = table((*book.PAYMENT_COLUMNS, "amount"), ())

    result = validate_book(table(book.LOAN_COLUMNS, (LOAN,)), data, b"", PRODUCTS)

    assert ("payments.csv", 1, "amount") in problems(result)


def test_thousands_separators_show_as_extra_values() -> None:
    result = check(payments=("P1,L1,2026-02-16,11,347.15,SUCCESS",), postings=())

    assert result.errors[0].reason == "has 6 values, expected 5"


def test_excel_byte_order_mark_windows_newlines_and_blank_lines_are_fine() -> None:
    loans = b"\xef\xbb\xbf" + table(book.LOAN_COLUMNS, (LOAN, "", ",,,,,,")).replace(b"\n", b"\r\n")

    result = validate_book(
        loans, table(book.PAYMENT_COLUMNS, ()), table(book.POSTING_COLUMNS, ()), PRODUCTS
    )

    assert result.ok


def test_a_file_without_loans_is_rejected() -> None:
    assert check(loans=(), payments=(), postings=()).errors[0].reason == "has no loans"


def test_loan_and_row_limits() -> None:
    too_many_loans = tuple(replace(LOAN, 0, f"L{n}") for n in range(book.MAX_LOANS + 1))
    too_many_rows = (PAYMENT,) * (reader.MAX_ROWS + 1)

    assert "has more than 500 loans" in [e.reason for e in check(loans=too_many_loans).errors]
    assert "has more than 20,000 rows" in [e.reason for e in check(payments=too_many_rows).errors]


def test_only_the_first_hundred_errors_are_listed() -> None:
    result = check(payments=tuple(f"P{n},L1,bad,1,SUCCESS" for n in range(150)), postings=())

    assert len(result.errors) == errors.MAX_ERRORS
    assert result.error_count == 150


def test_an_allocation_of_the_loans_own_payment_is_accepted() -> None:
    assert check(postings=("X1,L1,2026-02-16,ALLOC_INTEREST,1,2400.00,P1,",)).ok


def test_shuffling_rows_changes_nothing() -> None:
    payments = (PAYMENT, "P2,L1,2026-03-05,100.00,BOUNCED")

    forward = check(payments=payments).loans[0]
    backward = check(payments=payments[::-1]).loans[0]

    assert sorted(forward.payments, key=lambda p: p.ref) == sorted(
        backward.payments, key=lambda p: p.ref
    )
