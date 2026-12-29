"""Shared FastAPI response schemas for health, readiness, and error contracts."""

from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Public liveness metadata returned by /api/v2/health without exposing secrets."""

    status: str
    service: str
    version: str
    default_currency: str
    payment_currency: str
    usd_to_inr_rate: float
    docs_url: str


class ReadinessCheckItem(BaseModel):
    status: Literal["ok", "unconfigured", "unavailable"]
    detail: str


class ReadinessResponse(BaseModel):
    """Deep readiness probe checking DB connectivity, ML artifact, storage & optional integrations."""

    status: Literal["ready", "not_ready"]
    service: str
    version: str
    checks: dict[str, ReadinessCheckItem] = Field(default_factory=dict)
