import copy

import pytest
from fastapi.testclient import TestClient

from app.main import app
from conftest import BASE

client = TestClient(app)


def payload(**overrides):
    data = copy.deepcopy(BASE)
    data.update(overrides)
    return data


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_simulate_ok():
    response = client.post("/api/loan/simulate", json=payload())
    assert response.status_code == 200
    body = response.json()
    assert body["summary"]["paid_off"] is True
    assert body["ledger"]
    assert body["charts"]["balance_over_time"]
    assert isinstance(body["warnings"], list)
    assert isinstance(body["assumptions"], list)


def test_simulate_invalid_422():
    response = client.post(
        "/api/loan/simulate",
        json=payload(projected_term_months=None, payment_amount=None),
    )
    assert response.status_code == 422
    assert "detail" in response.json()

    response = client.post("/api/loan/simulate", json=payload(apr=150))
    assert response.status_code == 422

    response = client.post("/api/loan/simulate", json={"nonsense": True})
    assert response.status_code == 422


def test_validate_endpoint():
    response = client.post("/api/loan/validate", json=payload())
    assert response.status_code == 200
    assert response.json() == {"valid": True, "errors": [], "warnings": []}

    response = client.post(
        "/api/loan/validate",
        json=payload(first_payment_date="2024-01-01"),
    )
    body = response.json()
    assert body["valid"] is False
    assert body["errors"]

    # Structurally invalid bodies also return errors instead of raising.
    response = client.post("/api/loan/validate", json=payload(apr=-1))
    assert response.status_code == 200
    assert response.json()["valid"] is False
    assert response.json()["errors"]


def test_scenario_create_get_export():
    response = client.post("/api/loan/scenarios", json=payload())
    assert response.status_code == 200
    scenario_id = response.json()["id"]
    assert response.json()["result"]["summary"]["paid_off"] is True

    response = client.get(f"/api/loan/scenarios/{scenario_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == scenario_id
    assert body["config"]["funded_amount"] == 25000
    assert body["result"]["ledger"]

    csv_response = client.get(
        f"/api/loan/scenarios/{scenario_id}/export", params={"format": "csv"})
    assert csv_response.status_code == 200
    assert csv_response.headers["content-type"].startswith("text/csv")
    assert "attachment" in csv_response.headers["content-disposition"]
    text = csv_response.text
    assert "Parameters" in text and "Summary" in text
    assert "Assumptions" in text and "Ledger" in text
    assert "Loan Funding" in text

    xlsx_response = client.get(
        f"/api/loan/scenarios/{scenario_id}/export", params={"format": "xlsx"})
    assert xlsx_response.status_code == 200
    assert "spreadsheetml" in xlsx_response.headers["content-type"]
    assert xlsx_response.content[:2] == b"PK"  # zip container

    pdf_response = client.get(
        f"/api/loan/scenarios/{scenario_id}/export", params={"format": "pdf"})
    assert pdf_response.status_code == 200
    assert pdf_response.headers["content-type"].startswith("application/pdf")
    assert pdf_response.content[:4] == b"%PDF"

    bad = client.get(f"/api/loan/scenarios/{scenario_id}/export",
                     params={"format": "docx"})
    assert bad.status_code == 422


def test_scenario_not_found():
    assert client.get("/api/loan/scenarios/does-not-exist").status_code == 404
    assert client.get(
        "/api/loan/scenarios/does-not-exist/export").status_code == 404


def test_cors_allows_vite_origin():
    response = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
