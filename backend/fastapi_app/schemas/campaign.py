"""Pydantic validation and response schemas for campaigns (INR default, legacy USD safe)."""

from datetime import datetime
import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CampaignFilter = Literal["all", "active", "funded"]
CampaignSort = Literal["newest", "funded", "goal"]


class CampaignCreate(BaseModel):
    """Input payload validated by Pydantic before touching business logic or database."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=3, max_length=150, description="Campaign headline (3-150 chars)")
    description: str = Field(
        ..., min_length=10, max_length=5000, description="Detailed campaign story (min 10 chars)"
    )
    goal_amount: float = Field(
        ..., ge=100, le=10_000_000, allow_inf_nan=False, description="Target funding goal in INR (₹100 to ₹1,00,00,000)"
    )
    currency: Literal["INR"] = Field(
        default="INR", description="New campaigns always store target amounts in INR"
    )
    transparency_plan: dict[str, Any] | None = Field(
        default=None, description="Optional structured fund allocation and milestone timeline"
    )

    @field_validator("goal_amount")
    @classmethod
    def check_finite_goal(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Goal amount must be a finite number.")
        return value

    @field_validator("title", "description", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class CampaignRead(BaseModel):
    """Normalized campaign output exposed to React TypeScript clients."""

    id: int
    creator_id: int
    creator_username: str | None = None
    title: str
    description: str
    goal_amount: float
    current_amount: float
    currency: str
    goal_amount_inr: float
    current_amount_inr: float
    display_currency: str = "INR"
    exchange_rate: float | None = None
    progress_percent: float
    is_funded: bool
    status: str
    is_active: bool
    is_archived: bool = False
    archived_at: datetime | str | None = None
    anonymized_at: datetime | str | None = None
    risk_flagged: bool = False
    donation_count: int = 0
    refund_count: int = 0
    dispute_count: int = 0
    document_count: int = 0
    verified_document_count: int = 0
    blockchain_count: int = 0
    payment_count: int = 0
    has_financial_history: bool = False
    can_permanent_delete: bool = False
    can_anonymize: bool = False
    transparency_plan: dict[str, Any] | None = None
    updated_at: datetime | str | None = None


class CampaignListResponse(BaseModel):
    """Paginated/filtered list wrapper returned by GET /api/v2/campaigns."""

    items: list[CampaignRead]
    count: int
    display_currency: str = "INR"


class CampaignCreateResponse(BaseModel):
    """Response returned when a new campaign is created cleanly."""

    message: str
    campaign: CampaignRead
    risk_flagged: bool = False


class CampaignUpdate(BaseModel):
    """Validated update payload for pending/rejected campaigns (resets to pending review)."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=3, max_length=150, description="Campaign headline (3-150 chars)")
    description: str = Field(
        ..., min_length=10, max_length=5000, description="Detailed campaign story (min 10 chars)"
    )
    goal_amount: float = Field(
        ..., ge=100, le=10_000_000, allow_inf_nan=False, description="Target funding goal in INR (₹100 to ₹1,00,00,000)"
    )
    transparency_plan: dict[str, Any] | None = None

    @field_validator("goal_amount")
    @classmethod
    def check_finite_goal(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Goal amount must be a finite number.")
        return value

    @field_validator("title", "description", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class CampaignRejectRequest(BaseModel):
    """Optional rejection reason recorded by an administrator during review."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="", max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def strip_reason(cls, value: object) -> str:
        return value.strip() if isinstance(value, str) else ""


class CampaignDeleteResponse(BaseModel):
    message: str
    campaign_id: int
    action: Literal["deleted", "archived"] = "deleted"
    is_active: bool | None = None
    archived_at: datetime | str | None = None
    preserved_donations: int = 0
    preserved_payments: int = 0
    preserved_refunds: int = 0
    preserved_disputes: int = 0
    preserved_blockchain_records: int = 0


class CampaignPermanentDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_title: str = Field(..., min_length=1, max_length=200)

    @field_validator("confirm_title", mode="before")
    @classmethod
    def coerce_title(cls, value: object) -> str:
        return value if isinstance(value, str) else ""


class CampaignAnonymizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_title: str = Field(..., min_length=1, max_length=200)

    @field_validator("confirm_title", mode="before")
    @classmethod
    def coerce_title(cls, value: object) -> str:
        return value if isinstance(value, str) else ""


class CampaignArchiveResponse(BaseModel):
    message: str
    action: Literal["archived"] = "archived"
    campaign_id: int
    is_active: bool = False
    archived_at: datetime | str | None = None
    preserved_donations: int = 0
    preserved_payments: int = 0
    preserved_refunds: int = 0
    preserved_disputes: int = 0
    preserved_blockchain_records: int = 0


class CampaignPermanentDeleteResponse(BaseModel):
    message: str
    action: Literal["deleted"] = "deleted"
    campaign_id: int
    deleted_records: dict[str, int] = Field(default_factory=dict)
    retained_records: list[str] = Field(default_factory=list)


class CampaignAnonymizeResponse(BaseModel):
    message: str
    action: Literal["anonymized"] = "anonymized"
    campaign_id: int
    anonymized_at: datetime | str | None = None
    preserved_donations: int = 0
    preserved_payments: int = 0
    preserved_refunds: int = 0
    preserved_disputes: int = 0
    preserved_blockchain_records: int = 0
