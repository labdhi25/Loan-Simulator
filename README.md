# Loan Simulator

A flexible loan simulation platform that models the complete financial lifecycle
of a loan — from funding to payoff — including interest accrual and
capitalization, missed payments and fees, one-time additional payments, and
non-interest-accrual (forbearance) periods. Every financial event is recorded
in a chronological, auditable ledger.

Built as a product + engineering portfolio project: the interesting problem in
lending software is not the amortization formula, it's the *rules* — how
interest accrues, when it capitalizes, how a payment is allocated, and what
happens when several of those events land on the same date. This simulator
makes all of those rules configurable and shows their effect transaction by
transaction.

## Screenshots

Sample scenario used below: $25,000 funded Jan 1, 2026 at 8.99% APR, simple
interest, Actual/365.25, monthly payments over a 60-month term, with a missed
payment in August 2026 ($25 fee), a $1,000 one-time payment in June 2026, and
a March–May 2026 forbearance period. Calculated (baseline) payment:
$518.73/month; total interest $5,056.53; projected payoff Jan 1, 2031
(60 months), actual payoff Nov 1, 2030 (58 months) — the forbearance and
one-time payment outweigh the missed month. Interest accrues daily, so
the ledger has 1,738 events, including 1,673 daily accrual rows.

![Configuration form: general interest settings, loan details, and payment/term calculation mode](docs/screenshots/configuration.svg)
*Configuration — interest methodology, day-count, waterfall, event order, and
loan terms, with user-entered vs. calculated values clearly badged.*

![Dashboard summary cards and breakdown for the sample scenario](docs/screenshots/dashboard.svg)
*Dashboard — payment, total interest, total paid, payoff date, and actual vs.
projected term, with the full breakdown below.*

![Interactive charts: outstanding balance over time and principal/interest/fees split](docs/screenshots/charts.svg)
*Charts — balance over time (with tooltip), payment split, payment history,
balance composition, interest accrued vs. paid, and projected vs. actual term.*

![Chronological event ledger with balances after every event](docs/screenshots/ledger.svg)
*Event ledger — daily interest accrual rows are hidden by default (toggle
off, with the hidden count shown); turn on "Show daily interest accrual
entries" to see every calendar day's accrual row alongside payment, fee,
and forbearance events. Searchable and filterable, with balances after
each event.*

## Features

- **Daily interest accrual**: interest accrues every calendar day from the
  day after funding until payoff, and each day is its own ledger row
  (principal at start of day × APR × the day-count year fraction for that
  single day, rounded to cents per day). No accrual on forbearance days.
- **Simple and compound interest**, with compounding frequencies from daily to
  annually (first capitalization on the first billing date after funding,
  continuing through missed payments and forbearance). Daily accruals
  accumulate as unpaid interest until capitalized.
- **Five day-count conventions**: 30/360, Actual/365, Actual/360,
  Actual/Actual, and Actual/365.25 (default).
- **Configurable payment allocation waterfalls** — all six orderings of
  Interest / Principal / Fees.
- **Configurable same-date event processing order** — all six orderings of
  interest accrual & capitalization, fee accrual, and payment application.
  Accrual and capitalization are always separate ledger entries.
- **Payment frequencies**: weekly, bi-weekly, monthly, and semi-monthly
  (two independently configured days and amounts). Scheduled payments start
  on the first payment date and continue by frequency — monthly payments
  stay on the first payment date's day-of-month, clamped to month end
  (Jan 31 → Feb 28/29 → Mar 31). The billing/statement day never sets
  payment dates.
- **Payment amount ⇄ payoff term**: choose one of two modes — calculate
  the payment from the term, or calculate the term from the payment.
  Projected payment/term are defined on the **baseline loan** (no missed
  months, one-time payments, or forbearance); those events are then
  applied on top, so missed payments/forbearance extend the actual term
  beyond projected and one-time payments shorten it. The final payment
  is adjusted to the exact outstanding balance.
- **Missed-payment months** (all scheduled payments that month are skipped
  and the schedule extends), with a **missed-payment fee assessed at most
  once per calendar month** and waived when aggregated one-time payments in
  that month fully cover the month's scheduled obligation.
- **One-time additional payments**, applied through the configured waterfall,
  with overpayments flagged as unapplied amounts and early payoff ending the
  schedule.
- **Forbearance periods**: no new interest accrues; optional capitalization
  of unpaid interest at the end (all outstanding, or only interest accrued
  during the period).
- **Simple-interest unpaid-interest treatment**: keep unpaid interest
  outstanding, or capitalize it when a payment doesn't cover accrued interest.
- **Dashboard** with summary metrics, six interactive charts (balance over
  time, principal/interest/fees split, payment history, balance composition,
  interest accrued vs. paid, projected vs. actual term), and a searchable,
  paginated **event ledger** showing balances after every event. The ledger
  table hides the daily interest accrual rows by default behind a
  **"Show daily interest accrual entries"** toggle (off by default) — that
  toggle is a table display filter only: interest always accrues daily in
  the backend, and CSV/Excel/PDF exports always contain the complete
  ledger including every daily accrual entry.
- **Exports**: CSV, Excel, and PDF reports containing the loan parameters,
  configuration, assumptions, summary metrics, and the complete ledger.
- **Deterministic**: identical inputs always produce identical results. A
  50-year simulation horizon caps runaway scenarios, with a clear warning if
  the loan does not pay off.

## Architecture

```
loan-simulator/
├── backend/            Python + FastAPI — all financial calculations
│   ├── app/
│   │   ├── engine.py   Chronological event engine (framework-independent)
│   │   ├── daycount.py Day-count conventions
│   │   ├── schedule.py Payment/capitalization schedule generation
│   │   ├── models.py   Pydantic request/response models
│   │   ├── exporters.py CSV / Excel / PDF report generation
│   │   └── main.py     FastAPI routes
│   └── tests/          pytest suite for the engine and API
├── frontend/           React + TypeScript + Vite — UI and visualization only
├── docs/PRD.md         Product requirements document (condensed)
└── docker-compose.yml
```

The Python calculation engine is the single source of truth for all financial
math (using `Decimal` for money). It is independent of FastAPI — it accepts a
structured loan configuration and returns the summary, complete event ledger,
and chart-ready datasets — so it can be unit-tested directly and reused
elsewhere. The React frontend never calculates interest, allocations, or
balances; it renders what the backend returns.

### API

| Endpoint | Description |
| --- | --- |
| `POST /api/loan/simulate` | Run a simulation; returns summary, ledger, chart data, warnings, assumptions |
| `POST /api/loan/validate` | Validate a configuration; returns errors and warnings |
| `POST /api/loan/scenarios` | Save a scenario (in-memory) and return its id + result |
| `GET /api/loan/scenarios/{id}` | Retrieve a saved scenario |
| `GET /api/loan/scenarios/{id}/export?format=csv\|xlsx\|pdf` | Download a report |
| `GET /api/health` | Health check |

Saved scenarios are stored in memory only and are lost when the backend
restarts — acceptable for a simulator/demo; a database would be the next step
for a production deployment.

## Running locally

### Prerequisites

- **Python 3.11+** (developed and tested on 3.12) — check with `python3 --version` on macOS/Linux, or `python --version` on Windows (Windows usually has no `python3` command)
- **Node.js 20+ and npm** (developed on Node 24) — check with `node --version`
- **Git**
- Or, for the container route: **Docker** with the Compose plugin

### 1. Clone

```bash
git clone https://github.com/labdhi25/Loan-Simulator.git
cd Loan-Simulator
```

### 2. Backend (terminal 1)

macOS / Linux:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

Windows (Command Prompt) — note there is no `source` command and no
`python3` on Windows; use `python` and the `Scripts` folder:

```bat
cd backend
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

Windows (PowerShell): same, but activate with
`.venv\Scripts\Activate.ps1`. If PowerShell blocks it with an execution
policy error, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`
in that window first, then activate again.

The API is now at <http://localhost:8000>, interactive API docs at
<http://localhost:8000/docs>, and a health check at
<http://localhost:8000/api/health>. Leave this terminal running.

### 3. Frontend (terminal 2)

```bash
cd Loan-Simulator/frontend   # from the repo root: cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. The frontend talks to the backend at
`http://localhost:8000` by default; to point it elsewhere, copy
`frontend/.env.example` to `frontend/.env` and set `VITE_API_URL`, then
restart `npm run dev` (Vite reads env vars at startup; for a production
build they are baked in at build time).

### Docker alternative

From the repo root, with Docker running:

```bash
docker compose up --build
```

Frontend on <http://localhost:5173>, backend on <http://localhost:8000>.
Stop with `Ctrl+C`, then `docker compose down`.

### Troubleshooting

- **Port already in use** (`Address already in use` / `Port 5173 is already
  in use`): something else is on 8000 or 5173. Either stop it, or run on
  another port — backend: `uvicorn app.main:app --reload --port 8001` (and
  set `VITE_API_URL=http://localhost:8001` for the frontend); frontend:
  `npm run dev -- --port 5174` (note: the backend's CORS allowlist covers
  `localhost:5173`/`127.0.0.1:5173`, so a different frontend port will be
  blocked by CORS unless you add it in `backend/app/main.py`).
- **"Backend unreachable" / CORS errors in the browser console:** make sure
  the backend terminal is still running and <http://localhost:8000/api/health>
  returns `{"status":"ok"}`; confirm `VITE_API_URL` matches the backend's
  actual address and restart the frontend after changing it; use
  `http://localhost:5173` (not a LAN IP or a different host) unless you extend
  the CORS allowlist.
- **`'source' is not recognized` (Windows):** `source` is a macOS/Linux
  shell command. In Command Prompt run `.venv\Scripts\activate.bat`
  instead (no `source` prefix); in PowerShell use
  `.venv\Scripts\Activate.ps1`.
- **`python3` not found (Windows):** use `python` instead — e.g.
  `python -m venv .venv`. Check it with `python --version`.
- **`pip install` fails / wrong Python:** activate the venv first (your
  prompt should show `(.venv)`), use `python -m pip install ...` so pip
  matches the active Python, and check `python --version` is 3.11+.
- **Blank page after `npm run build`:** the build output in `frontend/dist/`
  must be served over HTTP (e.g. `npm run preview`), not opened as a
  `file://` page, and the backend must still be running for simulations.

## Testing

```bash
cd backend
source .venv/bin/activate   # Windows cmd: .venv\Scripts\activate.bat
python -m pytest -q
```

The suite covers daily accrual (consecutive-day rows, per-day amounts,
30/360 zero-fraction days, forbearance days, totals as the sum of daily
rows), day-count conventions, all six waterfalls and event orders,
simple vs. compound capitalization (including during missed payments and
forbearance), missed-fee once-per-month and waiver aggregation, one-time
payments and overpayments, forbearance rules, all payment frequencies
including semi-monthly, term ⇄ payment calculation, final-payment
adjustment, ledger balance consistency, determinism, and API smoke tests
including all three export formats.

Frontend type-check + production build:

```bash
cd frontend
npm run build
```

A GitHub Actions workflow that runs both is ready to add at
`.github/workflows/ci.yml` (pytest on Python 3.12 + frontend build on
Node 20, on every push and pull request).

## Deployment note

There is no hosted live demo: GitHub Pages can serve the static React
frontend but **cannot run the Python backend**, and this app deliberately
keeps all calculations server-side. The screenshots above show the running
app; to try it, follow the local setup (or Docker) instructions above. The
included Dockerfiles / `docker-compose.yml` are the starting point if a
hosted deployment is ever wanted.

## Key assumptions

- Interest accrues **daily**: every calendar day after the funded date,
  until payoff, is an accrual event dated that day, computed on the
  principal outstanding at the start of the day (including previously
  capitalized interest) using the selected day-count convention's year
  fraction for that single day, rounded to cents per day. Days with a
  zero year fraction (some 30/360 days) and forbearance days have no
  accrual row. A payment reduces accrual from the following day.
- For compound loans, the first capitalization occurs on the first billing
  date after the funded date (billing day clamped to month end);
  subsequent capitalizations follow the selected frequency.
- Scheduled payments start on the first payment date and continue by
  payment frequency: weekly +7 days, bi-weekly +14 days, monthly on the
  first payment date's day-of-month (clamped to month end, no drift),
  semi-monthly on the two selected days. The billing/statement day does
  not set payment dates.
- Projected payment/term use baseline semantics: when the payoff term is
  given, the required payment is solved against the engine itself on the
  baseline loan (same terms, but no missed months, one-time payments, or
  forbearance), targeting payoff by `funded_date + term`; when the payment
  is given, the projected term/payoff are the baseline payoff. Actual
  term/payoff always reflect the optional events, so they differ from
  projected whenever events move the payoff.
- A missed-payment fee is assessed on the first missed payment date of the
  month, subject to the once-per-month and one-time-payment waiver rules.
- Scheduled payments continue during forbearance unless those months are
  also marked as missed.
- Simulation horizon is capped at 50 years; loans that don't amortize return
  remaining balances with a warning instead of running forever.

See [docs/PRD.md](docs/PRD.md) for the full requirements this was built from.

## What I'd build next

- Persisted scenarios with shareable links and side-by-side scenario comparison
- Refinance break-even and affordability (payment-to-income) analysis
- Effective-APR calculation including origination fees/points
- Authentication and saved borrower profiles for a servicing-team workflow
