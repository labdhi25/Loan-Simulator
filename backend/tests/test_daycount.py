from datetime import date
from decimal import Decimal

import pytest

from app.daycount import accrual_fraction, add_months, year_fraction
from app.models import ForbearancePeriod


def frac(start, end, convention):
    return float(year_fraction(date.fromisoformat(start), date.fromisoformat(end), convention))


def test_actual_365():
    # Jan 1 -> Apr 1 2025 is 90 actual days.
    assert frac("2025-01-01", "2025-04-01", "actual/365") == pytest.approx(90 / 365)
    # Leap year still divides by 365.
    assert frac("2024-01-01", "2025-01-01", "actual/365") == pytest.approx(366 / 365)


def test_actual_360():
    assert frac("2025-01-01", "2025-04-01", "actual/360") == pytest.approx(90 / 360)


def test_actual_365_25():
    assert frac("2025-01-01", "2025-04-01", "actual/365.25") == pytest.approx(90 / 365.25)
    assert frac("2025-01-01", "2026-01-01", "actual/365.25") == pytest.approx(365 / 365.25)


def test_actual_actual_isda():
    # Full non-leap year = 1, full leap year = 1.
    assert frac("2025-01-01", "2026-01-01", "actual/actual") == pytest.approx(1.0)
    assert frac("2024-01-01", "2025-01-01", "actual/actual") == pytest.approx(1.0)
    # Dec 2023 (31d/365) + all of leap 2024 (366/366).
    assert frac("2023-12-01", "2025-01-01", "actual/actual") == pytest.approx(31 / 365 + 1.0)
    # Feb 2024 has 29 days, divided by 366.
    assert frac("2024-02-01", "2024-03-01", "actual/actual") == pytest.approx(29 / 366)
    assert frac("2025-02-01", "2025-03-01", "actual/actual") == pytest.approx(28 / 365)


def test_30_360():
    assert frac("2025-01-15", "2025-02-15", "30/360") == pytest.approx(30 / 360)
    assert frac("2025-01-15", "2025-07-15", "30/360") == pytest.approx(180 / 360)
    assert frac("2025-01-01", "2026-01-01", "30/360") == pytest.approx(1.0)
    # 31st start becomes 30th; Jan 30 -> Jan 31 counts 0 days.
    assert frac("2025-01-30", "2025-01-31", "30/360") == pytest.approx(0.0)
    # Jan 31 -> Feb 28: start 31->30, end stays 28 => 28/360.
    assert frac("2025-01-31", "2025-02-28", "30/360") == pytest.approx(28 / 360)
    # Feb end -> Feb end (leap): both become 30 => full year.
    assert frac("2024-02-29", "2025-02-28", "30/360") == pytest.approx(1.0)


def test_zero_and_negative_periods():
    assert year_fraction(date(2025, 1, 1), date(2025, 1, 1), "actual/365") == 0
    assert year_fraction(date(2025, 2, 1), date(2025, 1, 1), "30/360") == 0


def test_accrual_fraction_excludes_forbearance():
    period = ForbearancePeriod(start_date="2025-02-01", end_date="2025-02-28")
    # Jan 1 -> Mar 1 excluding Feb 1..Feb 28 inclusive leaves Jan (31d)
    # plus Mar 1 is the end of the interval, so [Mar 1, Mar 1) is empty...
    # interval [Jan1, Mar1) minus [Feb1, Mar1) = [Jan1, Feb1) = 31 days.
    result = accrual_fraction(date(2025, 1, 1), date(2025, 3, 1), "actual/365", [period])
    assert float(result) == pytest.approx(31 / 365)
    # Accrual resumes the day after end_date: Feb 28 -> Mar 2 excludes
    # [Feb 28, Mar 1), leaving [Mar 1, Mar 2) = 1 day.
    result = accrual_fraction(date(2025, 2, 28), date(2025, 3, 2), "actual/365", [period])
    assert float(result) == pytest.approx(1 / 365)


def test_add_months_clamps_without_drift():
    assert add_months(date(2025, 1, 31), 1) == date(2025, 2, 28)
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2025, 1, 31), 2) == date(2025, 3, 31)
    assert add_months(date(2025, 1, 1), 60) == date(2030, 1, 1)


def test_engine_interest_known_value():
    # Daily accrual: $36,500 at 10% actual/365 accrues $10.00 per day;
    # Jan 2..Jan 31 is 30 daily rows totalling $300.00 exactly.
    from conftest import run, rows
    result = run(funded_amount=36500, apr=10, day_count="actual/365",
                 first_payment_date="2025-01-31", billing_day=28,
                 projected_term_months=None, payment_amount=1000)
    accruals = [r for r in rows(result, "Interest Accrual")
                if r["date"] <= "2025-01-31"]
    assert accruals[0]["date"] == "2025-01-02"
    assert all(r["interest_accrued"] == pytest.approx(10.00) for r in accruals)
    assert len(accruals) == 30
    assert sum(r["interest_accrued"] for r in accruals) == pytest.approx(300.00)
