"""FastAPI application for the loan simulator.

Run: uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import uuid

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from .engine import parse_config, simulate, validate_config
from .exporters import export_csv, export_pdf, export_xlsx
from .models import config_to_json

app = FastAPI(title="Loan Simulator API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory scenario store: id -> {"config": dict, "result": dict}
_scenarios: dict[str, dict] = {}


async def _body(request: Request):
    try:
        return await request.json()
    except Exception:
        raise HTTPException(status_code=422, detail={"errors": ["Request body must be valid JSON."]})


def _parse_or_422(data):
    config, errors = parse_config(data)
    if config is None:
        raise HTTPException(status_code=422, detail={"errors": errors})
    errors, warnings = validate_config(config)
    if errors:
        raise HTTPException(
            status_code=422, detail={"errors": errors, "warnings": warnings}
        )
    return config


def _simulate_or_422(config) -> dict:
    try:
        return simulate(config)
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail={"errors": [str(exc)]}
        ) from exc


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/loan/simulate")
async def simulate_loan(request: Request):
    config = _parse_or_422(await _body(request))
    return _simulate_or_422(config)


@app.post("/api/loan/validate")
async def validate_loan(request: Request):
    data = await _body(request)
    config, errors = parse_config(data)
    if config is None:
        return {"valid": False, "errors": errors, "warnings": []}
    errors, warnings = validate_config(config)
    return {"valid": not errors, "errors": errors, "warnings": warnings}


@app.post("/api/loan/scenarios")
async def create_scenario(request: Request):
    config = _parse_or_422(await _body(request))
    result = _simulate_or_422(config)
    scenario_id = uuid.uuid4().hex
    _scenarios[scenario_id] = {"config": config_to_json(config), "result": result}
    return {"id": scenario_id, "result": result}


@app.get("/api/loan/scenarios/{scenario_id}")
def get_scenario(scenario_id: str):
    scenario = _scenarios.get(scenario_id)
    if scenario is None:
        raise HTTPException(status_code=404, detail="Scenario not found.")
    return {"id": scenario_id, "config": scenario["config"], "result": scenario["result"]}


@app.get("/api/loan/scenarios/{scenario_id}/export")
def export_scenario(scenario_id: str, format: str = Query(default="csv")):
    scenario = _scenarios.get(scenario_id)
    if scenario is None:
        raise HTTPException(status_code=404, detail="Scenario not found.")
    fmt = format.lower()
    if fmt == "csv":
        content = export_csv(scenario["config"], scenario["result"])
        media_type = "text/csv"
    elif fmt == "xlsx":
        content = export_xlsx(scenario["config"], scenario["result"])
        media_type = (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
    elif fmt == "pdf":
        content = export_pdf(scenario["config"], scenario["result"])
        media_type = "application/pdf"
    else:
        raise HTTPException(
            status_code=422,
            detail={"errors": [f"Unsupported export format '{format}'. Use csv, xlsx, or pdf."]},
        )
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": (
                f'attachment; filename="loan-scenario-{scenario_id}.{fmt}"'
            )
        },
    )
