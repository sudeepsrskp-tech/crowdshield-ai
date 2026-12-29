"""Pydantic schemas for ML anomaly scoring, NetworkX graph leads, and human risk review."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class MLModelStatusResponse(BaseModel):
    model_loaded: bool
    model_version: str
    mode: str
    artifact_path: str
    feature_names: list[str]
    is_calibrated: bool = False
    trained_at: str | None = None
    evaluation_metrics: dict[str, Any] = Field(default_factory=dict)


class RiskScoreResponse(BaseModel):
    model_version: str
    mode: str
    raw_anomaly_score: float
    ml_outlier_detected: bool
    false_positive_mitigated: bool
    risk_band: str
    is_flagged: bool
    is_calibrated: bool = False
    disclaimer: str
    reason_codes: list[str]
    features_used: dict[str, float]


class SharedDonorCampaignSummary(BaseModel):
    campaign_id: int
    shared_donors: int


class StoredAssessmentSummary(BaseModel):
    id: int
    entity_type: str
    entity_id: int
    model_version: str
    raw_anomaly_score: float | None = None
    risk_band: str
    is_calibrated: bool
    reason_codes: list[str]
    assessed_at: datetime | str | None = None


class CampaignGraphRiskResponse(BaseModel):
    campaign_id: int
    campaign_title: str
    unique_donors: int
    donation_count: int
    total_inr: float
    connected_component_nodes: int
    donor_concentration_ratio: float
    self_donation_count: int
    self_donation_inr: float
    shared_donor_campaigns: list[SharedDonorCampaignSummary]
    graph_signals: list[str]
    recent_assessments: list[StoredAssessmentSummary]
    disclaimer: str


class RiskEventReviewRequest(BaseModel):
    decision: Literal["cleared", "confirmed"]
    notes: str = Field(default="", max_length=500)


class RiskEventReviewResponse(BaseModel):
    event_id: int
    review_status: str
    entity_type: str
    entity_id: int
    reviewed_by: int
    notes: str
    message: str
