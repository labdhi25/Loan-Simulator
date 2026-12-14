"""Day-count conventions and calendar helpers.

The engine accrues interest daily: for each calendar day `curr_date`
after funding, interest is::

    principal * apr/100 * year_fraction(curr_date - 1 day, curr_date)

rounded to cents (ROUND_HALF_UP) per day.

Conventions
-----------
- ``actual/365``    : actual days / 365
- ``actual/360``    : actual days / 360
- ``actual/365.25`` : actual days / 365.25
- ``actual/actual`` : ISDA -- the period is split at calendar-year
  boundaries; each portion is divided by 366 in a leap year, else 365.
- ``30/360``        : US (NASD) 30/360. A 31st start day becomes the 30th;
  a 31st end day becomes the 30th when the start day is >= 30; if the start
  is the last day of February it becomes the 30th, and if both start and end
  are the last day of February the end becomes the 30th. The fraction is
  ``(360*(y2-y1) + 30*(m2-m1) + (d2-d1)) / 360``.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal


def is_leap(year: int) -> bool:
    return calendar.isleap(year)


def days_in_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def clamp_day(year: int, month: int, day: int) -> date:
    """Date in (year, month) on `day`, clamped to the month end."""
    return date(year, month, min(day, days_in_month(year, month)))


def add_months(anchor: date, months: int) -> date:
    """`anchor` shifted by `months`, day clamped to the target month end.

    Always computed from the anchor day, so Jan 31 + 1 month = Feb 28/29
    and Jan 31 + 2 months = Mar 31 (no clamp drift).
    """
    total = (anchor.year * 12 + (anchor.month - 1)) + months
    year, month0 = divmod(total, 12)
    return clamp_day(year, month0 + 1, anchor.day)


def months_between_ceil(start: date, end: date) -> int:
    """Whole calendar months from start to end, rounding a partial month up."""
    if end <= start:
        return 0
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if add_months(start, months) < end:
        months += 1
    return months


def _is_last_day_of_february(d: date) -> bool:
    return d.month == 2 and d.day == days_in_month(d.year, 2)


def _thirty_360_days(start: date, end: date) -> int:
    d1, d2 = start.day, end.day
    start_feb_end = _is_last_day_of_february(start)
    end_feb_end = _is_last_day_of_february(end)
    if d1 == 31:
        d1 = 30
    if start_feb_end:
        d1 = 30
    if d2 == 31 and d1 >= 30:
        d2 = 30
    if end_feb_end and start_feb_end:
        d2 = 30
    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)


def year_fraction(start: date, end: date, convention: str) -> Decimal:
    """Year fraction for [start, end) under the given convention."""
    if end <= start:
        return Decimal("0")
    if convention == "30/360":
        return Decimal(_thirty_360_days(start, end)) / Decimal(360)
    if convention == "actual/actual":
        total = Decimal("0")
        cursor = start
        while cursor < end:
            next_year = date(cursor.year + 1, 1, 1)
            segment_end = min(next_year, end)
            days = (segment_end - cursor).days
            total += Decimal(days) / Decimal(366 if is_leap(cursor.year) else 365)
            cursor = segment_end
        return total
    days = Decimal((end - start).days)
    if convention == "actual/365":
        return days / Decimal(365)
    if convention == "actual/360":
        return days / Decimal(360)
    if convention == "actual/365.25":
        return days / Decimal("365.25")
    raise ValueError(f"Unknown day-count convention: {convention}")


def accrual_fraction(
    start: date,
    end: date,
    convention: str,
    forbearance_periods: list,
) -> Decimal:
    """Year fraction for [start, end) excluding forbearance overlap.

    A forbearance period [start_date, end_date] is treated as the
    non-accruing interval [start_date, end_date + 1 day): no interest
    accrues for the start date through the end date inclusive, and accrual
    resumes the day after end_date. The accrual period is split into the
    sub-segments outside every forbearance interval and the convention's
    year fraction is summed over those sub-segments.
    """
    if end <= start:
        return Decimal("0")
    segments: list[tuple[date, date]] = [(start, end)]
    for period in forbearance_periods:
        fb_start = period.start_date
        fb_end = period.end_date + timedelta(days=1)  # exclusive
        new_segments: list[tuple[date, date]] = []
        for seg_start, seg_end in segments:
            if fb_end <= seg_start or fb_start >= seg_end:
                new_segments.append((seg_start, seg_end))
                continue
            if seg_start < fb_start:
                new_segments.append((seg_start, fb_start))
            if fb_end < seg_end:
                new_segments.append((fb_end, seg_end))
        segments = new_segments
        if not segments:
            break
    total = Decimal("0")
    for seg_start, seg_end in segments:
        total += year_fraction(seg_start, seg_end, convention)
    return total
