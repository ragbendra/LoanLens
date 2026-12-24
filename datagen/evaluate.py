"""Scores the auditor against planted errors (PRD 16.2).

    python -m datagen.evaluate      writes datagen/results.json

A planted root error is one injector on one loan, however many lines it changed.
"""

import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from apps.ingestion.book import validate_book
from datagen.generate import AS_OF, PRODUCT_CODE, RULES, GeneratedBook, generate
from engine.compare import DEFAULT_TOLERANCE, audit_loan
from engine.explain import format_inr
from engine.types import Finding, FindingCode

RESULTS = Path(__file__).with_name("results.json")
SEEDS = (42, 1, 7)
LOANS = 200
ERROR_RATE = 0.3


def _audit(book: GeneratedBook) -> dict[str, tuple[Finding, ...]]:
    result = validate_book(book.loans_csv, book.payments_csv, book.postings_csv, {PRODUCT_CODE})
    if not result.ok:
        raise ValueError(f"Generated files were rejected: {result.errors[0]}")
    return {
        loan.loan_id: audit_loan(
            loan.terms, RULES, loan.payments, loan.postings, AS_OF, DEFAULT_TOLERANCE
        ).findings
        for loan in result.loans
    }


def _percent(part: int, whole: int) -> str:
    if not whole:
        return "0.0"
    return str((Decimal(part * 100) / whole).quantize(Decimal("0.1"), ROUND_HALF_UP))


def evaluate(
    seeds: tuple[int, ...] = SEEDS, loans: int = LOANS, error_rate: float = ERROR_RATE
) -> dict[str, Any]:
    types: dict[str, dict[str, int]] = {}
    missed: list[dict[str, str]] = []
    roots_total = false_alarms = 0

    for seed in seeds:
        book = generate(loans, seed, error_rate)
        findings = _audit(book)
        roots_total += sum(f.consequence_of is None for fs in findings.values() for f in fs)
        false_alarms += sum(len(fs) for fs in _audit(generate(loans, seed, 0.0)).values())

        planted: dict[tuple[str, str], Decimal] = {}
        for truth in book.truth:
            key = truth.loan_id, truth.code
            planted[key] = max(planted.get(key, Decimal(0)), abs(truth.difference))

        for (loan_id, code), size in planted.items():
            row = types.setdefault(code, {"planted": 0, "found": 0, "labelled": 0})
            row["planted"] += 1
            reported = [f.code for f in findings[loan_id] if f.consequence_of is None]
            row["found"] += bool(reported)
            row["labelled"] += code in reported
            if code in reported:
                continue
            if reported:
                reason = f"Reported as {reported[0].label.lower()}."
            elif size <= DEFAULT_TOLERANCE:
                reason = (
                    f"The difference, {format_inr(size)}, is within the "
                    f"{format_inr(DEFAULT_TOLERANCE)} tolerance."
                )
            else:
                reason = "Not detected."
            missed.append(
                {
                    "case": f"{loan_id}, seed {seed}",
                    "planted": FindingCode(code).label,
                    "reason": reason,
                }
            )

    total = {k: sum(row[k] for row in types.values()) for k in ("planted", "found", "labelled")}
    return {
        "seeds": list(seeds),
        "loans_per_book": loans,
        "recall": _percent(total["found"], total["planted"]),
        # At most one root per planted error counts as real; any extra root is noise.
        "precision": _percent(total["found"], roots_total),
        "classification": _percent(total["labelled"], total["found"]),
        "clean_false_alarms": false_alarms,
        "types": [
            {
                "label": code.label,
                **types[code],
                "missed": types[code]["planted"] - types[code]["found"],
            }
            for code in FindingCode
            if code in types
        ],
        "total": {**total, "missed": total["planted"] - total["found"]},
        "missed": missed,
    }


def render(results: dict[str, Any]) -> str:
    return json.dumps(results, indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    RESULTS.write_text(render(evaluate()), encoding="utf-8")
    print(f"Wrote {RESULTS}")


if __name__ == "__main__":
    main()
