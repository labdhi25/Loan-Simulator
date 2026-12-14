from decimal import Decimal

import pytest

from app.engine import allocate_payment, validate_config
from conftest import make_config, rows, run

D = Decimal


# ---------------------------------------------------------------- waterfalls

@pytest.mark.parametrize("waterfall,expected", [
    # balances: principal 100, interest 50, fees 30; payment 80
    ("I-P-F", (30, 50, 0, 0)),
    ("I-F-P", (0, 50, 30, 0)),
    ("F-I-P", (0, 50, 30, 0)),
    ("F-P-I", (50, 0, 30, 0)),
    ("P-I-F", (80, 0, 0, 0)),
    ("P-F-I", (80, 0, 0, 0)),
])
def test_all_six_waterfalls(waterfall, expected):
    result = allocate_payment(D(100), D(50), D(30), D(80), waterfall)
    assert tuple(int(x) for x in result) == expected


def test_waterfall_overpayment_excess():
    p, i, f, over = allocate_payment(D(100), D(50), D(30), D(200), "I-P-F")
    assert (p, i, f, over) == (D(100), D(50), D(30), D(20))


def test_waterfall_applied_in_ledger():
    # P-I-F: first payment goes to principal before interest.
    result = run(waterfall="P-I-F", projected_term_months=None, payment_amount=500)
    payment = rows(result, "Scheduled Payment")[0]
    assert payment["principal_applied"] == pytest.approx(500)
    assert payment["interest_applied"] == pytest.approx(0)
    assert payment["unpaid_interest"] > 0


# --------------------------------------------------------------- event orders

# Same date (2025-02-01) has accrual, a missed-payment fee, a missed
# scheduled payment and a one-time payment.
EVENT_ORDER_KWARGS = dict(
    projected_term_months=None, payment_amount=500, missed_payment_fee=25,
    missed_months=[{"month": 2, "year": 2025}],
    one_time_payments=[{"date": "2025-02-01", "amount": 100}],
)
CATEGORY_OF = {
    "Interest Accrual": "accrual",
    "Interest Capitalization": "accrual",
    "Fee Accrual": "fee",
    "Missed Payment": "payment",
    "One-Time Payment": "payment",
    "Scheduled Payment": "payment",
}
EXPECTED_ORDERS = {
    1: ["accrual", "fee", "payment"],
    2: ["accrual", "payment", "fee"],
    3: ["fee", "accrual", "payment"],
    4: ["fee", "payment", "accrual"],
    5: ["payment", "accrual", "fee"],
    6: ["payment", "fee", "accrual"],
}


@pytest.mark.parametrize("order", [1, 2, 3, 4, 5, 6])
def test_all_six_event_orders(order):
    result = run(event_order=order, **EVENT_ORDER_KWARGS)
    day_rows = rows(result, date="2025-02-01")
    categories = []
    for row in day_rows:
        cat = CATEGORY_OF[row["event_name"]]
        if not categories or categories[-1] != cat:
            categories.append(cat)
    assert categories == EXPECTED_ORDERS[order]
    # Sequence numbers are 1-based and reflect processing order.
    assert [r["sequence"] for r in day_rows] == list(range(1, len(day_rows) + 1))


# ------------------------------------------------------- simple vs compound

def test_simple_no_periodic_capitalization():
    result = run()
    assert rows(result, "Interest Capitalization") == []
    assert result["summary"]["total_interest_capitalized"] == 0


def test_compound_capitalization_first_on_first_payment_date():
    result = run(interest_type="compound", compounding_frequency="monthly",
                 projected_term_months=None, payment_amount=100)
    caps = rows(result, "Interest Capitalization")
    assert caps, "expected capitalization rows"
    assert caps[0]["date"] == "2025-02-01"  # first payment/due date
    assert caps[0]["interest_capitalized"] > 0
    # Monthly thereafter.
    assert caps[1]["date"] == "2025-03-01"
    assert result["summary"]["total_interest_capitalized"] > 0


def test_compound_quarterly_capitalization_dates():
    result = run(interest_type="compound", compounding_frequency="quarterly",
                 projected_term_months=None, payment_amount=100)
    cap_dates = [r["date"] for r in rows(result, "Interest Capitalization")]
    assert cap_dates[:3] == ["2025-02-01", "2025-05-01", "2025-08-01"]


def test_compound_capitalizes_during_missed_month():
    result = run(interest_type="compound", compounding_frequency="monthly",
                 projected_term_months=None, payment_amount=500,
                 missed_months=[{"month": 2, "year": 2025}])
    caps_on_missed = rows(result, "Interest Capitalization", date="2025-02-01")
    assert caps_on_missed and caps_on_missed[0]["interest_capitalized"] > 0
    assert rows(result, "Missed Payment", date="2025-02-01")


def test_compound_capitalizes_during_forbearance():
    # Interest accrued before forbearance is capitalized on schedule during
    # forbearance even though no new interest accrues.
    result = run(
        interest_type="compound", compounding_frequency="monthly",
        projected_term_months=None, payment_amount=500,
        missed_months=[{"month": 2, "year": 2025}, {"month": 3, "year": 2025}],
        forbearance_periods=[{"start_date": "2025-02-15", "end_date": "2025-04-15",
                              "capitalize_at_end": False,
                              "capitalization_scope": "all"}],
    )
    caps = rows(result, "Interest Capitalization", date="2025-03-01")
    assert caps and caps[0]["interest_capitalized"] > 0


def test_insufficient_payment_capitalization_on():
    result = run(unpaid_interest_treatment="capitalize",
                 projected_term_months=None, payment_amount=10)
    caps = rows(result, "Interest Capitalization", date="2025-02-01")
    assert caps and caps[0]["interest_capitalized"] > 0
    # Capitalization row comes immediately after the payment row.
    day = rows(result, date="2025-02-01")
    names = [r["event_name"] for r in day]
    assert names.index("Interest Capitalization") == names.index("Scheduled Payment") + 1
    assert caps[0]["principal_balance"] > 25000 - 10


def test_insufficient_payment_capitalization_off():
    result = run(unpaid_interest_treatment="keep_outstanding",
                 projected_term_months=None, payment_amount=10)
    assert rows(result, "Interest Capitalization") == []
    payment = rows(result, "Scheduled Payment")[0]
    assert payment["unpaid_interest"] > 0


# ---------------------------------------------------------------- missed fee

def test_missed_fee_once_per_month_weekly():
    result = run(payment_frequency="weekly", first_payment_date="2025-02-03",
                 projected_term_months=None, payment_amount=150,
                 missed_payment_fee=25,
                 missed_months=[{"month": 3, "year": 2025}])
    missed_march = [r for r in rows(result, "Missed Payment")
                    if r["date"].startswith("2025-03")]
    fees_march = [r for r in rows(result, "Fee Accrual")
                  if r["date"].startswith("2025-03")]
    assert len(missed_march) >= 4
    assert len(fees_march) == 1
    assert fees_march[0]["date"] == missed_march[0]["date"]
    assert fees_march[0]["fee_accrued"] == pytest.approx(25)


def test_missed_fee_waived_by_aggregated_one_time_payments():
    result = run(projected_term_months=None, payment_amount=500,
                 missed_payment_fee=25,
                 missed_months=[{"month": 2, "year": 2025}],
                 one_time_payments=[{"date": "2025-02-10", "amount": 300},
                                    {"date": "2025-02-20", "amount": 200}])
    assert [r for r in rows(result, "Fee Accrual")
            if r["date"].startswith("2025-02")] == []
    assert any("waived" in w for w in result["warnings"])


def test_missed_fee_partial_one_time_does_not_waive():
    result = run(projected_term_months=None, payment_amount=500,
                 missed_payment_fee=25,
                 missed_months=[{"month": 2, "year": 2025}],
                 one_time_payments=[{"date": "2025-02-10", "amount": 499.99}])
    fees = [r for r in rows(result, "Fee Accrual") if r["date"].startswith("2025-02")]
    assert len(fees) == 1


# ------------------------------------------------- one-time / overpay / payoff

def test_one_time_payment_early_payoff_and_overpayment():
    result = run(projected_term_months=None, payment_amount=500,
                 one_time_payments=[{"date": "2025-03-15", "amount": 99999}])
    summary = result["summary"]
    assert summary["paid_off"] is True
    assert summary["actual_payoff_date"] == "2025-03-15"
    assert summary["total_overpayment"] > 0
    assert summary["total_outstanding"] == 0
    assert rows(result, "Loan Payoff")[0]["date"] == "2025-03-15"
    # Schedule stops after payoff.
    assert all(r["date"] <= "2025-03-15" for r in result["ledger"])
    assert any("Overpayment" in w for w in result["warnings"])


# ---------------------------------------------------------------- forbearance

FORBEARANCE = [{"start_date": "2025-02-01", "end_date": "2025-03-01",
                "capitalize_at_end": False, "capitalization_scope": "all"}]


def test_forbearance_no_accrual():
    result = run(projected_term_months=None, payment_amount=500,
                 forbearance_periods=FORBEARANCE)
    # No accrual row on 2025-03-01 (period Feb 1 -> Mar 1 is all forbearance).
    assert rows(result, "Interest Accrual", date="2025-03-01") == []
    # Apr 1 accrual covers Mar 2 -> Apr 1 (30 days), not the full month.
    april = rows(result, "Interest Accrual", date="2025-04-01")
    assert april
    principal_before = [r for r in result["ledger"] if r["date"] < "2025-04-01"][-1]
    expected = principal_before["principal_balance"] * 0.0899 * 30 / 365.25
    assert april[0]["interest_accrued"] == pytest.approx(expected, abs=0.02)
    assert rows(result, "Forbearance Start", date="2025-02-01")
    assert rows(result, "Forbearance End", date="2025-03-01")


def test_forbearance_capitalize_all_scope():
    result = run(
        projected_term_months=None, payment_amount=500,
        missed_months=[{"month": 2, "year": 2025}, {"month": 3, "year": 2025}],
        forbearance_periods=[{"start_date": "2025-02-01", "end_date": "2025-03-31",
                              "capitalize_at_end": True,
                              "capitalization_scope": "all"}],
    )
    caps = rows(result, "Interest Capitalization", date="2025-03-31")
    assert caps and caps[0]["interest_capitalized"] > 0
    assert caps[0]["unpaid_interest"] == pytest.approx(0)


def test_forbearance_capitalize_during_scope_is_zero():
    result = run(
        projected_term_months=None, payment_amount=500,
        missed_months=[{"month": 2, "year": 2025}, {"month": 3, "year": 2025}],
        forbearance_periods=[{"start_date": "2025-02-01", "end_date": "2025-03-31",
                              "capitalize_at_end": True,
                              "capitalization_scope": "during"}],
    )
    caps = rows(result, "Interest Capitalization", date="2025-03-31")
    assert caps and caps[0]["interest_capitalized"] == pytest.approx(0)
    # Unpaid interest from before forbearance remains outstanding.
    assert caps[0]["unpaid_interest"] > 0


def test_forbearance_overlap_is_validation_error():
    config = make_config(forbearance_periods=[
        {"start_date": "2025-02-01", "end_date": "2025-03-01",
         "capitalize_at_end": False, "capitalization_scope": "all"},
        {"start_date": "2025-02-15", "end_date": "2025-04-01",
         "capitalize_at_end": False, "capitalization_scope": "all"},
    ])
    errors, _ = validate_config(config)
    assert any("overlap" in e for e in errors)


# ------------------------------------------------------------------ schedules

def scheduled_dates(result):
    return [r["date"] for r in result["ledger"]
            if r["event_name"] in ("Scheduled Payment", "Missed Payment")]


def test_weekly_schedule():
    result = run(payment_frequency="weekly", first_payment_date="2025-02-03",
                 projected_term_months=None, payment_amount=200)
    assert scheduled_dates(result)[:4] == [
        "2025-02-03", "2025-02-10", "2025-02-17", "2025-02-24"]


def test_biweekly_schedule():
    result = run(payment_frequency="biweekly", first_payment_date="2025-02-03",
                 projected_term_months=None, payment_amount=400)
    assert scheduled_dates(result)[:3] == ["2025-02-03", "2025-02-17", "2025-03-03"]


def test_monthly_billing_day_clamp_leap_and_non_leap():
    leap = run(funded_date="2024-01-01", first_payment_date="2024-01-31",
               billing_day=31, projected_term_months=None, payment_amount=600)
    assert scheduled_dates(leap)[:3] == ["2024-01-31", "2024-02-29", "2024-03-31"]
    non_leap = run(first_payment_date="2025-01-31", billing_day=31,
                   projected_term_months=None, payment_amount=600)
    assert scheduled_dates(non_leap)[:3] == ["2025-01-31", "2025-02-28", "2025-03-31"]


def test_semi_monthly_schedule_and_amounts():
    result = run(payment_frequency="semi_monthly", first_payment_date="2025-01-15",
                 semi_first_day=1, semi_second_day=15,
                 semi_first_amount=300, semi_second_amount=200,
                 projected_term_months=None)
    payments = rows(result, "Scheduled Payment")[:4]
    assert [(p["date"], p["payment_amount"]) for p in payments] == [
        ("2025-01-15", 200), ("2025-02-01", 300),
        ("2025-02-15", 200), ("2025-03-01", 300)]
    assert result["summary"]["payment_amount"] is None
    assert result["summary"]["semi_first_amount"] == 300
    assert result["summary"]["semi_second_amount"] == 200


def test_semi_monthly_clamped_duplicate_merges():
    result = run(payment_frequency="semi_monthly", first_payment_date="2025-01-30",
                 semi_first_day=30, semi_second_day=31,
                 semi_first_amount=300, semi_second_amount=200,
                 projected_term_months=None)
    feb = [p for p in rows(result, "Scheduled Payment")
           if p["date"].startswith("2025-02")]
    assert len(feb) == 1
    assert feb[0]["date"] == "2025-02-28"
    assert feb[0]["payment_amount"] == pytest.approx(500)
    assert any("merged" in w for w in result["warnings"])


def test_semi_first_payment_must_match_clamped_date():
    config = make_config(payment_frequency="semi_monthly",
                         first_payment_date="2025-01-10",
                         semi_first_day=1, semi_second_day=15,
                         semi_first_amount=300, semi_second_amount=200,
                         projected_term_months=None)
    errors, _ = validate_config(config)
    assert any("first_payment_date" in e for e in errors)


def test_missed_months_skip_all_scheduled_that_month():
    result = run(projected_term_months=None, payment_amount=500,
                 missed_months=[{"month": 2, "year": 2025}])
    assert rows(result, "Scheduled Payment", date="2025-02-01") == []
    missed = rows(result, "Missed Payment", date="2025-02-01")
    assert missed and missed[0]["payment_amount"] == 0


# ------------------------------------------------------------- term <-> payment

def test_term_to_payment_known_example():
    result = run()  # 25000, 8.99% APR, 60 months, actual/365.25
    summary = result["summary"]
    assert summary["payment_amount_source"] == "calculated"
    assert summary["term_source"] == "user"
    # Nominal amortization is ~$518.84; day-count accrual shifts it slightly.
    assert summary["payment_amount"] == pytest.approx(518.84, abs=3.0)
    assert summary["paid_off"] is True
    assert summary["actual_payoff_date"] <= summary["projected_payoff_date"]
    assert summary["projected_payoff_date"] == "2030-01-01"


def test_term_to_payment_semi_equal_amounts():
    result = run(payment_frequency="semi_monthly", first_payment_date="2025-02-01",
                 semi_first_day=1, semi_second_day=15)
    summary = result["summary"]
    assert summary["semi_first_amount"] == summary["semi_second_amount"]
    assert summary["payment_amount_source"] == "calculated"
    assert summary["paid_off"] is True
    assert summary["actual_payoff_date"] <= "2030-01-01"


def test_payment_to_term():
    result = run(projected_term_months=None, payment_amount=518.84)
    summary = result["summary"]
    assert summary["term_source"] == "calculated"
    assert summary["payment_amount_source"] == "user"
    assert summary["paid_off"] is True
    assert summary["actual_term_months"] == pytest.approx(60, abs=2)
    assert summary["projected_term_months"] == summary["actual_term_months"]


def test_both_given_payment_authoritative_final_adjusted():
    result = run(projected_term_months=60, payment_amount=600)
    summary = result["summary"]
    assert summary["payment_amount"] == 600
    assert summary["payment_amount_source"] == "user"
    assert summary["term_source"] == "user"
    assert summary["paid_off"] is True
    assert summary["actual_payoff_date"] < summary["projected_payoff_date"]
    assert summary["final_payment_amount"] < 600
    last_payment = rows(result, "Scheduled Payment")[-1]
    assert last_payment["payment_amount"] == pytest.approx(
        summary["final_payment_amount"])
    assert summary["total_outstanding"] == 0


def test_neither_payment_nor_term_is_error():
    config = make_config(projected_term_months=None, payment_amount=None)
    errors, _ = validate_config(config)
    assert errors


# ------------------------------------------------------------ ledger integrity

def test_ledger_balance_consistency_and_reconciliation():
    result = run(
        interest_type="compound", compounding_frequency="monthly",
        projected_term_months=None, payment_amount=450, missed_payment_fee=25,
        missed_months=[{"month": 4, "year": 2025}],
        one_time_payments=[{"date": "2025-06-15", "amount": 1000}],
    )
    for row in result["ledger"]:
        assert row["total_balance"] == pytest.approx(
            row["principal_balance"] + row["unpaid_interest"] + row["unpaid_fees"],
            abs=0.011)
    s = result["summary"]
    # Principal: paid + remaining = funded + capitalized.
    assert s["total_principal_paid"] + s["remaining_principal"] == pytest.approx(
        s["funded_amount"] + s["total_interest_capitalized"], abs=0.02)
    # Interest: accrued = paid + capitalized + still unpaid.
    assert s["total_interest_accrued"] == pytest.approx(
        s["total_interest_paid"] + s["total_interest_capitalized"]
        + s["remaining_unpaid_interest"], abs=0.02)
    # Fees: accrued = paid + still unpaid.
    assert s["total_fees_accrued"] == pytest.approx(
        s["total_fees_paid"] + s["remaining_unpaid_fees"], abs=0.02)
    # Amount paid = applied + overpayment.
    assert s["total_amount_paid"] == pytest.approx(
        s["total_principal_paid"] + s["total_interest_paid"]
        + s["total_fees_paid"] + s["total_overpayment"], abs=0.02)
    # Ledger payment rows sum to total_amount_paid.
    ledger_paid = sum(r["payment_amount"] for r in result["ledger"])
    assert ledger_paid == pytest.approx(s["total_amount_paid"], abs=0.02)


def test_determinism():
    kwargs = dict(missed_months=[{"month": 3, "year": 2025}],
                  missed_payment_fee=15,
                  one_time_payments=[{"date": "2025-05-05", "amount": 250}])
    assert run(**kwargs) == run(**kwargs)


def test_non_amortizing_loan_horizon_warning():
    result = run(projected_term_months=None, payment_amount=10)
    summary = result["summary"]
    assert summary["paid_off"] is False
    assert summary["actual_payoff_date"] is None
    assert summary["actual_term_months"] is None
    assert summary["total_outstanding"] > 0
    assert any("50-year" in w for w in result["warnings"])
    assert any("negative amortization" in w for w in result["warnings"])


def test_charts_shape():
    result = run()
    charts = result["charts"]
    assert charts["balance_over_time"][0]["date"] == "2025-01-01"
    assert charts["balance_over_time"][-1]["total"] == 0
    assert charts["payment_history"]
    assert all(p["type"] in ("scheduled", "one_time")
               for p in charts["payment_history"])
    last_interest = charts["interest_accrued_vs_paid"][-1]
    assert last_interest["accrued_cumulative"] == pytest.approx(
        result["summary"]["total_interest_accrued"])
    assert charts["split"]["principal"] == pytest.approx(
        result["summary"]["total_principal_paid"])
    assert charts["projected_vs_actual"]["projected_term_months"] == 60


def test_validation_misc():
    config = make_config(first_payment_date="2024-12-01")
    errors, _ = validate_config(config)
    assert any("first_payment_date" in e for e in errors)

    config = make_config(one_time_payments=[{"date": "2024-12-01", "amount": 10}])
    errors, _ = validate_config(config)
    assert any("One-time" in e for e in errors)

    config = make_config(missed_months=[{"month": 3, "year": 2025},
                                        {"month": 3, "year": 2025}])
    errors, warnings = validate_config(config)
    assert not errors
    assert any("Duplicate" in w for w in warnings)
