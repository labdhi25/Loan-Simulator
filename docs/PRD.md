# Product Requirements Document — Loan Simulator

*Financial Calculation and Amortization Platform. Frontend: React. Backend:
Python. This is a faithful condensed version of the original PRD the
implementation was built from.*

## 1. Objective

Build a flexible loan simulation platform that calculates repayment
schedules, interest accrual, interest capitalization, missed payments, fees,
additional payments, and forbearance scenarios across the complete lifecycle
of a loan, from funding until fully repaid.

The platform supports simple and compound interest; multiple day-count
conventions; different compounding frequencies; configurable payment
allocation waterfalls; configurable same-date event processing order;
different payment frequencies; missed payments; one-time additional
payments; missed-payment fees; non-interest-accrual (forbearance) periods;
conditional interest capitalization; and complete event-level transaction
tracking.

It provides a loan summary dashboard, a detailed financial breakdown, a
complete chronological event ledger, interactive charts, and exportable
results (CSV, Excel, PDF). The Python backend performs all financial
calculations; React is the interface and visualization layer only.

## 2. General loan configuration

### 2.1 Interest calculation type
Simple (default) or Compound.
- **Daily accrual (both types):** interest accrues every calendar day
  from the day after funding until payoff — not only on billing/payment
  dates. Each day is its own Interest Accrual ledger row dated that day:
  principal outstanding at the start of the day × APR × the selected
  day-count convention's year fraction for that single day, rounded to
  cents per day. Zero-fraction days (some 30/360 days) and forbearance
  days produce no accrual row.
- **Simple:** daily interest accrues only on outstanding principal; unpaid
  interest does not generate interest; no periodic capitalization —
  capitalization only under specifically configured scenarios
  (insufficient payment, forbearance end).
- **Compound:** daily interest accrues on the interest-bearing balance
  including previously capitalized interest, accumulating as unpaid
  interest until capitalization follows the selected compounding
  frequency, first occurring on the first billing date after the
  funded date (billing day clamped to month end).

### 2.2 Compounding frequency (compound only)
Daily, Weekly, Bi-weekly, Monthly (default), Quarterly, Annually.
Capitalization occurs on schedule even when a payment is missed and during
forbearance (no new interest accrues in forbearance, but previously accrued
unpaid interest may still capitalize). Each capitalization is a separate
ledger event.

### 2.3 Day-count convention
30/360, Actual/365, Actual/360, Actual/Actual, Actual/365.25 (default).
Predefined standard methods; users select, never define formulas. Applied
consistently throughout, accounting for leap years and month lengths.

### 2.4 Unpaid interest treatment (simple only)
When a payment does not cover all outstanding accrued interest:
keep unpaid interest outstanding without capitalization (default), or
capitalize unpaid interest into principal. Capitalization is an independent
ledger event; once capitalized it is principal and bears future interest.
This must not introduce periodic capitalization for simple loans.

### 2.5 Payment application waterfall
All six orderings of Interest (I), Principal (P), Fees (F):
I→P→F, I→F→P, F→I→P, F→P→I, P→I→F, P→F→I. Allocation follows the exact
selected order, never exceeds a category balance, and any remainder is an
overpayment/unapplied amount. Every payment shows its allocation breakdown.

### 2.6 Event processing order
Sequence for same-date events, one of:
1. Interest accrual & capitalization → Fee accrual → Payment (default)
2. Interest accrual & capitalization → Payment → Fee accrual
3. Fee accrual → Interest accrual & capitalization → Payment
4. Fee accrual → Payment → Interest accrual & capitalization
5. Payment → Interest accrual & capitalization → Fee accrual
6. Payment → Fee accrual → Interest accrual & capitalization

Applied consistently; every event is an independent ledger entry; sequence
numbers reflect the order; accrual and capitalization remain separate
entries within their category.

### 2.7 Missed-payment fee
Currency amount ≥ 0. Assessed when a scheduled payment is missed, **at most
once per calendar month**. Waived when aggregated one-time payments in that
calendar month fully cover the month's scheduled obligation; partial
payments do not waive. Independent ledger event, following the event order.

## 3. Loan-specific inputs (mandatory unless noted)

- **Funded amount** > 0, decimals supported.
- **Billing / statement day** 1–31, clamped to the last day of shorter
  months (31 → Feb 28/29). It does **not** set payment dates; for compound
  interest the first capitalization falls on the first billing date after
  the funded date.
- **Funded date** — principal established.
- **APR** > 0 and < 100%, decimals supported.
- **Projected payoff term** (months) and **payment amount** are
  interdependent, with exactly two UI modes: calculate payment from term
  (enter term + frequency → payment is calculated), or calculate term
  from payment (enter frequency + payment → term and payoff date are
  calculated). There is no "both entered" mode. The final payment is
  adjusted to the exact outstanding amount. The UI clearly distinguishes
  entered vs. calculated values.
  **Baseline semantics:** the calculated payment (from term) and the
  projected term/payoff (from payment) are defined on the baseline loan
  without optional events (no missed months, one-time payments, or
  forbearance). Events are applied on top of that payment in the actual
  simulation, so missed payments/forbearance extend the actual term
  beyond projected and one-time payments shorten it. Actual term/payoff
  always come from the simulation with events.
- **Payment frequency:** Weekly (every 7 days from the first payment
  date), Bi-weekly (every 14 days), Monthly (same day-of-month as the
  first payment date, clamped to month end with no drift — Jan 31 →
  Feb 28/29 → Mar 31; never the billing day), Semi-monthly (two
  user-selected days and two independently configurable amounts;
  duplicate days not permitted; month-end clamping; first payment date
  consistent with the semi-monthly schedule).
- **First payment date** ≥ funded date; interest accrues daily from the
  day after funding (including before the first payment); subsequent
  payment dates follow the frequency/calendar rules.

## 4. Optional loan events (multiple instances, add/edit/remove)

### 4.1 Missed payments
Month + year entries. All scheduled payments in a missed month are skipped,
balances are not reduced, the schedule extends, interest keeps accruing
(unless forbearance applies), compound capitalization continues, and fees
follow §2.7. Missed ≠ insufficient.

### 4.2 One-time payments
Date + amount entries, applied through the waterfall, balances updated after
each, independent ledger events. Early full repayment eliminates subsequent
scheduled payments; excess is overpayment/unapplied. Aggregated per calendar
month for the missed-fee waiver rule (§2.7).

### 4.3 Forbearance (non-interest-accrual) periods
Start/end dates, plus: capitalize unpaid interest at end? If yes, all
outstanding unpaid interest or only interest accrued during the period
(ordinarily zero, since no interest accrues during forbearance). No new
accrual during the period; previously accrued interest remains outstanding;
scheduled payments continue unless missed-payment configuration says
otherwise; simple-loan capitalization only if explicitly elected; compound
capitalization continues on schedule. Start, end, and any capitalization
are separate ledger events. Overlapping periods are prevented.

## 5. Calculation engine

A dedicated Python engine processes the lifecycle chronologically,
independent of FastAPI: structured config in; summary, schedule, complete
ledger, accrual/allocation detail, payoff date, chart datasets, assumptions,
and warnings out.

- **Simple:** §2.1/§2.4 rules; capitalization only for insufficient payments
  (if elected) and forbearance end (if elected).
- **Compound:** §2.1/§2.2 rules.
- **Daily accrual:** one accrual event per calendar day after funding
  until payoff, using the selected day-count's single-day year fraction
  on the principal outstanding at the start of the day, rounded to
  cents per day; no accrual rows on forbearance days or zero-fraction
  30/360 days; principal and unpaid interest tracked separately. Total
  interest accrued equals the sum of the daily accrual rows.
- **Allocation** per §2.5 on every payment.
- **Events:** funding, accrual, capitalization, fee accrual, scheduled /
  missed / one-time payments, forbearance start/end, payoff — each its own
  ledger entry, same-date order per §2.6.
- **Payoff** when all balances settle: actual payoff date and term, final
  payment, totals paid by category, remaining balances (zero if repaid).
  Final scheduled payment adjusted to avoid overpayment.

## 6. Results

### 6.1 Summary dashboard
Loan information (funded amount, APR, interest type, compounding frequency,
day-count, waterfall, event order, payment frequency, projected term,
actual term, funded/first-payment/payoff dates); total paid breakdown
(principal / interest / fees / total); outstanding balances (principal,
unpaid interest, unpaid fees, total — zero when repaid).

### 6.2 Event ledger
Complete chronological history, one row per event, same-date rows in
processed order. Columns: Event ID, Event Date, Event Sequence, Event Name,
Payment Amount, Principal Applied, Interest Applied, Fees Applied, Interest
Accrued, Fee Accrued, Interest Capitalized, Principal Balance, Unpaid
Interest, Unpaid Fees, Total Balance. Balances reflect the position
immediately after each event; the ledger is reproducible from the inputs.

### 6.3 Charts (interactive tooltips with exact values/dates)
1. Outstanding balance over time (total, optionally principal)
2. Principal vs. interest vs. fees paid (pie/stacked bar)
3. Payment history, scheduled vs. one-time distinguished
4. Balance composition over time (stacked area)
5. Interest accrued vs. interest paid over time
6. Projected vs. actual loan term / payoff date

## 7. Export and reporting
Ledger to CSV; results to Excel; PDF loan summary. Reports include original
parameters, general configuration, optional events, calculation assumptions,
summary metrics, and the complete ledger.

## 8. UX requirements
Sections: General Interest Settings, Loan Details, Optional Loan Events,
Simulation Results, Transaction Ledger, Dashboard and Charts. Conditional
fields only when applicable; add/remove multiple missed months, one-time
payments, and forbearance periods; dependent fields auto-calculated;
entered vs. calculated values distinguished; validation messages and warnings
for unusual/invalid scenarios; reset; recalculation when inputs change.

## 9. Technical architecture
- **Frontend:** React + TypeScript (Vite; Recharts for charts). Forms,
  dynamic visibility, validation, event management, dashboard, charts,
  ledger, export downloads. **No financial calculations in the frontend.**
- **Backend:** Python + FastAPI + Pydantic, `Decimal` for financial
  precision, pytest. Engine independent of the web framework (§5).
- **API:** `POST /api/loan/simulate`, `POST /api/loan/validate`,
  `POST /api/loan/scenarios`, `GET /api/loan/scenarios/{id}`,
  `GET /api/loan/scenarios/{id}/export`.

## 10. Use cases
Standard amortization; borrower misses multiple payments (delinquency impact
+ fees); additional payments (early repayment impact); forbearance /
hardship programs with different capitalization treatments; comparing simple
vs. compound methodologies; comparing payment waterfalls (servicing policy);
comparing event processing orders (calculation methodology).

## 11. Acceptance criteria
All mandatory parameters configurable; simple and compound correct; all five
day-count conventions; all six waterfalls; all six event orders; weekly,
bi-weekly, monthly, and semi-monthly schedules with independent semi-monthly
days/amounts; payment ⇄ term calculation; multiple missed months, one-time
payments, and forbearance periods; missed fee once per month with one-time
waiver aggregation; simple capitalization only under special-event rules;
compound capitalization on frequency; daily accrual rows on consecutive
calendar days (none on forbearance days);
every event an independent ledger entry with correct post-event balances;
totals by category; actual payoff date/term; dashboard metrics and charts;
CSV/Excel/PDF export; independently verified test cases; deterministic
results.

## 12. Development phases
1. Core engine: inputs, simple/compound, day-count, frequencies,
   payment ⇄ term, amortization, waterfall, event order.
2. Advanced events: missed payments/fees, one-time payments, forbearance,
   special capitalization, event ledger.
3. Dashboard and reporting: summary, ledger UI, charts, CSV/Excel/PDF.

## 13. Final objective
A flexible, transparent, auditable simulation platform for standard
amortizing loans and complex scenarios (missed payments, additional
payments, capitalization, forbearance), prioritizing calculation accuracy,
reproducibility, and transaction-level auditability, with the Python engine
as the single source of truth.
