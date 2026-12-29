"""Strict behavioral feature validation & preprocessing for ML v2 (zero PII/demographics)."""

import math
from typing import Iterable

import pandas as pd
from pydantic import BaseModel, Field, field_validator

FEATURE_NAMES: tuple[str, ...] = (
    "log_amount_inr",
    "amount_to_campaign_avg_ratio",
    "frequency_1h",
    "payment_failures_1h",
    "account_changes_30m",
    "hour_of_day",
)


class AnomalyFeatureInput(BaseModel):
    """Strictly behavioral/transactional signals used for anomaly detection.

    Protected personal characteristics and user PII (names, emails, addresses,
    demographics) are intentionally excluded by schema design.
    """

    amount_inr: float = Field(..., gt=0, le=10_000_000, description="Donation amount converted to INR")
    campaign_avg_inr: float = Field(default=0.0, ge=0, le=10_000_000)
    campaign_donation_count: int = Field(default=0, ge=0, le=1_000_000)
    frequency_1h: int = Field(default=0, ge=0, le=500)
    payment_failures_1h: int = Field(default=0, ge=0, le=200)
    account_changes_30m: int = Field(default=0, ge=0, le=200)
    campaign_changes_1h: int = Field(default=0, ge=0, le=200)
    verified_dispute_count: int = Field(default=0, ge=0, le=100)
    hour_of_day: int = Field(..., ge=0, le=23)

    @field_validator("amount_inr", "campaign_avg_inr")
    @classmethod
    def ensure_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Feature value must be a finite number.")
        return float(value)


def build_feature_vector(sample: AnomalyFeatureInput) -> list[float]:
    """Transform validated donation metadata into deterministic scaled model inputs."""
    log_amount = math.log1p(max(float(sample.amount_inr), 0.0))
    baseline_avg = max(float(sample.campaign_avg_inr), 500.0)
    avg_ratio = min(float(sample.amount_inr) / baseline_avg, 50.0)
    return [
        round(log_amount, 6),
        round(avg_ratio, 6),
        float(min(int(sample.frequency_1h), 100)),
        float(min(int(sample.payment_failures_1h), 50)),
        float(min(int(sample.account_changes_30m), 50)),
        float(int(sample.hour_of_day) % 24),
    ]


def build_feature_dataframe(samples: Iterable[AnomalyFeatureInput]) -> pd.DataFrame:
    """Build a named Pandas DataFrame matching the trained Isolation Forest feature order."""
    rows = [build_feature_vector(item) for item in samples]
    return pd.DataFrame(rows, columns=list(FEATURE_NAMES))
