# LoanLens: Product Requirements Document

**A QA tool for lenders: it recomputes a loan book and catches billing errors before borrowers do.**

Owner: Raghabendra · Version 1.0 · 22 December 2026 · Status: ready to build

"LoanLens" is a working name. Check it for clashes before publishing.

---

## 0. How to use this document

- Give your AI tool this whole file as context, then build **one milestone at a time** (section 17).
- **MUST** is required. **SHOULD** is expected if it doesn't delay the milestone. **LATER** is out of scope.
- Section 6 (calculation rules) is the source of truth. If code and section 6 disagree, the code is wrong or you change section 6 on purpose and log why (section 19).
- Never let the AI tool "fix" a failing golden test by editing the expected number.

---

## 1. Problem, users, goals

### 1.1 Problem
A lender's system bills interest, penalties and fees, and allocates each payment across what is owed. Bad configuration, rounding, duplicate jobs or wrong allocation order produce wrong balances. These surface as borrower complaints, reversals and compliance risk.

### 1.2 Solution
Upload loan terms, payments received and what the lender's system posted. LoanLens independently recomputes what **should** have happened, compares the two, and explains each difference.

### 1.3 Users

| User | Wants |
|---|---|
| Ops / QA analyst | Find wrong accounts and know why |
| Product manager | Define a loan product's rules without code |
| Reviewer (hiring engineer) | Understand it in 60 seconds and inspect the engineering |

The third user is real. Design for them.

### 1.4 Goals
1. A visitor sees real findings within 3 clicks and no signup.
2. Every finding shows the arithmetic behind it.
3. Accuracy is measured on planted errors and published, including misses.
4. You can explain every design decision without notes.

### 1.5 Non-goals
Loan origination, disbursal, real payment or bureau integrations, floating rates, prepayment, restructuring, moratoriums, GST, PDF parsing, AI/LLM features, multiple currencies, real borrower data.

### 1.6 Positioning, stated honestly
Reconciliation and audit tools already exist. This is a focused slice built to show engineering judgment. Never claim it is novel or compliance-certified.

---

## 2. Glossary

| Term | Meaning |
|---|---|
| LOS / LMS | Loan origination system / loan management system |
| EMI | Equated monthly instalment |
| Installment | One scheduled due: principal part plus interest part |
| Allocation | How one payment is split across dues |
| Penal charge | Charge for late payment, separate from interest |
| Bounce | A payment attempt that failed |
| Value date | When money actually moved |
| Posting date | When the system recorded it |
| As-of date | The date the audit calculates up to |
| DPD | Days past due |
| Finding | One difference between expected and lender figures |

---

## 3. User flows

### 3.1 Demo flow (most important)
1. Landing page. Click **Try sample loan book**.
2. A run starts; a progress bar shows loans processed.
3. Dashboard: loans checked, loans with errors, amount overcharged, amount undercharged.
4. Click a loan. See a timeline with the bad entry highlighted.
5. Click the finding. See expected vs actual and the calculation.

### 3.2 Real flow
1. Pick or create a loan product.
2. Upload `loans.csv`, `payments.csv`, `postings.csv`.
3. Validation report. Any error blocks the run; show file, row, column, reason.
4. Choose as-of date and tolerance. Start.
5. Review findings. Mark each **Confirmed**, **False positive** or **Explained**, with a note.
6. Export findings as CSV.

### 3.3 Run states
```mermaid
stateDiagram-v2
    [*] --> UPLOADED
    UPLOADED --> VALIDATING
    VALIDATING --> REJECTED
    VALIDATING --> READY
    READY --> RUNNING
    RUNNING --> COMPLETED
    RUNNING --> COMPLETED_WITH_ERRORS
    RUNNING --> FAILED
```
Illegal transitions MUST raise. Transitions happen in one service function, never by assigning `status` elsewhere.

---

## 4. Functional requirements

| ID | Priority | Requirement |
|---|---|---|
| F1 | MUST | Load sample data and run with one click |
| F2 | MUST | Upload three CSVs with full validation before processing |
| F3 | MUST | Compute expected schedule, charges and allocations per loan |
| F4 | MUST | Compare and create typed findings |
| F5 | MUST | Process loans asynchronously with progress |
| F6 | MUST | Dashboard with totals, filters by type and severity, search by loan ID |
| F7 | MUST | Loan detail with timeline and calculation trace |
| F8 | MUST | One failing loan doesn't fail the run |
| F9 | SHOULD | Product rules editable in UI, versioned |
| F10 | SHOULD | Finding review status and notes |
| F11 | SHOULD | CSV export |
| F12 | SHOULD | Accuracy page showing latest evaluation results |
| F13 | SHOULD | REST API with OpenAPI docs |
| F14 | LATER | Compare two product versions on the same book |

**Acceptance examples**
- F2: a row with a negative amount rejects the whole upload and names the row.
- F5: delivering the same task twice leaves identical results.
- F7: every expected amount can be expanded to show its inputs and formula.
- F9: editing a product never changes the result of a finished run.

---

## 5. Input files

UTF-8, comma-separated, header row required, dates `YYYY-MM-DD`, amounts with at most 2 decimals, no thousands separators. Limits: 2 MB per file, 500 loans, 20,000 rows.

### 5.1 `loans.csv`
| Column | Rule |
|---|---|
| loan_id | unique, max 40 chars |
| product_code | must exist |
| principal | > 0 |
| annual_rate | percent, 0 to 100 (the **contracted** rate) |
| tenure_months | 1 to 360 |
| disbursement_date | date |
| first_due_date | exactly one calendar month after disbursement; day of month 1 to 28 |

### 5.2 `payments.csv` (what actually happened with money)
| Column | Rule |
|---|---|
| payment_ref | unique |
| loan_id | exists |
| value_date | on or after disbursement |
| amount | > 0 |
| status | `SUCCESS` or `BOUNCED` |

### 5.3 `postings.csv` (what the lender's system did)
| Column | Rule |
|---|---|
| posting_ref | unique |
| loan_id | exists |
| posting_date | date |
| type | `INTEREST_CHARGE`, `PENAL_CHARGE`, `BOUNCE_FEE`, `ALLOC_INTEREST`, `ALLOC_PRINCIPAL`, `ALLOC_PENAL`, `ALLOC_FEE`, `REVERSAL` |
| installment_no | 1 to tenure (required except REVERSAL) |
| amount | > 0 |
| payment_ref | required for `ALLOC_*` |
| reverses_ref | required for `REVERSAL`; must exist and not already be reversed |

A reversed posting and its reversal both drop out of the comparison but stay visible in the timeline.

---

## 6. Calculation rules (source of truth)

All money is `Decimal`. Never use `float`. Round to 2 places with `ROUND_HALF_UP` only where this section says.

### 6.1 Schedule
Fixed rate, reducing balance, monthly rest.

- `r = annual_rate / 1200`
- `EMI = round(P × r × (1+r)^n / ((1+r)^n − 1))`; if `r = 0`, `EMI = round(P / n)`
- Each month: `interest = round(opening × r)`, `principal = EMI − interest`
- Last installment: `principal = remaining balance`, so the schedule closes at exactly 0.00
- Before the last installment, principal never exceeds the remaining balance (matters only for tiny loans)

Interest is fixed by the schedule. Paying late does not change it; lateness is handled only by penal charges.

### 6.2 Golden case G1
P = 120000.00, rate 24%, 12 months, disbursed 2026-01-05, first due 2026-02-05.

EMI = **11347.15**

| # | Principal | Interest | EMI | Closing |
|---|---|---|---|---|
| 1 | 8947.15 | 2400.00 | 11347.15 | 111052.85 |
| 2 | 9126.09 | 2221.06 | 11347.15 | 101926.76 |
| 3 | 9308.61 | 2038.54 | 11347.15 | 92618.15 |
| 4 | 9494.79 | 1852.36 | 11347.15 | 83123.36 |
| 5 | 9684.68 | 1662.47 | 11347.15 | 73438.68 |
| 6 | 9878.38 | 1468.77 | 11347.15 | 63560.30 |
| 7 | 10075.94 | 1271.21 | 11347.15 | 53484.36 |
| 8 | 10277.46 | 1069.69 | 11347.15 | 43206.90 |
| 9 | 10483.01 | 864.14 | 11347.15 | 32723.89 |
| 10 | 10692.67 | 654.48 | 11347.15 | 22031.22 |
| 11 | 10906.53 | 440.62 | 11347.15 | 11124.69 |
| 12 | 11124.69 | 222.49 | 11347.18 | 0.00 |

Total interest = **16165.83**

### 6.3 Penal charge
Product settings: `penal_rate` (annual percent), `grace_days`.

- Base: unpaid principal + interest of one installment. **Never** includes penal charges or fees.
- Day `d` counts if `d ≥ due_date + grace_days + 1` and that installment has an unpaid amount at the **end** of day `d`.
- Daily = `unpaid × penal_rate / 100 / 365` (365 even in leap years)
- Sum unrounded across days and round the running total per installment. Penalty payable on a date = rounded total to that date minus penalty already paid.
- No interest or penalty is ever charged on a penal charge.

The last two rules about not compounding follow RBI's direction that penal charges are not capitalised. The formula, rate and grace period are **this product's choices**, not regulation.

**Golden case G2:** G1 loan, penal rate 24%, grace 3 days. Installment 1 (due 2026-02-05) paid in full on 2026-02-16. Counted days: Feb 9 to Feb 15 = 7.
`11347.15 × 0.24 / 365 × 7` = **52.23**

**Golden case G3:** same, paid on 2026-02-08 (within grace) = **0.00**

### 6.4 Bounce fee
Each `BOUNCED` payment creates exactly one fee of `bounce_fee`, attached to the oldest unpaid installment whose due date is on or before the value date (else the next due). A bounced payment moves no money. The fee is compared whenever the bounce value date is on or before as-of, even if its installment falls due later.

### 6.5 Allocation
Default order, config name `DUES_THEN_CHARGES`:

1. For each due installment, oldest first: interest, then principal.
2. Then penal charges, oldest first.
3. Then fees, oldest first.

Alternative `CHARGES_FIRST`: penal, fees, then dues.

- Payments on the same date are processed in `payment_ref` order.
- Excess over everything due is held as an **advance** and applied on the next due date.
- For penal calculation, a payment reduces the balance on its value date.
- When a payment settles charges, only penal accrued up to the day before the value date is payable.

### 6.6 As-of date
Only installments due on or before as-of are compared (bounce fees follow 6.4). Penal on still-unpaid installments accrues through as-of.

### 6.7 Tolerance
Default ₹1.00 per (loan, installment, component). Differences at or below it are not findings. Record the tolerance on the run.

---

## 7. Comparison and classification

### 7.1 Unit of comparison
`(loan, installment, component)` for charges, and `(loan, payment, installment, component)` for allocations.

### 7.2 Finding types
| Code | Detection |
|---|---|
| `DUPLICATE_CHARGE` | More live postings of one charge type than expected, with matching amounts |
| `RATE_MISMATCH` | Interest differs, and a single other rate reproduces all of the lender's interest lines |
| `PENAL_IN_GRACE` | Penal posted where expected is 0 and payment was within grace |
| `PENAL_ON_PENAL` | Lender penal reproduced only by adding charges to the base |
| `DAY_COUNT_MISMATCH` | Lender penal reproduced using 360 instead of 365 |
| `MISALLOCATION` | Allocation differs from product order |
| `MISSING_CHARGE` | Expected charge absent or short (lender undercharged) |
| `INTEREST_MISMATCH` | Interest differs, rate inference fails |
| `PENAL_MISMATCH` | Other penal difference |
| `UNEXPLAINED` | Anything left |

Run classifiers in the order above. `MISSING_CHARGE` comes before the two general mismatch codes so that they do not claim shortfalls. The first match claims the difference. Each classifier is its own class with `matches(diff, context)`; adding one must not require editing others.

**Golden case G4:** for G2, a lender using a 360-day basis posts **52.95**. The 0.72 difference is below the default tolerance, so no finding at ₹1.00. At tolerance ₹0.50 it is `DAY_COUNT_MISMATCH`. This is a real trade-off: explain it.

### 7.3 Root cause vs knock-on effects
One misallocation can create several later penal differences. Reporting all of them as separate errors is noise.

- Re-run the engine using the **lender's** allocation.
- If a later penal difference disappears, mark it `consequence_of` the misallocation finding.
- Dashboard counts root causes; consequences nest under them.

The same applies to `RATE_MISMATCH`: re-run using the lender's charges, and mark later allocation and penalty differences it explains as `consequence_of` the rate finding.

This is the most interesting design decision in the project. Test it heavily.

### 7.4 Severity
By absolute rupee impact per loan: HIGH ≥ 500, MEDIUM ≥ 50, LOW otherwise. `DUPLICATE_CHARGE` and `PENAL_ON_PENAL` are at least MEDIUM.

### 7.5 Money totals
Report **overcharged** and **undercharged** separately. Never net them. Count an amount once: a root cause's total includes its consequences. Moving money between components is not itself over or undercharging: a `MISALLOCATION` adds 0 to both totals, shows the amount moved (which sets its severity), and only its consequences count.

---

## 8. Architecture

```mermaid
flowchart LR
    B[Browser] --> W[Django + DRF]
    W --> P[(PostgreSQL)]
    W --> R[(Redis)]
    R --> C[Celery workers]
    S[Celery beat] --> R
    C --> E[engine: pure Python]
    C --> P
```

**Stack:** Python 3.12+, current Django LTS, DRF, Celery, Redis, PostgreSQL, HTMX, Tailwind (compiled), Chart.js, pytest, Hypothesis, Playwright, Docker Compose, GitHub Actions. Let your AI tool pin current compatible versions, then verify them yourself.

### 8.1 Layout
```
loanlens/
  engine/          # NO Django imports
    schedule.py  penal.py  allocation.py  compare.py
    classifiers/   types.py
  apps/
    products/  ingestion/  audits/  findings/  web/  api/
  datagen/         # fake loans and planted errors
  evaluation/      # scores findings against ground truth
  tests/
  docker-compose.yml  Makefile  README.md
```

**Rules**
- `engine/` takes plain dataclasses and returns plain dataclasses. No database, clock or network access.
- `as_of_date` is always passed in. No `date.today()` inside the engine.
- Views are thin. Business logic lives in service functions.
- A test MUST fail if `engine/` imports `django`.

---

## 9. Data model

All money `NUMERIC(14,2)`. All tables have `id`, `created_at`.

| Table | Key fields | Constraints |
|---|---|---|
| Workspace | session_key, expires_at | |
| Product | workspace, code, name | unique (workspace, code) |
| ProductVersion | product, version, penal_rate, grace_days, bounce_fee, allocation_order | unique (product, version); immutable |
| AuditRun | workspace, status, as_of, tolerance, total_loans, done_loans, failed_loans, redispatch_count, last_progress_at, input_hash | status is a constrained enum |
| Loan | run, loan_ref, product_version, principal, annual_rate, tenure, dates | unique (run, loan_ref) |
| Payment | loan, ref, value_date, amount, status | unique (loan, ref) |
| Posting | loan, ref, date, type, installment_no, amount, payment_ref, reverses_ref | unique (loan, ref) |
| LoanResult | run, loan, state, expected_schedule (JSONB), trace (JSONB), error | **unique (run, loan)** |
| Finding | result, code, severity, installment_no, payment_ref (nullable), component, expected, actual, difference, explanation, parent, review_status, note | index (result, code), (severity) |

Loans, payments and postings belong to a run. That duplicates data across runs, deliberately: a finished run stays reproducible.

---

## 10. Background processing

1. `validate_run(run_id)` parses all files. Insert rows in one transaction, all or nothing.
2. `start_run` moves READY → RUNNING and dispatches one `audit_loan(run_id, loan_id)` per loan using `transaction.on_commit`.
3. `audit_loan`: load loan, call engine, then in one transaction: lock the run row (`select_for_update`), upsert `LoanResult`, replace its findings, recount done and failed, finalise if all are accounted for.
4. Beat task every minute: runs in RUNNING with no progress for 5 minutes get missing loans re-dispatched, at most 3 times, then FAILED.

**Settings:** `acks_late=True`, `task_reject_on_worker_lost=True`, soft time limit 30 s, retry with backoff only for transient database or broker errors. A calculation error is recorded on the loan, never retried.

**Idempotency:** guaranteed by the unique constraint plus replace-in-transaction, not by hoping tasks run once.

**Known trade-off:** locking the run row serialises the final write of each loan. Fine at 500 loans. Measure it, and be ready to explain what you'd change at 500,000.

---

## 11. API

Base `/api/v1/`. Scoped to the caller's workspace; another workspace's object returns 404.

| Method | Path | Purpose |
|---|---|---|
| POST | `/runs/` | multipart upload |
| POST | `/runs/sample/` | create run from sample data |
| GET | `/runs/{id}/` | status and progress |
| POST | `/runs/{id}/start/` | start; repeat calls return current state |
| GET | `/runs/{id}/summary/` | dashboard totals |
| GET | `/runs/{id}/findings/` | filter `code`, `severity`, `loan`; paginated |
| GET | `/runs/{id}/loans/{loan_ref}/` | schedule, timeline, trace |
| PATCH | `/findings/{id}/` | review status and note |
| GET | `/runs/{id}/export.csv` | export |
| GET, POST | `/products/` | list, create version |
| GET | `/healthz` | database and Redis checks |

Error shape: `{"error": {"code": "VALIDATION_FAILED", "message": "...", "details": [{"file": "...", "row": 4, "column": "amount", "reason": "..."}]}}`

Money is serialised as strings.

---

## 12. UI and visual design

### 12.1 Direction
A calm, precise audit instrument. Dense where data is, spacious elsewhere. No stock illustrations, no gradient blobs, no fake testimonials.

### 12.2 Tokens
| Token | Light | Dark |
|---|---|---|
| background | #F7F7F4 | #101312 |
| surface | #FFFFFF | #181D1B |
| text | #17201C | #E7ECE9 |
| muted | #5E6B65 | #94A29B |
| accent | #0F6B50 | #4CC29C |
| overcharge | #B42318 | #FF8A7E |
| undercharge | #9A6700 | #E8B84A |
| border | #E2E4DF | #2B322F |

Font: IBM Plex Sans; IBM Plex Mono with tabular figures for money. Format as ₹1,20,000.00 (Indian grouping). Radius 8px. Spacing on a 4px grid.

### 12.3 Screens

**Landing**
```
 LoanLens                                   Method · Accuracy · Code
 Catch billing errors before your borrowers do.
 Recomputes every loan and shows exactly where the numbers differ.
 [ Try sample loan book ]   Upload your own
 ── preview of one real finding: expected vs billed ──
```

**Dashboard**
```
 Run #12 · as of 2026-12-01 · tolerance ₹1.00
 [Loans checked] [With errors] [Overcharged ₹] [Undercharged ₹]
 [Bar: findings by type]          [Bar: rupee impact by type]
 Filters: type ▾  severity ▾  search loan
 Loan    Type              Expected   Billed    Diff    Severity
```

**Loan detail (the showpiece)**
```
 L0042 · ₹1,20,000 · 24% · 12 months
 Timeline:  ●──●──▲──●──○──○     ▲ = finding
 Installment table, expandable rows
 Side drawer: finding → plain-English cause → formula with numbers
              → raw postings → Confirm / False positive / Explained
```

**Also:** upload page with per-file validation results, progress view (HTMX polling every 2 s, stops on a final state), product editor, method page, accuracy page.

### 12.4 States and accessibility
- Every data view has loading, empty, error and partial-failure states.
- Colour is never the only signal: add icon and label.
- Keyboard reachable, visible focus, WCAG AA contrast, `aria-live` on progress.
- Usable at 360px width; tables scroll inside their container.
- Respect `prefers-reduced-motion`.

### 12.5 Explanation text
Built from templates, not an LLM:
> Penalty billed during the grace period. Installment 3 was due 5 Apr and paid 7 Apr. Grace is 3 days, so expected penalty is ₹0.00. Billed ₹35.00.

---

## 13. Security and limits

- Public demo states **"Use synthetic data only"** above the upload.
- Workspaces expire after 24 hours; a beat task deletes them.
- Check size and row limits before parsing. Never trust the file extension or content type.
- Escape CSV cells starting with `=`, `+`, `-`, `@`, tab or carriage return on export.
- CSRF on all browser writes. API uses session auth. DRF only enforces CSRF for logged-in users and there is no signup, so enforce it explicitly for anonymous sessions and test it.
- Rate limit uploads and run starts per IP and session.
- `DEBUG=False`, secrets from environment, secure cookies, HTTPS.
- Don't store uploaded files after parsing. Don't log row contents.

---

## 14. Non-functional requirements

These are targets to **measure**, not claims to publish until measured.

| Area | Target |
|---|---|
| Sample run (200 loans) | under 30 s |
| Dashboard response | under 500 ms |
| 500-loan run | completes without error on the demo host |
| Reproducibility | same input gives identical findings |
| Observability | JSON logs with run_id, loan_id, duration |

---

## 15. Testing

### 15.1 Layers
| Layer | Covers |
|---|---|
| Unit | every rule in section 6, every classifier |
| Golden | G1 to G4, plus at least 6 more you calculate by hand in a spreadsheet |
| Property (Hypothesis) | invariants below |
| Integration | upload → run → findings on real PostgreSQL |
| Task | duplicate delivery, mid-task crash, one poisoned loan |
| Concurrency | parallel workers finalise a run exactly once; double-click start |
| API | permissions, validation, pagination |
| End to end | Playwright: sample button → dashboard → finding |

### 15.2 Invariants
1. Schedule principal sums to the disbursed principal.
2. Money allocated plus advance equals successful payments.
3. No component is ever paid more than it is owed.
4. A later payment date never gives a lower penalty.
5. All payments within grace gives zero penalty.
6. Auditing postings generated from the correct engine gives zero findings.
7. Shuffling CSV row order changes nothing.

### 15.3 Gates
CI runs lint (ruff), type check (mypy on `engine/`), tests and migrations check. Engine branch coverage ≥ 95%. Coverage shows what ran, not what's correct; golden cases do that job.

---

## 16. Data generator and evaluation

### 16.1 Generator
`datagen --loans 200 --seed 42 --error-rate 0.3`

- Borrower behaviours: on time, late within grace, late beyond grace, partial, advance, bounced, missed.
- Produces clean postings, then **injects** errors: wrong rate, duplicate fee, penalty in grace, penalty on penalty, 360-day basis, misallocation, missing charge.
- Writes `ground_truth.csv`, which the auditor never reads.

### 16.2 Metrics
- **Recall:** planted root errors found.
- **Precision:** reported root findings that are real.
- **Classification accuracy:** found errors given the right code.
- **Clean-book false alarms:** must be zero.

Report per error type, over several seeds, and include undetected cases with reasons (for example, below tolerance).

### 16.3 The circularity problem
The generator and auditor share assumptions, so a high score partly shows the code agrees with itself. Mitigate:
- Write injectors so they edit postings directly and never call classifier code.
- Check the engine against your hand-worked golden cases.
- Hand-craft 10 adversarial loans containing two interacting errors.
- State this limitation on the accuracy page. An interviewer will respect it.

---

## 17. Milestones

Each ends with passing tests and a commit.

| # | Deliverable | Done when |
|---|---|---|
| M0 | Repo, Docker Compose, CI | `make up` and `make test` work on a clean machine |
| M1 | **First demo:** schedule, payments, penal; one upload page; findings table for interest and late penalty | G1 to G3 pass; a planted error shows on screen |
| M2 | Full allocation, bounce fee, all classifiers | G4 and invariants pass |
| M3 | Celery, run states, idempotency, reaper | crash and duplicate-delivery tests pass |
| M4 | Dashboard, loan timeline, drawer, design tokens | demo flow takes 3 clicks |
| M5 | Generator, evaluation, root-cause linking | accuracy page shows real numbers |
| M6 | API, security, deploy, README, video | a stranger can use the live link |

The sample-data generator from M5 is built before M4, which needs it. F9 (product editor), F10 (review notes) and F11 (CSV export) are built after evaluation and before the API.

**M1 is what you email OneFin as the follow-up.** Do not wait for M6. M1 may run synchronously; move it to Celery in M3.

### 17.1 Deployment
Docker Compose with web, worker, beat, PostgreSQL, Redis. Choose any host that can run a web process **and** a worker; check current pricing and sleep behaviour before choosing. A demo that takes a minute to wake will lose reviewers.

---

## 18. Working with AI tools

### 18.1 Prompt template
```
Read the PRD. Implement milestone M<n> only.
Before writing code: list the files you'll create, your assumptions,
and anything in the PRD that is ambiguous or contradictory.
Write tests from sections 6 and 15 first.
Do not change expected values in golden tests.
No float for money. No Django imports in engine/.
When done: show test output and list what you did not finish.
```

### 18.2 Review checklist after every milestone
- Search for `float(`, `date.today`, bare `except`.
- Read every migration.
- Break one rule on purpose and confirm a test fails.
- Explain the diff aloud. If you can't, you don't own it yet.

### 18.3 Study questions
1. Why can EMI × n differ from principal plus total interest?
2. What happens if a worker dies after computing but before commit? After commit but before ack?
3. Why is `acks_late` unsafe without idempotency?
4. Why is the unique constraint better than "check, then insert"?
5. Why is the engine free of Django?
6. How would you handle 500,000 loans?
7. Which errors can your tool **not** detect?
8. What breaks if rates become floating?
9. Why separate overcharged from undercharged?
10. Why is product configuration versioned?

---

## 19. Decision log

Keep this updated. It is your interview preparation.

| # | Decision | Alternative | Why | What would change my mind |
|---|---|---|---|---|
| 1 | Pure-Python engine | Logic in models | Testable and reproducible | |
| 2 | One task per loan | Batches | Failure isolation | Queue overhead at scale |
| 3 | Django templates + HTMX | React | Effort goes into backend | Heavy client interaction |
| 4 | Tolerance ₹1.00 | Exact match | Rounding noise | Small systematic errors matter |
| 5 | Copy data per run | Shared loan tables | Reproducibility | Storage cost |
| 6 | Rule-based explanations | LLM text | Deterministic, checkable | |
| 7 | Missing-charge check runs before general mismatches | Run it last | General codes would claim shortfalls | |
| 8 | Misallocation adds 0 to over and under totals | Count both sides | No money is charged, only moved | |
| 9 | Rate errors own their knock-on differences | Report each separately | One cause, one root finding | |
| 10 | Bounce fees compared by bounce date | By installment due date | Recent fees would never be checked | |
| 11 | Round the running penalty total | Round each part | Part payments cannot drift by paise | |
| 12 | Explicit CSRF for anonymous API writes | DRF default | Default skips anonymous users | |
| 13 | Reaper measures time since last progress | Time since start | A large healthy run is not stuck | |
| 14 | Cap principal at the remaining balance | Follow EMI blindly | A rounded-up EMI can overshoot on tiny loans | |
| 15 | Severity from each finding's own difference | Total per loan | One small error should not inherit another's severity | |
| 16 | Ignore penalties billed after as-of; apply reversals whenever made | Filter everything by date | Avoids flagging days not audited or errors already corrected | |
| 17 | Allocation postings must name a payment on the same loan; a reversal must match its target's loan and amount | Accept as given | A partial reversal would silently cancel the whole posting | |
| 18 | Dashboard bars in plain HTML and CSS | Chart.js | Two simple bar lists need no script and follow the theme | Richer charts are needed |
| 19 | Validate uploads inside the request | A validate_run task | Errors show at once; 500 loans take about a second | Uploads grow much larger |
| 20 | Fixed-window rate limit in Redis, open on failure | A rate limit package; fail closed | Small, and a counter outage should not stop a demo | Real abuse appears |
| 21 | One server with Caddy and WhiteNoise | A platform with separate services | Web, worker and beat stay always on at low cost | Traffic needs more than one server |
| 22 | A wrong rate needs two interest lines | Guess from one line | One line cannot be told from a one-off mistake |  |
| 23 | No Playwright test for now | Add one in CI | Owner's choice; screens are covered by integration tests | The demo flow breaks unnoticed |

Add your own: penal day boundaries, allocation default, advance handling.

---

## 20. Risks

| Risk | Response |
|---|---|
| AI writes plausible but wrong maths | Hand-calculated golden cases |
| Scope creep | Section 1.5; ship M1 first |
| Your rules differ from a real lender's | State assumptions; make rules configurable |
| Regulation misread | Read RBI's text yourself; claim no compliance |
| Looks like a generic AI project | Lead with measured results and your decisions |

**Reference:** RBI, "Fair Lending Practice - Penal Charges in Loan Accounts", 18 August 2023: https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12527. Later RBI Responsible Business Conduct Directions (2025) consolidate these rules; check the current text.

---

## 21. Definition of done

- [ ] Live link; sample flow works in a private window
- [ ] Golden, property and failure tests pass in CI
- [ ] Accuracy numbers generated from code, limitations stated
- [ ] README: problem, demo GIF, diagram, run steps, two hard decisions
- [ ] 60-second video
- [ ] You can answer section 18.3 without notes
