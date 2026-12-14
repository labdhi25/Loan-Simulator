# Loan Simulator — Backend

Python 3.12, FastAPI, Pydantic v2, Decimal money math. All financial
calculations live here (`app/engine.py` — interest accrues daily, one
ledger row per calendar day — with `app/daycount.py` and
`app/schedule.py`); `app/main.py` is a thin HTTP layer and
`app/exporters.py` renders CSV/XLSX/PDF exports.

## Run

```bash
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
```

API docs at http://localhost:8000/docs. CORS allows
`http://localhost:5173` and `http://127.0.0.1:5173`.

## Test

```bash
cd backend
.venv/bin/python -m pytest
```

## Docker

```bash
docker build -t loan-simulator-backend backend
docker run -p 8000:8000 loan-simulator-backend
```

## Endpoints

- `GET /api/health` → `{"status": "ok"}`
- `POST /api/loan/simulate` — LoanConfig → SimulationResult (422 on invalid)
- `POST /api/loan/validate` — LoanConfig → `{valid, errors, warnings}`
- `POST /api/loan/scenarios` — LoanConfig → `{id, result}` (in-memory store)
- `GET /api/loan/scenarios/{id}` → `{id, config, result}` (404 if unknown)
- `GET /api/loan/scenarios/{id}/export?format=csv|xlsx|pdf` — file download
  with parameters, assumptions, summary, and the full ledger
