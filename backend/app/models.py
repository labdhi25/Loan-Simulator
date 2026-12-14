"""Pydantic v2 models for the loan simulator API contract.

JSON field names are exactly those in the API contract. Money / rate inputs
are Decimal so the engine can do exact cent-level arithmetic.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

InterestType = Literal["simple", "compound"]
CompoundingFrequency = Literal[
    "daily", "weekly", "biweekly", "monthly", "quarterly", "annually"
]
DayCount = Literal["30/360", "actual/365", "actual/360", "actual/actual", "actual/365.25"]
UnpaidInterestTreatment = Literal["keep_outstanding", "capitalize"]
Waterfall = Literal["I-P-F", "I-F-P", "F-I-P", "F-P-I", "P-I-F", "P-F-I"]
PaymentFrequency = Literal["weekly", "biweekly", "monthly", "semi_monthly"]
CapitalizationScope = Literal["all", "during"]


class MissedMonth(BaseModel):
    model_config = ConfigDict(extra="ignore")
    month: int = Field(ge=1, le=12)
    year: int = Field(ge=1900, le=2200)


class OneTimePayment(BaseModel):
    model_config = ConfigDict(extra="ignore")
    date: date
    amount: Decimal = Field(gt=0)


class ForbearancePeriod(BaseModel):
    model_config = ConfigDict(extra="ignore")
    start_date: date
    end_date: date
    capitalize_at_end: bool = False
    capitalization_scope: CapitalizationScope = "all"


class LoanConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    interest_type: InterestType = "simple"
    compounding_frequency: Optional[CompoundingFrequency] = "monthly"
    day_count: DayCount = "actual/365.25"
    unpaid_interest_treatment: UnpaidInterestTreatment = "keep_outstanding"
    waterfall: Waterfall = "I-P-F"
    event_order: int = Field(default=1, ge=1, le=6)
    missed_payment_fee: Decimal = Field(default=Decimal("0"), ge=0)

    funded_amount: Decimal = Field(gt=0)
    billing_day: int = Field(ge=1, le=31)
    funded_date: date
    apr: Decimal = Field(gt=0, lt=100)
    projected_term_months: Optional[int] = Field(default=None, gt=0)
    payment_frequency: PaymentFrequency
    payment_amount: Optional[Decimal] = Field(default=None, gt=0)
    semi_first_day: Optional[int] = Field(default=None, ge=1, le=31)
    semi_second_day: Optional[int] = Field(default=None, ge=1, le=31)
    semi_first_amount: Optional[Decimal] = Field(default=None, gt=0)
    semi_second_amount: Optional[Decimal] = Field(default=None, gt=0)
    first_payment_date: date

    missed_months: list[MissedMonth] = Field(default_factory=list)
    one_time_payments: list[OneTimePayment] = Field(default_factory=list)
    forbearance_periods: list[ForbearancePeriod] = Field(default_factory=list)


def config_to_json(config: LoanConfig) -> dict:
    """Serialize a LoanConfig to plain JSON types (numbers, ISO dates)."""
    out: dict = {}
    for key, value in config.model_dump().items():
        out[key] = _jsonable(value)
    return out


def _jsonable(value):
    if isinstance(value, Decimal):
        # Money / rate: emit as a JSON number. Rates keep their precision;
        # money values are cent-quantized by the engine when echoed in
        # summaries, but config echo should preserve what the user sent.
        return float(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    return value
