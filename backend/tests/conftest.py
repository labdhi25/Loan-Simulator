import copy

import pytest

from app.engine import simulate
from app.models import LoanConfig

BASE = {
    "interest_type": "simple",
    "compounding_frequency": "monthly",
    "day_count": "actual/365.25",
    "unpaid_interest_treatment": "keep_outstanding",
    "waterfall": "I-P-F",
    "event_order": 1,
    "missed_payment_fee": 0,
    "funded_amount": 25000,
    "billing_day": 1,
    "funded_date": "2025-01-01",
    "apr": 8.99,
    "projected_term_months": 60,
    "payment_frequency": "monthly",
    "payment_amount": None,
    "semi_first_day": None,
    "semi_second_day": None,
    "semi_first_amount": None,
    "semi_second_amount": None,
    "first_payment_date": "2025-02-01",
    "missed_months": [],
    "one_time_payments": [],
    "forbearance_periods": [],
}


def make_config(**overrides) -> LoanConfig:
    data = copy.deepcopy(BASE)
    data.update(overrides)
    return LoanConfig.model_validate(data)


def run(**overrides) -> dict:
    return simulate(make_config(**overrides))


def rows(result, event_name=None, date=None):
    out = result["ledger"]
    if event_name is not None:
        out = [r for r in out if r["event_name"] == event_name]
    if date is not None:
        out = [r for r in out if r["date"] == date]
    return out


@pytest.fixture
def base_config():
    return make_config()
