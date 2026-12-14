"""Scheduled-payment and capitalization-date generation."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from .daycount import add_months, clamp_day
from .models import LoanConfig


@dataclass(frozen=True)
class ScheduledPayment:
    date: date
    amount: Decimal
    missed: bool


def semi_dates_for_month(config: LoanConfig, year: int, month: int) -> list[date]:
    """Clamped semi-monthly due dates in a month (may contain a duplicate)."""
    assert config.semi_first_day is not None and config.semi_second_day is not None
    return [
        clamp_day(year, month, config.semi_first_day),
        clamp_day(year, month, config.semi_second_day),
    ]


def generate_schedule(
    config: LoanConfig,
    payment_amount: Decimal | None,
    semi_first_amount: Decimal | None,
    semi_second_amount: Decimal | None,
    horizon: date,
    warnings: list[str] | None = None,
) -> list[ScheduledPayment]:
    """All scheduled payments from first_payment_date through `horizon`.

    - weekly: every 7 days from first_payment_date
    - biweekly: every 14 days from first_payment_date
    - monthly: on first_payment_date, then monthly on the same
      day-of-month as first_payment_date (anchor day preserved, clamped
      to month end, e.g. Jan 31 -> Feb 28/29 -> Mar 31). The billing
      day never determines payment dates.
    - semi_monthly: both selected days clamped each month, amounts mapped
      to their respective days, only dates >= first_payment_date; clamped
      duplicate dates in a month merge (amounts summed) with a warning

    Payments falling in a missed month are flagged `missed`.
    """
    missed = {(m.year, m.month) for m in config.missed_months}
    first = config.first_payment_date
    raw: list[tuple[date, Decimal]] = []

    if config.payment_frequency in ("weekly", "biweekly"):
        assert payment_amount is not None
        step = timedelta(days=7 if config.payment_frequency == "weekly" else 14)
        current = first
        while current <= horizon:
            raw.append((current, payment_amount))
            current += step
    elif config.payment_frequency == "monthly":
        assert payment_amount is not None
        k = 0
        while True:
            # Anchor on the first payment date's day-of-month; add_months
            # clamps to month end without drift (Jan 31 -> Feb 28/29 ->
            # Mar 31). billing_day plays no role in payment dates.
            due = add_months(first, k)
            if due > horizon:
                break
            raw.append((due, payment_amount))
            k += 1
    elif config.payment_frequency == "semi_monthly":
        assert semi_first_amount is not None and semi_second_amount is not None
        assert config.semi_first_day is not None and config.semi_second_day is not None
        year, month = first.year, first.month
        warned_merge = False
        while date(year, month, 1) <= horizon:
            entries = [
                (clamp_day(year, month, config.semi_first_day), semi_first_amount),
                (clamp_day(year, month, config.semi_second_day), semi_second_amount),
            ]
            merged: dict[date, Decimal] = {}
            for due, amount in entries:
                if due in merged and warnings is not None and not warned_merge \
                        and first <= due <= horizon:
                    warnings.append(
                        "Semi-monthly days clamp to the same date in some months "
                        f"(e.g. {due.isoformat()}); those payments are merged into "
                        "a single payment with the amounts summed."
                    )
                    warned_merge = True
                merged[due] = merged.get(due, Decimal("0")) + amount
            for due in sorted(merged):
                if first <= due <= horizon:
                    raw.append((due, merged[due]))
            month += 1
            if month == 13:
                month = 1
                year += 1
    else:  # pragma: no cover - Literal type prevents this
        raise ValueError(f"Unknown payment frequency: {config.payment_frequency}")

    raw.sort(key=lambda item: item[0])
    return [
        ScheduledPayment(date=due, amount=amount, missed=(due.year, due.month) in missed)
        for due, amount in raw
    ]


def capitalization_dates(
    config: LoanConfig, horizon: date
) -> list[date]:
    """Compound-interest capitalization dates through `horizon`.

    The first capitalization is on the first billing date after the
    funded date (billing_day clamped to month end); subsequent
    capitalizations follow the compounding frequency from that anchor.
    Monthly/quarterly/annually steps are computed from the anchor day
    (clamped to month end, no drift). Payment dates are unrelated:
    scheduled payments follow first_payment_date + payment frequency.
    """
    if config.interest_type != "compound" or config.compounding_frequency is None:
        return []
    funded = config.funded_date
    first = clamp_day(funded.year, funded.month, config.billing_day)
    if first <= funded:
        first = add_months(first, 1)
    if first > horizon:
        return []
    freq = config.compounding_frequency
    dates: list[date] = []
    if freq in ("daily", "weekly", "biweekly"):
        step = timedelta(days={"daily": 1, "weekly": 7, "biweekly": 14}[freq])
        current = first
        while current <= horizon:
            dates.append(current)
            current += step
    else:
        step_months = {"monthly": 1, "quarterly": 3, "annually": 12}[freq]
        k = 0
        while True:
            current = add_months(first, k * step_months)
            if current > horizon:
                break
            dates.append(current)
            k += 1
    return dates
