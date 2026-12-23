# Hand-worked golden cases (G5 to G10)

Work these out in a spreadsheet from section 6 of the PRD, **before** comparing with any code output.

Unless a case says otherwise: principal 120000.00, rate 24%, 12 months, disbursed 2026-01-05,
first due 2026-02-05, penal rate 24%, grace 3 days, bounce fee 500.00, `DUES_THEN_CHARGES`.

| Case | Setup | As-of | Write down | Tests |
|---|---|---|---|---|
| G5 | Principal 100000.00, rate 0%. No payments needed. | 2027-01-05 | All 12 rows of the schedule | Zero rate, rounding, last installment |
| G6 | Pays 5000.00 on 2026-02-05 and 6347.15 on 2026-02-20 | 2026-02-28 | Split of each payment; penalty on installment 1 | Part payment |
| G7 | Pays 25000.00 on 2026-01-20, nothing else | 2026-04-20 | What the advance covers on each due date; unpaid amount and penalty on installment 3 | Advance |
| G8 | 11347.15 bounces on 2026-02-05; 11347.15 succeeds on 2026-02-12 | 2026-02-28 | Bounce fee and its installment; split of the payment; penalty; what stays unpaid | Bounce fee |
| G9 | As G8 but `CHARGES_FIRST`, and the successful payment is on 2026-02-20 | 2026-03-04 | Split of the payment; total penalty through as-of; what stays unpaid | Allocation order, penalty payable up to the previous day |
| G10 | One payment of 15000.00 on 2026-03-20 | 2026-03-31 | Split across installments 1 and 2; penalty on each | Oldest first, rounding per installment |

## Results

Fill in your numbers here, one heading per case.
