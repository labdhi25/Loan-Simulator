"""Loan simulation engine. Independent of FastAPI.

All money math is Decimal, quantized to cents. Interest accrues DAILY:
every calendar day after the funded date, until payoff, gets its own
"Interest Accrual" ledger row dated that day. A day's accrual is
principal outstanding at the start of that day (end of the previous day,
including previously capitalized interest) x APR/100 x the selected
day-count convention's year fraction for that single day, rounded to
cents per day. Days whose year fraction is zero (some 30/360 days)
produce no row.

Key conventions (also surfaced in the result `assumptions`):
- Forbearance [start, end] is non-accruing for start..end inclusive:
  no accrual row is dated within the period, and daily accrual resumes
  the day after end.
- A scheduled payment is adjusted down to the total outstanding at the
  moment it is applied (final-payment adjustment); it never overpays.
  A one-time payment is applied in full; any excess over the outstanding
  balance is tracked as overpayment.
- `total_amount_paid` is every dollar actually paid (scheduled adjusted
  amounts + one-time amounts), i.e. applied principal+interest+fees plus
  overpayment.
- Payoff is checked after all of a date's events are processed.
- Horizon: 50 years from the funded date, plus a ledger event cap.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from pydantic import ValidationError

from .daycount import add_months, is_leap, months_between_ceil, year_fraction
from .models import LoanConfig
from .schedule import capitalization_dates, generate_schedule, semi_dates_for_month

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
HORIZON_MONTHS = 600  # 50 years
EVENT_CAP = 100_000

EVENT_ORDERS: dict[int, list[str]] = {
    1: ["accrual", "fee", "payment"],
    2: ["accrual", "payment", "fee"],
    3: ["fee", "accrual", "payment"],
    4: ["fee", "payment", "accrual"],
    5: ["payment", "accrual", "fee"],
    6: ["payment", "fee", "accrual"],
}

EVENT_ORDER_DESCRIPTIONS = {
    1: "interest accrual/capitalization, then fee accrual, then payment",
    2: "interest accrual/capitalization, then payment, then fee accrual",
    3: "fee accrual, then interest accrual/capitalization, then payment",
    4: "fee accrual, then payment, then interest accrual/capitalization",
    5: "payment, then interest accrual/capitalization, then fee accrual",
    6: "payment, then fee accrual, then interest accrual/capitalization",
}


def money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def _num(value: Decimal) -> float:
    """Decimal money -> JSON number rounded to 2dp (no -0.0)."""
    result = float(money(value))
    return 0.0 if result == 0 else result


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------

def parse_config(data) -> tuple[LoanConfig | None, list[str]]:
    """Parse raw JSON into a LoanConfig, returning error strings."""
    if not isinstance(data, dict):
        return None, ["Request body must be a JSON object (LoanConfig)."]
    try:
        return LoanConfig.model_validate(data), []
    except ValidationError as exc:
        errors = []
        for err in exc.errors():
            loc = ".".join(str(part) for part in err["loc"]) or "body"
            errors.append(f"{loc}: {err['msg']}")
        return None, errors


def validate_config(config: LoanConfig) -> tuple[list[str], list[str]]:
    """Semantic validation beyond field constraints. Returns (errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []

    if config.first_payment_date < config.funded_date:
        errors.append("first_payment_date must be on or after funded_date.")

    if config.interest_type == "compound":
        if config.compounding_frequency is None:
            errors.append(
                "compounding_frequency is required when interest_type is 'compound'."
            )
        if config.unpaid_interest_treatment != "keep_outstanding":
            warnings.append(
                "unpaid_interest_treatment only applies to simple interest and "
                "is ignored for compound interest."
            )
    elif config.compounding_frequency not in (None, "monthly"):
        warnings.append(
            "compounding_frequency only applies to compound interest and is "
            "ignored for simple interest."
        )

    semi = config.payment_frequency == "semi_monthly"
    if semi:
        if config.semi_first_day is None or config.semi_second_day is None:
            errors.append(
                "semi_first_day and semi_second_day are required for "
                "semi_monthly payments."
            )
        elif config.semi_first_day == config.semi_second_day:
            errors.append("semi_first_day and semi_second_day must differ.")
        else:
            clamped = semi_dates_for_month(
                config, config.first_payment_date.year, config.first_payment_date.month
            )
            if config.first_payment_date not in clamped:
                errors.append(
                    "first_payment_date must match one of the clamped semi-monthly "
                    f"due dates in its month ({', '.join(d.isoformat() for d in clamped)})."
                )
        amounts_given = [config.semi_first_amount is not None,
                         config.semi_second_amount is not None]
        if any(amounts_given) and not all(amounts_given):
            errors.append(
                "semi_first_amount and semi_second_amount must be provided "
                "together (both or neither)."
            )
        if not any(amounts_given) and config.projected_term_months is None:
            errors.append(
                "Provide semi_first_amount and semi_second_amount, or a "
                "projected_term_months from which they can be calculated."
            )
        if config.payment_amount is not None:
            warnings.append(
                "payment_amount is not used for semi_monthly payments and is ignored."
            )
    else:
        if config.payment_amount is None and config.projected_term_months is None:
            errors.append(
                "Provide payment_amount, or a projected_term_months from which "
                "the payment can be calculated."
            )
        if any(v is not None for v in (
            config.semi_first_day, config.semi_second_day,
            config.semi_first_amount, config.semi_second_amount,
        )):
            warnings.append(
                "Semi-monthly fields only apply to semi_monthly payments and "
                "are ignored."
            )

    if config.projected_term_months is not None:
        target = add_months(config.funded_date, config.projected_term_months)
        if target < config.first_payment_date:
            errors.append(
                "projected_term_months ends before first_payment_date; the loan "
                "cannot be repaid before the first payment is due."
            )

    for payment in config.one_time_payments:
        if payment.date < config.funded_date:
            errors.append(
                f"One-time payment on {payment.date.isoformat()} is before "
                "funded_date."
            )

    periods = sorted(config.forbearance_periods, key=lambda p: p.start_date)
    for period in periods:
        if period.end_date < period.start_date:
            errors.append(
                f"Forbearance end_date {period.end_date.isoformat()} is before "
                f"its start_date {period.start_date.isoformat()}."
            )
        if period.start_date < config.funded_date:
            errors.append(
                f"Forbearance starting {period.start_date.isoformat()} begins "
                "before funded_date."
            )
    for prev, curr in zip(periods, periods[1:]):
        if curr.start_date <= prev.end_date:
            errors.append(
                "Forbearance periods overlap: "
                f"{prev.start_date.isoformat()}..{prev.end_date.isoformat()} and "
                f"{curr.start_date.isoformat()}..{curr.end_date.isoformat()}."
            )

    seen: set[tuple[int, int]] = set()
    for missed in config.missed_months:
        key = (missed.year, missed.month)
        if key in seen:
            warnings.append(
                f"Duplicate missed month {missed.month:02d}/{missed.year} "
                "was de-duplicated."
            )
        seen.add(key)
        if (missed.year, missed.month) < (config.funded_date.year, config.funded_date.month):
            warnings.append(
                f"Missed month {missed.month:02d}/{missed.year} is before the "
                "funded date and has no effect."
            )

    return errors, warnings


# --------------------------------------------------------------------------
# Waterfall allocation (pure, unit-tested directly)
# --------------------------------------------------------------------------

def allocate_payment(
    principal: Decimal,
    unpaid_interest: Decimal,
    unpaid_fees: Decimal,
    amount: Decimal,
    waterfall: str,
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """Allocate `amount` in waterfall order.

    Returns (principal_applied, interest_applied, fees_applied, overpayment).
    Each category is capped at its balance; the excess is overpayment.
    """
    balances = {"P": principal, "I": unpaid_interest, "F": unpaid_fees}
    applied = {"P": ZERO, "I": ZERO, "F": ZERO}
    remaining = amount
    for letter in waterfall.split("-"):
        take = min(remaining, balances[letter])
        if take < 0:
            take = ZERO
        applied[letter] = take
        remaining -= take
    return applied["P"], applied["I"], applied["F"], remaining


# --------------------------------------------------------------------------
# Core simulation run
# --------------------------------------------------------------------------

@dataclass
class _Run:
    ledger: list[dict] = field(default_factory=list)
    payment_history: list[dict] = field(default_factory=list)
    balance_over_time: list[dict] = field(default_factory=list)
    interest_series: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    paid_off: bool = False
    payoff_date: date | None = None
    final_payment_amount: Decimal | None = None
    principal: Decimal = ZERO
    unpaid_interest: Decimal = ZERO
    unpaid_fees: Decimal = ZERO
    total_principal_paid: Decimal = ZERO
    total_interest_paid: Decimal = ZERO
    total_fees_paid: Decimal = ZERO
    total_amount_paid: Decimal = ZERO
    total_interest_accrued: Decimal = ZERO
    total_interest_capitalized: Decimal = ZERO
    total_fees_accrued: Decimal = ZERO
    total_overpayment: Decimal = ZERO

    @property
    def total_outstanding(self) -> Decimal:
        return self.principal + self.unpaid_interest + self.unpaid_fees


def _run_simulation(
    config: LoanConfig,
    payment_amount: Decimal | None,
    semi_first_amount: Decimal | None,
    semi_second_amount: Decimal | None,
    horizon: date,
    lightweight: bool = False,
) -> _Run:
    """Chronological daily simulation.

    `lightweight=True` skips ledger/chart/payment-history row building
    (identical daily-accrual math and balances) for the term->payment
    binary search, which runs the engine many times.
    """
    run = _Run()
    funded = money(config.funded_amount)
    run.principal = funded
    fee_amount = money(config.missed_payment_fee)

    schedule_warnings: list[str] = []
    schedule = generate_schedule(
        config, payment_amount, semi_first_amount, semi_second_amount,
        horizon, schedule_warnings,
    )
    run.warnings.extend(schedule_warnings)

    one_times = sorted(
        (p for p in config.one_time_payments if p.date <= horizon),
        key=lambda p: p.date,
    )
    if len(one_times) < len(config.one_time_payments):
        run.warnings.append(
            "One-time payment(s) beyond the 50-year simulation horizon were ignored."
        )
    cap_dates = set(capitalization_dates(config, horizon))
    periods = sorted(config.forbearance_periods, key=lambda p: p.start_date)
    # Interest accrued *during* each forbearance period. Accrual is excluded
    # during forbearance, so this normally stays zero; it is tracked so the
    # "during" capitalization scope has a defined amount.
    accrued_during: dict[int, Decimal] = {id(p): ZERO for p in periods}

    # --- missed-payment fee determination, per calendar month -------------
    scheduled_by_month: dict[tuple[int, int], list] = {}
    for entry in schedule:
        scheduled_by_month.setdefault((entry.date.year, entry.date.month), []).append(entry)
    one_time_by_month: dict[tuple[int, int], Decimal] = {}
    for payment in config.one_time_payments:
        key = (payment.date.year, payment.date.month)
        one_time_by_month[key] = one_time_by_month.get(key, ZERO) + money(payment.amount)

    fee_by_date: dict[date, Decimal] = {}
    waived_fee_dates: dict[date, tuple[int, int]] = {}
    for (year, month), entries in scheduled_by_month.items():
        missed_entries = [e for e in entries if e.missed]
        if not missed_entries or fee_amount <= 0:
            continue
        first_missed = min(e.date for e in missed_entries)
        scheduled_obligation = sum((e.amount for e in entries), ZERO)
        one_time_total = one_time_by_month.get((year, month), ZERO)
        if one_time_total >= scheduled_obligation:
            waived_fee_dates[first_missed] = (year, month)
        else:
            fee_by_date[first_missed] = fee_amount

    # --- assemble event dates ---------------------------------------------
    scheduled_by_date: dict[date, list] = {}
    for entry in schedule:
        scheduled_by_date.setdefault(entry.date, []).append(entry)
    one_time_by_date: dict[date, list] = {}
    for payment in one_times:
        one_time_by_date.setdefault(payment.date, []).append(payment)
    fb_start_by_date: dict[date, list] = {}
    fb_end_by_date: dict[date, list] = {}
    for period in periods:
        if period.start_date <= horizon:
            fb_start_by_date.setdefault(period.start_date, []).append(period)
        if period.end_date <= horizon:
            fb_end_by_date.setdefault(period.end_date, []).append(period)

    # Interest accrues daily, so every calendar day from funding through
    # the horizon is processed (the loop breaks at payoff).
    apr_rate = config.apr / Decimal(100)
    # Single-day year fractions: constant for the actual/* conventions
    # (actual/actual depends only on the previous day's year); 30/360
    # varies by date and is computed per day.
    _daily_fraction = {
        "actual/365": Decimal(1) / Decimal(365),
        "actual/360": Decimal(1) / Decimal(360),
        "actual/365.25": Decimal(1) / Decimal("365.25"),
    }.get(config.day_count)
    fb_index = 0

    event_id = 0
    current = config.funded_date
    one_day = timedelta(days=1)
    while current <= horizon:
        sequence = 0
        principal_at_day_start = run.principal
        last_payment_today: Decimal | None = None
        while fb_index < len(periods) and periods[fb_index].end_date < current:
            fb_index += 1
        in_forbearance = (
            fb_index < len(periods)
            and periods[fb_index].start_date <= current <= periods[fb_index].end_date
        )

        def add_row(event_name, note, payment=ZERO, principal_applied=ZERO,
                    interest_applied=ZERO, fees_applied=ZERO, accrued=ZERO,
                    fee_accrued=ZERO, capitalized=ZERO):
            nonlocal event_id, sequence
            event_id += 1
            sequence += 1
            if lightweight:
                return
            run.ledger.append({
                "event_id": event_id,
                "date": current.isoformat(),
                "sequence": sequence,
                "event_name": event_name,
                "payment_amount": _num(payment),
                "principal_applied": _num(principal_applied),
                "interest_applied": _num(interest_applied),
                "fees_applied": _num(fees_applied),
                "interest_accrued": _num(accrued),
                "fee_accrued": _num(fee_accrued),
                "interest_capitalized": _num(capitalized),
                "principal_balance": _num(run.principal),
                "unpaid_interest": _num(run.unpaid_interest),
                "unpaid_fees": _num(run.unpaid_fees),
                "total_balance": _num(run.total_outstanding),
                "note": note,
            })

        def capitalize(amount: Decimal, note: str):
            amount = money(min(amount, run.unpaid_interest))
            if amount <= 0:
                return
            run.unpaid_interest -= amount
            run.principal += amount
            run.total_interest_capitalized += amount
            for period in periods:
                if accrued_during[id(period)] > 0:
                    accrued_during[id(period)] = max(
                        ZERO, accrued_during[id(period)] - amount
                    )
            add_row("Interest Capitalization", note, capitalized=amount)

        if not lightweight:
            # Funding is always first on its date.
            if current == config.funded_date:
                add_row("Loan Funding",
                        f"Loan funded: ${_num(funded):,.2f} at {_num(config.apr)}% APR.")
            # Forbearance markers.
            for period in fb_start_by_date.get(current, []):
                add_row("Forbearance Start",
                        f"Forbearance begins; no interest accrues from "
                        f"{period.start_date.isoformat()} through "
                        f"{period.end_date.isoformat()} inclusive.")
            for period in fb_end_by_date.get(current, []):
                note = "Forbearance ends; daily interest accrual resumes the following day."
                if period.capitalize_at_end:
                    note += (f" Unpaid interest (scope: {period.capitalization_scope}) "
                             "is capitalized in the accrual step.")
                add_row("Forbearance End", note)

        # Daily accrual for `current`: year fraction of the single day
        # (current - 1, current], on the principal outstanding at the start
        # of the day, regardless of posting order today. No accrual on the
        # funded date or on forbearance days; zero-fraction days (30/360)
        # produce no row.
        accrual_amount = ZERO
        accrual_today = False
        if current > config.funded_date and principal_at_day_start > 0 \
                and not in_forbearance:
            if _daily_fraction is not None:
                fraction = _daily_fraction
            elif config.day_count == "actual/actual":
                fraction = Decimal(1) / Decimal(
                    366 if is_leap((current - one_day).year) else 365)
            else:  # 30/360
                fraction = year_fraction(current - one_day, current, config.day_count)
            if fraction > 0:
                accrual_today = True
                accrual_amount = money(principal_at_day_start * apr_rate * fraction)

        def accrual_category():
            if accrual_today:
                run.unpaid_interest += accrual_amount
                run.total_interest_accrued += accrual_amount
                if not lightweight:
                    add_row(
                        "Interest Accrual",
                        f"Daily interest accrual for {current.isoformat()} "
                        f"({config.day_count}) on principal "
                        f"${_num(principal_at_day_start):,.2f}.",
                        accrued=accrual_amount,
                    )
                else:
                    # Keep event counting identical without building the row.
                    add_row("Interest Accrual", "", accrued=accrual_amount)
            if current in cap_dates and run.unpaid_interest > 0:
                capitalize(
                    run.unpaid_interest,
                    f"Compound interest capitalization "
                    f"({config.compounding_frequency}); all unpaid interest "
                    "added to principal.",
                )
            for period in fb_end_by_date.get(current, []):
                if not period.capitalize_at_end:
                    continue
                if period.capitalization_scope == "all":
                    amount = run.unpaid_interest
                    note = ("Forbearance-end capitalization of all outstanding "
                            "unpaid interest.")
                else:
                    amount = min(run.unpaid_interest, accrued_during[id(period)])
                    note = ("Forbearance-end capitalization of interest accrued "
                            "during the forbearance period (no interest accrues "
                            "during forbearance, so this is normally $0.00).")
                if amount > 0:
                    capitalize(amount, note)
                else:
                    add_row("Interest Capitalization",
                            note + " Nothing to capitalize.", capitalized=ZERO)

        def fee_category():
            if current in waived_fee_dates and not lightweight:
                year, month = waived_fee_dates[current]
                run.warnings.append(
                    f"Missed-payment fee for {month:02d}/{year} waived: one-time "
                    "payments that month covered the scheduled obligation."
                )
            amount = fee_by_date.get(current)
            if amount:
                run.unpaid_fees += amount
                run.total_fees_accrued += amount
                add_row("Fee Accrual",
                        "Missed-payment fee assessed (once for this calendar "
                        "month, on the first missed payment date).",
                        fee_accrued=amount)

        def apply_payment(amount: Decimal, event_name: str, kind: str,
                          scheduled_amount: Decimal | None = None):
            nonlocal last_payment_today
            unpaid_interest_before = run.unpaid_interest
            p_applied, i_applied, f_applied, over = allocate_payment(
                run.principal, run.unpaid_interest, run.unpaid_fees,
                amount, config.waterfall,
            )
            run.principal -= p_applied
            run.unpaid_interest -= i_applied
            run.unpaid_fees -= f_applied
            run.total_principal_paid += p_applied
            run.total_interest_paid += i_applied
            run.total_fees_paid += f_applied
            run.total_amount_paid += amount
            run.total_overpayment += over
            last_payment_today = amount
            if lightweight:
                add_row(event_name, "", payment=amount,
                        principal_applied=p_applied, interest_applied=i_applied,
                        fees_applied=f_applied)
            else:
                notes = [f"Allocated via {config.waterfall} waterfall."]
                if scheduled_amount is not None and amount < scheduled_amount:
                    notes.append(
                        f"Final payment adjusted down from "
                        f"${_num(scheduled_amount):,.2f} to the exact outstanding "
                        "balance."
                    )
                if over > 0:
                    notes.append(
                        f"Overpayment of ${_num(over):,.2f} exceeds the outstanding "
                        "balance and is unapplied."
                    )
                    run.warnings.append(
                        f"Overpayment of ${_num(over):,.2f} on "
                        f"{current.isoformat()} exceeds the outstanding balance."
                    )
                add_row(event_name, " ".join(notes), payment=amount,
                        principal_applied=p_applied, interest_applied=i_applied,
                        fees_applied=f_applied)
            if amount > 0 and not lightweight:
                run.payment_history.append({
                    "date": current.isoformat(),
                    "amount": _num(amount),
                    "type": kind,
                })
            # Simple interest: an insufficient payment (less than the unpaid
            # interest outstanding before it) capitalizes the remaining
            # unpaid interest after the payment, if so elected.
            if (
                config.interest_type == "simple"
                and config.unpaid_interest_treatment == "capitalize"
                and ZERO < amount < unpaid_interest_before
                and run.unpaid_interest > 0
            ):
                capitalize(
                    run.unpaid_interest,
                    "Insufficient payment (less than unpaid interest before the "
                    "payment); remaining unpaid interest capitalized.",
                )

        def payment_category():
            for entry in scheduled_by_date.get(current, []):
                if entry.missed:
                    if lightweight:
                        add_row("Missed Payment", "", payment=ZERO)
                    else:
                        note = (f"Scheduled payment of ${_num(entry.amount):,.2f} "
                                "missed (missed month).")
                        if current in fee_by_date:
                            note += " A missed-payment fee is assessed this month."
                        elif current in waived_fee_dates:
                            note += (" Missed-payment fee waived by one-time "
                                     "payment(s) this month.")
                        add_row("Missed Payment", note, payment=ZERO)
                else:
                    outstanding = run.total_outstanding
                    actual = min(entry.amount, outstanding) if outstanding > 0 else ZERO
                    apply_payment(actual, "Scheduled Payment", "scheduled",
                                  scheduled_amount=entry.amount)
            for payment in one_time_by_date.get(current, []):
                apply_payment(money(payment.amount), "One-Time Payment", "one_time")

        categories = {
            "accrual": accrual_category,
            "fee": fee_category,
            "payment": payment_category,
        }
        for category in EVENT_ORDERS[config.event_order]:
            categories[category]()

        # Payoff is determined after all of the date's events.
        if current >= config.funded_date and run.total_outstanding == 0 \
                and run.total_amount_paid > 0:
            run.paid_off = True
            run.payoff_date = current
            run.final_payment_amount = last_payment_today
            add_row("Loan Payoff",
                    "" if lightweight else
                    "Principal, unpaid interest, and unpaid fees are all zero; "
                    "loan paid off.")

        if not lightweight:
            run.balance_over_time.append({
                "date": current.isoformat(),
                "principal": _num(run.principal),
                "unpaid_interest": _num(run.unpaid_interest),
                "unpaid_fees": _num(run.unpaid_fees),
                "total": _num(run.total_outstanding),
            })
            run.interest_series.append({
                "date": current.isoformat(),
                "accrued_cumulative": _num(run.total_interest_accrued),
                "paid_cumulative": _num(run.total_interest_paid),
            })

        if run.paid_off:
            break
        if event_id >= EVENT_CAP:
            run.warnings.append(
                f"Simulation stopped at the {EVENT_CAP:,}-event cap before payoff."
            )
            break
        current += one_day

    return run


# --------------------------------------------------------------------------
# Term <-> payment solving
# --------------------------------------------------------------------------

def _estimate_payment(config: LoanConfig, term_months: int) -> Decimal:
    """Nominal-amortization estimate, used only to bracket the binary search."""
    payments_per_year = {
        "weekly": 52, "biweekly": 26, "monthly": 12, "semi_monthly": 24,
    }[config.payment_frequency]
    n = max(1.0, term_months * payments_per_year / 12)
    r = float(config.apr) / 100 / payments_per_year
    principal = float(config.funded_amount)
    if r <= 0:
        estimate = principal / n
    else:
        estimate = principal * r / (1 - (1 + r) ** -n)
    return Decimal(str(estimate))


def _baseline_config(config: LoanConfig) -> LoanConfig:
    """The loan without optional events: no missed months, no one-time
    payments, no forbearance. Projected term/payment are defined on this
    baseline; the actual simulation applies the events on top, so missed
    payments/forbearance extend the actual term beyond the projected
    term and one-time payments shorten it."""
    return config.model_copy(update={
        "missed_months": [],
        "one_time_payments": [],
        "forbearance_periods": [],
    })


def _calculate_payment(config: LoanConfig) -> Decimal:
    """Smallest cent payment (per scheduled payment; equal semi amounts)
    that pays the BASELINE loan (no missed months, one-time payments, or
    forbearance) off on or before funded_date + term months.

    Binary search over cents, using the simulation engine itself, so
    day-count, interest type, waterfall, event order and capitalization
    are honored. Optional events are deliberately excluded: the payment
    is the standard payment for the entered term, and events then move
    the actual payoff earlier or later than projected.
    """
    term = config.projected_term_months
    assert term is not None
    target = add_months(config.funded_date, term)
    semi = config.payment_frequency == "semi_monthly"
    baseline = _baseline_config(config)

    def pays_off_by_target(cents: int) -> bool:
        amount = Decimal(cents) / Decimal(100)
        if semi:
            run = _run_simulation(baseline, None, amount, amount, target,
                                  lightweight=True)
        else:
            run = _run_simulation(baseline, amount, None, None, target,
                                  lightweight=True)
        return run.paid_off and run.payoff_date is not None and run.payoff_date <= target

    if pays_off_by_target(1):
        return CENT
    estimate_cents = max(100, math.ceil(float(_estimate_payment(config, term)) * 150))
    hi = estimate_cents
    # Generous cap: principal plus simple interest over the term, doubled,
    # plus fees -- a payment above this cannot be the binding constraint
    # unless no payment is scheduled before the target at all.
    cap = int(float(config.funded_amount) * (1 + float(config.apr) / 100 * term / 12 + 1) * 200) + 100_00
    while not pays_off_by_target(hi):
        if hi >= cap:
            raise ValueError(
                "Cannot calculate a payment that pays off the loan by "
                f"{target.isoformat()} (projected_term_months={term}); check "
                "the first payment date against the term."
            )
        hi = min(hi * 2, cap)
    lo = 2
    while lo < hi:
        mid = (lo + hi) // 2
        if pays_off_by_target(mid):
            hi = mid
        else:
            lo = mid + 1
    return Decimal(lo) / Decimal(100)


def _downsample(points: list[dict], max_points: int = 2000) -> list[dict]:
    """Evenly thin a chart series to at most `max_points`, keeping the
    first and last points. The ledger is never downsampled."""
    if len(points) <= max_points:
        return points
    stride = math.ceil(len(points) / max_points)
    sampled = points[::stride]
    if sampled[-1] is not points[-1]:
        sampled.append(points[-1])
    return sampled


# --------------------------------------------------------------------------
# Public simulate()
# --------------------------------------------------------------------------

def simulate(config: LoanConfig) -> dict:
    """Run a full simulation. Raises ValueError with '; '-joined messages
    if the config is semantically invalid."""
    errors, validation_warnings = validate_config(config)
    if errors:
        raise ValueError("; ".join(errors))

    semi = config.payment_frequency == "semi_monthly"
    payment_amount: Decimal | None = None
    semi_first: Decimal | None = None
    semi_second: Decimal | None = None

    if semi and config.semi_first_amount is not None:
        semi_first = money(config.semi_first_amount)
        semi_second = money(config.semi_second_amount)  # type: ignore[arg-type]
        payment_source = "user"
    elif not semi and config.payment_amount is not None:
        payment_amount = money(config.payment_amount)
        payment_source = "user"
    else:
        calculated = _calculate_payment(config)
        if semi:
            semi_first = semi_second = calculated
        else:
            payment_amount = calculated
        payment_source = "calculated"

    term_source = "user" if config.projected_term_months is not None else "calculated"
    horizon = add_months(config.funded_date, HORIZON_MONTHS)
    run = _run_simulation(config, payment_amount, semi_first, semi_second, horizon)

    warnings: list[str] = []
    for warning in validation_warnings + run.warnings:
        if warning not in warnings:
            warnings.append(warning)

    # Negative-amortization style warning: regular payment vs. interest
    # accruing over one payment period on the funded principal.
    period_fraction = {
        "weekly": Decimal(7) / Decimal("365.25"),
        "biweekly": Decimal(14) / Decimal("365.25"),
        "monthly": Decimal(1) / Decimal(12),
        "semi_monthly": Decimal(1) / Decimal(24),
    }[config.payment_frequency]
    interest_per_period = money(
        money(config.funded_amount) * config.apr / Decimal(100) * period_fraction
    )
    regular_payment = semi_first if semi else payment_amount
    if regular_payment is not None and regular_payment <= interest_per_period:
        warnings.append(
            "Scheduled payment does not cover the interest accruing each "
            "period on the initial principal (negative amortization risk); "
            "the balance may not decline."
        )

    actual_term = (
        months_between_ceil(config.funded_date, run.payoff_date)
        if run.paid_off and run.payoff_date else None
    )
    if config.projected_term_months is not None:
        projected_term = config.projected_term_months
        projected_payoff = add_months(config.funded_date, projected_term)
    else:
        # Payment entered: projected term/payoff come from the baseline
        # loan (same payment, no optional events), so missed payments or
        # forbearance make the actual term longer than projected and
        # one-time payments make it shorter.
        baseline_run = _run_simulation(
            _baseline_config(config), payment_amount, semi_first,
            semi_second, horizon, lightweight=True,
        )
        if baseline_run.paid_off and baseline_run.payoff_date:
            projected_term = months_between_ceil(
                config.funded_date, baseline_run.payoff_date)
            projected_payoff = baseline_run.payoff_date
        else:
            projected_term = HORIZON_MONTHS
            projected_payoff = horizon

    if not run.paid_off:
        warnings.append(
            "Loan is not paid off within the 50-year simulation horizon "
            f"({horizon.isoformat()}); remaining balance is "
            f"${_num(run.total_outstanding):,.2f}. The scheduled payment may "
            "be too small to amortize the loan."
        )

    assumptions = _assumptions(config, payment_source, term_source)

    summary = {
        "funded_amount": _num(config.funded_amount),
        "apr": float(config.apr),
        "interest_type": config.interest_type,
        "compounding_frequency": (
            config.compounding_frequency if config.interest_type == "compound" else None
        ),
        "day_count": config.day_count,
        "waterfall": config.waterfall,
        "event_order": config.event_order,
        "payment_frequency": config.payment_frequency,
        "projected_term_months": projected_term,
        "actual_term_months": actual_term,
        "funded_date": config.funded_date.isoformat(),
        "first_payment_date": config.first_payment_date.isoformat(),
        "projected_payoff_date": projected_payoff.isoformat(),
        "actual_payoff_date": run.payoff_date.isoformat() if run.payoff_date else None,
        "paid_off": run.paid_off,
        "payment_amount": _num(payment_amount) if payment_amount is not None else None,
        "semi_first_amount": _num(semi_first) if semi_first is not None else None,
        "semi_second_amount": _num(semi_second) if semi_second is not None else None,
        "payment_amount_source": payment_source,
        "term_source": term_source,
        "final_payment_amount": (
            _num(run.final_payment_amount)
            if run.final_payment_amount is not None else None
        ),
        "total_principal_paid": _num(run.total_principal_paid),
        "total_interest_paid": _num(run.total_interest_paid),
        "total_fees_paid": _num(run.total_fees_paid),
        "total_amount_paid": _num(run.total_amount_paid),
        "total_interest_accrued": _num(run.total_interest_accrued),
        "total_interest_capitalized": _num(run.total_interest_capitalized),
        "total_fees_accrued": _num(run.total_fees_accrued),
        "total_overpayment": _num(run.total_overpayment),
        "remaining_principal": _num(run.principal),
        "remaining_unpaid_interest": _num(run.unpaid_interest),
        "remaining_unpaid_fees": _num(run.unpaid_fees),
        "total_outstanding": _num(run.total_outstanding),
    }

    return {
        "summary": summary,
        "ledger": run.ledger,
        "charts": {
            "balance_over_time": _downsample(run.balance_over_time),
            "payment_history": run.payment_history,
            "interest_accrued_vs_paid": _downsample(run.interest_series),
            "split": {
                "principal": _num(run.total_principal_paid),
                "interest": _num(run.total_interest_paid),
                "fees": _num(run.total_fees_paid),
            },
            "projected_vs_actual": {
                "projected_term_months": projected_term,
                "actual_term_months": actual_term,
                "projected_payoff_date": projected_payoff.isoformat(),
                "actual_payoff_date": (
                    run.payoff_date.isoformat() if run.payoff_date else None
                ),
            },
        },
        "warnings": warnings,
        "assumptions": assumptions,
    }


def _assumptions(config: LoanConfig, payment_source: str, term_source: str) -> list[str]:
    assumptions = [
        f"Day-count convention: {config.day_count}. Interest accrues daily: "
        "each calendar day after the funded date, until payoff, has its own "
        "Interest Accrual ledger row dated that day, equal to principal x "
        "APR/100 x the year fraction for that single day, rounded to cents "
        "per day. Days with a zero year fraction (some 30/360 days) have no "
        "accrual row.",
        "A day's accrual is computed on the principal outstanding at the "
        "start of that day (end of the previous day, including previously "
        "capitalized interest), regardless of the same-day posting order; "
        "a payment therefore reduces accrual from the following day.",
        f"Same-day event order {config.event_order}: "
        f"{EVENT_ORDER_DESCRIPTIONS[config.event_order]}. Interest accrual "
        "and capitalization are one category (accrual posts before "
        "capitalization, as separate ledger rows). Funding posts first on "
        "its date.",
        f"Payments are allocated via the {config.waterfall} waterfall "
        "(I=unpaid interest, P=principal, F=unpaid fees), each category "
        "capped at its balance.",
        "A scheduled payment is adjusted down to the exact outstanding "
        "balance when that is smaller (final-payment adjustment). A one-time "
        "payment is applied in full; any excess is tracked as overpayment.",
        "Payoff is checked after all events on a date are processed; the "
        "schedule stops after payoff.",
        "Simulation horizon is 50 years from the funded date.",
    ]
    if config.interest_type == "simple":
        assumptions.append(
            "Simple interest accrues daily on principal only; daily accruals "
            "accumulate as unpaid interest with no periodic capitalization."
        )
        if config.unpaid_interest_treatment == "capitalize":
            assumptions.append(
                "If a payment is smaller than the unpaid interest outstanding "
                "before it, the remaining unpaid interest is capitalized "
                "immediately after that payment."
            )
        else:
            assumptions.append(
                "Unpaid interest is kept outstanding (not capitalized) after "
                "an insufficient payment."
            )
    else:
        assumptions.append(
            f"Compound interest: interest accrues daily and all unpaid "
            f"interest is capitalized {config.compounding_frequency}, first "
            "on the first billing date after the funded date (billing day "
            "clamped to month end) and then at that frequency, including "
            "during missed-payment months and forbearance. Capitalized "
            "interest becomes principal and itself accrues interest."
        )
    if config.forbearance_periods:
        assumptions.append(
            "Forbearance: no daily interest accrues on any day from the start "
            "date through the end date inclusive (no accrual rows dated "
            "within the period); daily accrual resumes the day after the end "
            "date. "
            "Scheduled payments continue during forbearance unless the month "
            "is also a missed month."
        )
    if config.missed_months:
        assumptions.append(
            "Missed months skip all scheduled payments in that calendar "
            "month; the schedule extends until payoff or the horizon."
        )
        if config.missed_payment_fee > 0:
            assumptions.append(
                "The missed-payment fee is assessed once per calendar month "
                "with missed scheduled payments, on the first missed payment "
                "date that month. It is waived if one-time payments in that "
                "month total at least that month's scheduled obligation; a "
                "partial one-time payment does not waive it."
            )
    if payment_source == "calculated":
        assumptions.append(
            "Payment amount was calculated (binary search over cents using "
            "this engine) as the smallest scheduled payment that pays the "
            "baseline loan -- without missed months, one-time payments, or "
            "forbearance -- off on or before funded_date + "
            "projected_term_months. Optional events are then applied on "
            "top of that payment, so they move the actual payoff earlier "
            "or later than the projected payoff."
            + (" Semi-monthly amounts are equal." if config.payment_frequency == "semi_monthly" else "")
        )
    if term_source == "calculated":
        assumptions.append(
            "Projected term/payoff were calculated from the baseline loan "
            "(entered payment, without missed months, one-time payments, "
            "or forbearance); the actual term/payoff reflect those events, "
            "so actual can be longer (missed/forbearance) or shorter "
            "(one-time payments) than projected."
        )
    assumptions.append(
        "Scheduled payments start on first_payment_date and continue by "
        "payment frequency (weekly +7 days, bi-weekly +14 days, monthly "
        "on the first payment date's day-of-month clamped to month end, "
        "semi-monthly on its two selected days). The billing day is the "
        "billing/statement day and does not set payment dates."
    )
    if config.payment_frequency == "semi_monthly":
        assumptions.append(
            "Semi-monthly schedule: both selected days clamped to month end "
            "each month, amounts mapped to their respective days; clamped "
            "duplicate dates merge into one payment with amounts summed."
        )
    return assumptions
