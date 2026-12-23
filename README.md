# LoanLens

A QA tool for lenders. It recomputes a loan book, compares the result with what the lender’s system billed, and explains each difference.

**Status:** early build. Milestones M0 (project setup) and M1 (first demo) are in place. This is a learning and portfolio project, not a compliance-certified product. **Use synthetic data only.**

## What works today

**Calculation engine** (pure Python, no Django imports)
- Fixed-rate, reducing-balance EMI schedule. The last installment closes the loan at exactly 0.00.
- Payment allocation: dues oldest first (interest, then principal), then penalties. Excess is held as an advance.
- Late penalty on unpaid principal and interest, after a grace period, on a 365-day year.
- All money is `Decimal`, rounded half-up.

**Findings** for interest and late-penalty charges

| Finding | Meaning |
|---|---|
| Penalty in grace period | A penalty was billed although no day counted |
| Missing charge | The lender billed nothing, or too little |
| Interest mismatch | Billed interest is higher than the schedule |
| Penalty mismatch | Any other penalty difference |

Each finding shows expected, billed, difference, severity (High from ₹500, Medium from ₹50, otherwise Low) and a plain-English explanation.

**CSV upload**
- Three files: loans, payments and postings.
- All-or-nothing validation that reports file, row, column and reason.
- Limits: 2 MB per file, 500 loans, 20,000 rows.
- Reversed postings are left out of the comparison.
- Uploads are audited within the request and not stored.

**Web page**
- Upload form with a selectable as-of date and tolerance (default ₹1.00).
- Results with overcharged and undercharged totals, never netted.
- Built with Django templates, HTMX and Tailwind.

**Engineering**
- Docker Compose (web, PostgreSQL, Redis) and a Makefile.
- GitHub Actions: lint, format, type check, migrations check, tests, engine coverage gate (95%) and image build.
- pytest unit, golden, integration and Hypothesis property tests, plus a test that keeps Django out of the engine.
- `/healthz` checks the database and Redis.

## Run it

You need Docker with Compose.

```bash
git clone https://github.com/ragbendra/LoanLens.git
cd LoanLens
make up        # or: docker compose up --build -d --wait
```

Open http://localhost:8000. Stop with `make down`. The default settings are for local development only.

| Command | Does |
|---|---|
| `make test` | Tests with coverage |
| `make lint` | Ruff lint and format check |
| `make typecheck` | mypy |
| `make check` | All checks |

## Try it

Save these three files, upload them and set the as-of date to `2026-02-28`.

`loans.csv`
```csv
loan_id,product_code,principal,annual_rate,tenure_months,disbursement_date,first_due_date
L001,PL-24,120000.00,24,12,2026-01-05,2026-02-05
```

`payments.csv`
```csv
payment_ref,loan_id,value_date,amount,status
P001,L001,2026-02-07,11347.15,SUCCESS
```

`postings.csv`
```csv
posting_ref,loan_id,posting_date,type,installment_no,amount,payment_ref,reverses_ref
T001,L001,2026-02-05,INTEREST_CHARGE,1,2400.00,,
T002,L001,2026-02-07,PENAL_CHARGE,1,35.00,,
```

Expected result: one **Penalty in grace period** finding, overcharged by ₹35.00.

The one built-in product is `PL-24`: 24% penal rate and 3 grace days.

## Project layout

```
engine/          calculation and classification, pure Python
apps/ingestion/  CSV reading and validation
apps/web/        views, forms, report, templates
config/          Django settings
assets/          Tailwind and HTMX build
tests/           unit, golden, property, integration
```

## Current limitations

- Only interest and penalty charges are compared. Allocation and bounce-fee postings are validated but not yet compared.
- Bounce fees are not calculated.
- Nothing is saved to the database yet. PostgreSQL and Redis are set up for later milestones.
- There is no sample-data button and no live demo.

## Roadmap

| Milestone | Scope |
|---|---|
| M2 | Bounce fees, full allocation checks, remaining classifiers |
| M3 | Celery workers, run states, idempotency, stuck-run recovery |
| M4 | Dashboard and loan timeline |
| M5 | Data generator, accuracy evaluation, root-cause linking |
| M6 | REST API, security hardening, deployment |

## License

MIT. See [LICENSE](LICENSE).
