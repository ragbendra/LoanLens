# LoanLens

[![CI](https://github.com/ragbendra/LoanLens/actions/workflows/ci.yml/badge.svg)](https://github.com/ragbendra/LoanLens/actions/workflows/ci.yml)

**LoanLens checks a lender's loan book and catches billing errors before borrowers do.**

It recalculates every loan from scratch, compares the result with what the lender's system
actually billed, and explains each difference in plain English with the arithmetic behind it.

**Live demo:** <https://loanlens-f8ag.onrender.com/>

> A portfolio project built on synthetic data. It is not a compliance certification.

![Audit dashboard showing overcharged and undercharged totals](docs/images/dashboard.png)

## Contents

- [Why it matters](#why-it-matters)
- [What it can do](#what-it-can-do)
- [Run it on your machine](#run-it-on-your-machine)
- [Audit your own files](#audit-your-own-files)
- [How the numbers are calculated](#how-the-numbers-are-calculated)
- [How it works](#how-it-works)
- [API](#api)
- [Tests and quality](#tests-and-quality)
- [Accuracy](#accuracy)
- [Configuration and deployment](#configuration-and-deployment)
- [Project structure](#project-structure)
- [Limitations](#limitations)

## Why it matters

Loan systems can get small things wrong: a penalty charged on someone who paid within the grace
period, a bounce fee billed twice, a payment applied to the wrong dues. Each mistake is small,
but it repeats across thousands of borrowers. LoanLens finds these mistakes and shows the proof.

## What it can do

| Error it detects | Example |
|---|---|
| Wrong interest rate | Loan agreed at 24%, interest billed at 26% |
| Duplicate charge | One bounced payment, two bounce fees |
| Penalty in grace period | Paid 2 days late with 3 grace days, still penalised |
| Penalty on charges | Late penalty calculated on top of a bounce fee |
| Day-count mismatch | Penalty divided by 360 days instead of 365 |
| Misallocation | Payment applied in the wrong order |
| Missing charge | Interest or a fee that should have been billed but was not |

It also:

- audits loans in the background, so one bad loan does not stop the run;
- shows **overcharged** and **undercharged** totals separately, never netted against each other;
- links knock-on errors to their **root cause**, so one mistake is not counted many times;
- lets a reviewer mark each finding and add a note, and exports the results as CSV;
- keeps versioned loan products, so old results never change when a rule is edited;
- works on phones, tablets and desktops, in light and dark themes.

![A single finding with expected amount, billed amount and the working](docs/images/finding.png)

## Run it on your machine

You only need [Docker](https://docs.docker.com/get-docker/) (with Compose v2) and Git. You do
not need to install Python, Node, PostgreSQL or Redis.

```sh
git clone https://github.com/ragbendra/LoanLens.git
cd LoanLens
docker compose up --build -d
```

The first build takes a few minutes. Then open **<http://localhost:8000>** and click
**Try sample loan book**. It creates 200 loans with planted errors and audits them.

![Landing page](docs/images/landing.png)

| What you want | Command |
|---|---|
| See the logs | `docker compose logs -f web worker` |
| Check it is healthy | open <http://localhost:8000/healthz> |
| Run the tests | `docker compose run --rm --build web pytest --cov` |
| Stop | `docker compose down` |
| Stop and delete all data | `docker compose down -v` |

If you have `make`, there are shortcuts: `make up`, `make test`, `make check`, `make down`.

**If something goes wrong**

- *Port 8000 is already in use:* stop the other program, or change `"8000:8000"` in
  `docker-compose.yml` to `"8001:8000"` and open port 8001.
- *The page has no styling:* rebuild with `docker compose up --build -d`, then hard refresh.
- *A run stays on "Waiting" or "Recomputing":* check the worker with `docker compose logs worker`.

## Audit your own files

Use the **Upload** page with three CSV files. **Use made-up data only.** Dates are `YYYY-MM-DD`,
amounts have at most 2 decimals and no thousands separators.

**`loans.csv`** (the terms of each loan)

```csv
loan_id,product_code,principal,annual_rate,tenure_months,disbursement_date,first_due_date
L1,PL-24,120000.00,24,12,2026-01-05,2026-02-05
```

**`payments.csv`** (money received; `status` is `SUCCESS` or `BOUNCED`)

```csv
payment_ref,loan_id,value_date,amount,status
P1,L1,2026-02-07,11347.15,SUCCESS
```

**`postings.csv`** (what the lender's system recorded)

```csv
posting_ref,loan_id,posting_date,type,installment_no,amount,payment_ref,reverses_ref
X1,L1,2026-02-05,INTEREST_CHARGE,1,2400.00,,
X2,L1,2026-02-07,PENAL_CHARGE,1,35.00,,
```

Set the as-of date to `2026-03-01`. LoanLens reports one finding: a ₹35.00 penalty billed even
though the borrower paid within the 3-day grace period.

Posting types: `INTEREST_CHARGE`, `PENAL_CHARGE`, `BOUNCE_FEE`, `ALLOC_INTEREST`,
`ALLOC_PRINCIPAL`, `ALLOC_PENAL`, `ALLOC_FEE`, `REVERSAL`.

Rules: `first_due_date` is one month after disbursement, on day 1 to 28. Each file can be up to
2 MB, with at most 500 loans and 20,000 rows. If any row is invalid, nothing is processed and
you see the file, row, column and reason.

To generate a larger set of test files:

```sh
docker compose run --rm web python -m datagen --loans 200 --seed 42 --error-rate 0.3 --out sample
```

It also writes `ground_truth.csv`, listing the planted errors. The `sample/` folder is ignored
by Git.

## How the numbers are calculated

The built-in product `PL-24` uses these rules. You can add your own on the **Products** page.

| Rule | Value |
|---|---|
| Repayment | Fixed monthly instalment (EMI) on the reducing balance |
| Late penalty | 24% a year on unpaid principal and interest, counted daily over 365 days |
| Grace period | 3 days |
| Bounce fee | ₹500.00 |
| Payment order | Dues first (oldest first, interest before principal), then penalty and fees |
| Tolerance | Differences up to ₹1.00 are ignored (you can change it) |

All money uses exact decimal arithmetic, never floating point. The full rules are on the
**Method** page and in the [requirements document](docs/loanlens-prd.md).

## How it works

```mermaid
flowchart LR
    U[Browser or API client] --> W[Web app<br>Django + DRF]
    W --> DB[(PostgreSQL)]
    W --> R[(Redis queue)]
    R --> C[Celery workers]
    B[Celery beat<br>scheduler] --> R
    C --> E[Calculation engine<br>pure Python]
    C --> DB
```

1. Files are validated and saved as a **run**.
2. Each loan becomes one background task.
3. The **engine** rebuilds the schedule, applies payments, works out the penalty and compares.
4. Results are saved, and the dashboard updates as loans finish.

The engine has no access to Django, the database, the clock or the network, and a test enforces
this. The same input always gives the same result.

**Two problems worth knowing about**

- *Cause or effect?* One misapplied payment changes later penalties, which can look like dozens
  of errors. LoanLens replays the lender's mistake: whatever disappears when it makes the same
  mistake is filed under that root cause.
- *Tasks that run twice or crash.* Each loan has one result, its findings are replaced in a
  single transaction, and a scheduled job re-sends loans from runs that get stuck.

**Built with** Python 3.12, Django 5.2, Django REST Framework, Celery, PostgreSQL, Redis,
HTMX, Tailwind CSS, pytest, Hypothesis and Docker.

## API

Interactive docs: <http://localhost:8000/api/v1/docs/>. All paths start with `/api/v1`.

| Method and path | What it does |
|---|---|
| `POST /runs/` | Upload the three files |
| `POST /runs/sample/` | Create a run from sample data |
| `POST /runs/{id}/start/` | Start the audit (safe to repeat) |
| `GET /runs/{id}/` | Status and progress |
| `GET /runs/{id}/summary/` | Totals and counts |
| `GET /runs/{id}/findings/` | Findings, with filters and pages |
| `GET /runs/{id}/loans/{loan_id}/` | One loan in detail |
| `GET /runs/{id}/export.csv` | Download the findings |
| `PATCH /findings/{id}/` | Set review status and note |
| `GET` or `POST /products/` | List or add product versions |
| `GET /healthz` | Database and Redis check |

There are no accounts: your data belongs to your browser session and is deleted after 24 hours.
For `POST` and `PATCH`, send the `csrftoken` cookie back in the `X-CSRFToken` header.

## Tests and quality

```sh
docker compose run --rm --build web pytest --cov
```

**259 tests**, with **98% coverage** overall and **99%** on the calculation engine. The build
fails if either drops below 95%.

| Group | Tests | What it checks | Folder |
|---|---|---|---|
| Unit | 151 | Schedule, penalty, payment order, error labels, CSV rules | `tests/unit/` |
| Integration | 62 | Pages, REST API, access control, CSRF, rate limits | `tests/integration/` |
| Background tasks | 12 | Duplicate delivery, concurrent runs, stuck-run recovery | `tests/task/` |
| Reference cases | 11 | Exact expected figures that must never drift | `tests/golden/` |
| Property-based | 5 | Rules that must hold for any random loan | `tests/property/` |
| Setup and safety | 18 | Settings, health checks, engine isolation, no floats | `tests/` |

**Reference cases** check figures to the paisa, for example:

- a ₹1,20,000 loan at 24% for 12 months gives an instalment of ₹11,347.15;
- 7 counted late days on that instalment give a ₹52.23 penalty;
- paying within the grace period gives no penalty.

**Property-based tests** (using Hypothesis) generate random loans and payments and check that:

- principal repayments add up exactly to the loan amount;
- money paid in always equals money allocated plus any advance;
- paying later never lowers the penalty;
- the order of rows in a file changes nothing;
- correct billing produces no findings.

CI runs these on every push, along with linting, type checks, a database migration check and a
Docker image build.

## Accuracy

### How it is measured

The data generator builds loan books where the right answer is known: it plants errors into
some loans and records each one. The checker then audits the files, and its findings are
compared with that record. It also audits books with no errors at all.

- **Recall:** how many planted errors were found.
- **Precision:** how many reported root causes were real errors.
- **Correct label:** of the errors found, how many were named correctly.
- **False alarms:** findings raised on error-free books.

### Results

Three books of 200 loans each (seeds 42, 1 and 7), 180 planted errors:

| Recall | Precision | Correct label | False alarms on clean books |
|---|---|---|---|
| 92.8% | 100% | 97.0% | 0 |

| Error type | Planted | Found | Labelled correctly |
|---|---|---|---|
| Duplicate charge | 10 | 10 | 10 |
| Wrong interest rate | 43 | 43 | 43 |
| Penalty in grace period | 20 | 20 | 20 |
| Penalty on charges | 20 | 13 | 9 |
| Day-count mismatch | 23 | 17 | 17 |
| Misallocation | 21 | 21 | 21 |
| Missing charge | 43 | 43 | 42 |
| **Total** | **180** | **167** | **162** |

All 13 missed errors were smaller than the ₹1.00 tolerance. A further 10 hand-written loans,
each with two errors at once, check that one mistake does not hide another.

**Read these honestly:** the generator and the checker share the same assumptions, so the scores
partly show that the code agrees with itself. They are not evidence of accuracy on real data.

To measure again after changing the engine:

```sh
docker compose run --rm --build web python -m datagen.evaluate
```

This rewrites `datagen/results.json`, which the **Accuracy** page reads. A test fails if the file
is out of date.

## Configuration and deployment

Local development works without any configuration. These environment variables matter in
production:

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Required. A long random string |
| `POSTGRES_PASSWORD` | Database password |
| `DOMAIN` | Your site's address, used by the production setup |
| `REPO_URL` | Optional link to the source code, shown in the header |

To put it online with HTTPS, follow [docs/deploy.md](docs/deploy.md). Never commit your `.env`
file.

## Project structure

```text
engine/        calculations and error checks (plain Python)
apps/
  ingestion/   CSV reading and validation
  audits/      runs and background tasks
  findings/    results, review and export
  products/    versioned loan rules
  web/         pages
  api/         REST API
datagen/       sample data and accuracy evaluation
assets/        CSS build (Tailwind)
config/        Django and Celery settings
tests/         automated tests
docs/          requirements, deployment guide, screenshots
```

## Limitations

- Fixed-rate monthly loans only. No floating rates, early repayment, restructuring,
  moratorium or GST.
- A wrong interest rate that shows on only one instalment is reported as an interest mismatch.
- Differences within the tolerance are not reported.
- It has been tested on synthetic data only.
