"""Pydantic schemas for verified donations, donor history, analytics stats, and blockchain links."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class BlockchainRefRead(BaseModel):
    success: bool
    tx_hash: str | None = ""
    error: str | None = None
    etherscan_url: str | None = None


class DonationVerificationResponse(BaseModel):
    already_verified: bool = False
    message: str
    payment_id: int
    order_id: str
    provider_payment_id: str | None = None
    payment_method: str
    payment_status: str
    donation_id: int
    amount: float
    currency: str
    amount_inr: float
    is_suspicious: bool
    anomaly_score: float
    risk_level: str
    reason_codes: list[str]
    review_status: str
    flagged_at: str | None = None
    false_positive_mitigated: bool = False
    blockchain: BlockchainRefRead
    campaign_currency: str
    campaign_current_amount: float
    campaign_current_amount_inr: float
    goal_reached: bool


class DonationHistoryItem(BaseModel):
    id: int
    campaign_id: int
    campaign_title: str
    amount: float
    currency: str
    amount_inr: float
    display_currency: str = "INR"
    payment_method: str
    payment_status: str
    is_suspicious: bool
    anomaly_score: float | None = None
    risk_level: str
    reason_codes: list[str]
    review_status: str
    tx_hash: str
    donated_at: datetime | str | None = None


class DonationStatPoint(BaseModel):
    amount: float
    original_amount: float
    currency: str
    date: str
    suspicious: bool
    tx_hash: str


class DonationRequestStub(BaseModel):
    """Schema documenting /api/v2/campaigns/{id}/donate verified completion contract."""

    razorpay_order_id: str | None = None
    order_id: str | None = None
    razorpay_payment_id: str | None = None
    payment_id: str | None = None
    razorpay_signature: str | None = None
    signature: str | None = None
    payment_method: str | None = None
    extra_note: str | None = None
