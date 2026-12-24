# LoanLens

A QA tool for lenders. It recomputes a loan book independently, compares it with what the lender's
system billed, and explains every difference before a borrower finds it.

A portfolio project. It uses synthetic data only and is not a compliance certification.

## What it does

1. Load the 200-loan sample with one click, or upload `loans.csv`, `payments.csv` and
   `postings.csv`.
2. Loans are audited in the background, one task each. One bad loan does not fail the run.
3. The dashboard shows overcharged and undercharged totals, never netted.
4. Each finding shows its arithmetic, the raw postings and, for knock-on errors, its root cause.

It detects wrong interest rates, duplicate charges, penalties billed during grace, penalties on
charges, 360-day penalty maths, misapplied payments and missing charges.

## How it fits together

```mermaid
flowchart LR
    B[Browser or API client] --> W[Django and DRF]
    W --> P[(PostgreSQL)]
    W --> R[(Redis)]
    R --> C[Celery workers]
    S[Celery beat] --> R
    C --> E[engine: pure Python]
    C --> P
```

`engine/` has no Django, database, clock or network access, and a test enforces it.

## Run it

You need Docker with Compose v2.

```sh
docker compose up --build -d     # or: make up
```

Then open <http://localhost:8000>. API docs are at <http://localhost:8000/api/v1/docs/>.

| Task | With make | Without make |
|---|---|---|
| Tests | `make test` | `docker compose run --rm --build web pytest --cov` |
| All checks | `make check` | see the `Makefile` |
| Refresh accuracy figures | `make evaluate` | `docker compose run --rm --build web python -m datagen.evaluate` |
| Stop | `make down` | `docker compose down` |

Generate your own files with `python -m datagen --loans 200 --seed 42 --error-rate 0.3`.

To put it online, see [docs/deploy.md](docs/deploy.md).

## Accuracy

Measured on three synthetic books of 200 loans with planted errors:

| Recall | Precision | Classification | False alarms on clean books |
|---|---|---|---|
| 92.8% | 100% | 97.0% | 0 |

Every undetected error was within the ₹1.00 tolerance. The generator and the auditor share
assumptions, so these figures partly show that the code agrees with itself. The hand-written
golden cases and ten loans with two interacting errors are the checks against that.

## Two hard decisions

**Telling a cause from its effects.** One misapplied payment changes later penalties and
allocations, which first showed up as dozens of separate "errors". The engine now replays the
lender's mistake: any difference that disappears once it makes the same mistake is filed under
that root cause.

**Surviving duplicate and crashed tasks.** Celery can deliver a task twice. Rather than hoping it
does not, each loan's result is unique in the database and its findings are replaced inside one
transaction, under a lock on the run. A reaper re-sends loans from runs that stop making progress.

## What it cannot do

- Fixed-rate monthly loans only: no floating rates, prepayment, restructuring, moratorium or GST.
- A wrong rate that shows on only one instalment is reported as an interest mismatch.
- Differences within the tolerance are not reported.

## Measured performance

On a development container, not a production host: the 200-loan sample reached its dashboard in
about 9 seconds, the dashboard responded in about 60 ms, and a 500-loan upload was audited in
about 18 seconds with no failed loans.
