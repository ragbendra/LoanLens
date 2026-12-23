# LoanLens

A QA tool for lenders. It recomputes a loan book, compares the result with what the lender’s system billed, and explains each difference.

**Status:** in development. This is a learning and portfolio project, not a compliance-certified product. **Use synthetic data only.**

## What works today

### Calculation engine (pure Python, no Django imports)
- Fixed-rate, reducing-balance EMI schedule. The last installment closes the loan at exactly 0.00.
- Payment allocation in two orders: dues then charges, or charges first. Excess is held as an advance.
- Late penalty on unpaid principal and interest, after a grace period, on a 365-day year.
- One bounce fee for each bounced payment.
- All money is `Decimal`, rounded half-up.

### Findings
Interest, penalty and bounce-fee charges are compared, and so are allocations when the postings file has allocation lines for the loan.

| Finding | Meaning |
|---|---|
| Duplicate charge | The same charge was posted more often than expected |
| Wrong interest rate | One other rate reproduces the billed interest |
| Interest mismatch | Any other excess interest |
| Penalty in grace period | A penalty was billed although no day counted |
| Penalty on charges | The penalty base wrongly included charges |
| Day-count mismatch | The penalty follows a different day count |
| Penalty mismatch | Any other excess penalty |
| Misallocation | A payment was applied to the wrong dues |
| Missing charge | The lender billed nothing, or too little |
| Unexplained | A difference no other rule accounts for |

Each finding shows expected, billed, difference, severity and a plain-English explanation.

### Audit runs
- One Celery task per loan, with Redis as the broker.
- A task delivered twice still gives one result per loan.
- One failing loan is recorded and does not stop the run.
- Stuck runs are re-dispatched, and marked failed after three attempts.
- Run progress is shown on screen while loans are processed.

### Web app
- **Sample book:** 200 generated loans with planted errors, audited in one click.
- **Upload:** three CSV files with all-or-nothing validation that reports file, row, column and reason. Limits: 2 MB per file, 500 loans, 20,000 rows.
- **Dashboard:** overcharged, undercharged and misallocated totals, a breakdown by finding type, and filters.
- **Loan and finding views:** the schedule and the working behind each difference.
- **Review:** mark a finding confirmed, false positive or explained, and add a note.
- **Export:** findings as CSV, protected against spreadsheet formula injection.
- **Loan products:** versioned rules (penal rate, grace days, bounce fee, allocation order). Old runs keep their version.
- **Method page:** how the numbers are computed and what the tool cannot tell you.

There are no accounts. Each browser session gets its own workspace for 24 hours, after which it is deleted with its data. Uploaded files are not kept; the parsed rows are.

## Run it

You need Docker with Compose.

```bash
git clone https://github.com/ragbendra/LoanLens.git
cd LoanLens
make up        # or: docker compose up --build -d --wait
```

Open http://localhost:8000 and try the sample book. Stop with `make down`. Compose starts the web app, a worker, the scheduler, PostgreSQL and Redis. The default settings are for local development only.

| Command | Does |
|---|---|
| `make test` | Tests with coverage |
| `make lint` | Ruff lint and format check |
| `make typecheck` | mypy |
| `make check` | All checks |

## Try your own files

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

Expected result: one **Penalty in grace period** finding, overcharged by ₹35.00. The built-in product `PL-24` has a 24% penal rate, 3 grace days and a ₹500 bounce fee.

## Generate test data

```bash
python -m datagen --loans 200 --seed 42 --error-rate 0.3 --out sample
```

This writes the three CSV files and `ground_truth.csv`, which lists the planted errors.

## Project layout

```
engine/          calculation and classification, pure Python
apps/ingestion/  CSV reading and validation
apps/audits/     runs, loans and Celery tasks
apps/findings/   findings, review, summary and export
apps/products/   workspaces and versioned loan rules
apps/web/        views and templates
datagen/         synthetic loan books with planted errors
config/          Django and Celery settings
tests/           unit, golden, property, task, integration
```

## Current limitations

- Knock-on errors are not yet linked to their root cause, so each is listed separately.
- Detection accuracy has not been measured against the generator’s ground truth.
- There is no REST API.
- Floating rates, prepayment, restructuring, moratoriums and tax are not modelled.
- There is no live demo yet.

## Roadmap

- Root-cause linking and accuracy evaluation
- REST API and security hardening
- Deployment

## License

MIT. See [LICENSE](LICENSE).
