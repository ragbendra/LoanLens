"""One cause, one root finding; independent mistakes stay separate (PRD 7.3)."""

from datetime import date
from decimal import Decimal

from datagen.generate import AS_OF, RULES, generate
from engine.compare import LoanAudit, audit_loan
from engine.types import (
    Component,
    Finding,
    FindingCode,
    LoanTerms,
    Payment,
    PaymentStatus,
    Posting,
    PostingType,
    ProductRules,
)

D = Decimal
TERMS = LoanTerms(D("1000.00"), D("0"), 3, date(2026, 1, 5))
RULES_500 = ProductRules(D("24"), 3, bounce_fee=D("500.00"))


def audit(payments: list[Payment], postings: list[Posting], as_of: date) -> LoanAudit:
    return audit_loan(TERMS, RULES_500, payments, postings, as_of)


def roots(findings: tuple[Finding, ...]) -> list[Finding]:
    return [f for f in findings if f.consequence_of is None]


def test_a_fee_on_an_installment_not_yet_due_is_still_checked() -> None:
    payments = [
        Payment("P0", date(2026, 1, 5), D("333.33")),
        Payment("B1", date(2026, 1, 20), D("333.33"), PaymentStatus.BOUNCED),
    ]
    billed = Posting("F", date(2026, 1, 20), PostingType.BOUNCE_FEE, D("900.00"), 2)

    result = audit(payments, [billed], date(2026, 1, 25))

    (fee,) = [f for f in result.findings if f.component is Component.FEE]
    assert (fee.installment_no, fee.difference) == (2, D("400.00"))


def test_money_applied_from_a_bounced_payment_is_flagged() -> None:
    bounced = Payment("B1", date(2026, 1, 5), D("333.33"), PaymentStatus.BOUNCED)
    postings = [
        Posting("A", date(2026, 1, 5), PostingType.ALLOC_PRINCIPAL, D("333.33"), 1, "B1"),
        Posting("F", date(2026, 1, 5), PostingType.BOUNCE_FEE, D("500.00"), 1),
    ]

    result = audit([bounced], postings, date(2026, 1, 25))

    (root,) = roots(result.findings)
    assert root.code is FindingCode.MISALLOCATION
    assert "bounced, so no money arrived" in root.explanation
    # The penalty the lender never charged follows from believing it was paid.
    assert any(f.component is Component.PENAL for f in result.findings if f is not root)


def test_each_planted_error_has_exactly_one_root() -> None:
    book = generate(loans=60, seed=42, error_rate=0.5)
    from apps.ingestion.book import validate_book

    loans = validate_book(book.loans_csv, book.payments_csv, book.postings_csv, {"PL-24"}).loans
    planted = {t.loan_id: t.code for t in book.truth}
    linked = 0
    for loan in loans:
        findings = audit_loan(loan.terms, RULES, loan.payments, loan.postings, AS_OF).findings
        linked += sum(f.consequence_of is not None for f in findings)
        for finding in findings:
            if finding.consequence_of is not None:
                assert findings[finding.consequence_of].consequence_of is None
        if findings and planted[loan.loan_id] in ("RATE_MISMATCH", "MISALLOCATION"):
            assert [f.code for f in roots(findings)] == [planted[loan.loan_id]]
    assert linked > 0


def test_an_unrelated_error_is_not_swallowed_by_a_wrong_rate() -> None:
    terms = LoanTerms(D("120000.00"), D("24"), 12, date(2026, 2, 5))
    postings = [
        Posting("I1", date(2026, 2, 5), PostingType.INTEREST_CHARGE, D("2600.00"), 1),
        Posting("I2", date(2026, 3, 5), PostingType.INTEREST_CHARGE, D("2406.15"), 2),
        Posting("N1", date(2026, 2, 7), PostingType.PENAL_CHARGE, D("35.00"), 1),
    ]
    payments = [
        Payment("P1", date(2026, 2, 5), D("11347.15")),
        Payment("P2", date(2026, 3, 5), D("11347.15")),
    ]

    findings = audit_loan(terms, RULES_500, payments, postings, date(2026, 3, 10)).findings

    assert sorted(f.code.value for f in roots(findings)) == ["PENAL_IN_GRACE", "RATE_MISMATCH"]
