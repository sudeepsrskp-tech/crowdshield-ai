"""Pydantic validation and response schemas for INR payment orders, verification, and webhooks."""

from datetime import datetime
import math
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

PaymentMethodLiteral = Literal["upi", "card", "netbanking", "wallet"]


class PaymentMethodInfo(BaseModel):
    id: str
    label: str
    description: str
    supports_inr: bool = True


class PaymentConfigResponse(BaseModel):
    """Public INR payment gateway capabilities without exposing any API secrets."""

    provider: str
    sandbox: bool
    configured: bool
    webhook_configured: bool
    key_id: str | None = None
    missing_credentials: list[str]
    configuration_message: str | None = None
    supported_methods: list[PaymentMethodInfo]
    currency: str
    default_currency: str
    symbol: str = "₹"
    locale: str = "en-IN"
    supported_payment_currencies: list[str]
    historical_currencies: list[str]
    usd_to_inr_rate: float
    webhook_signature_required: bool = True


class CreateOrderRequest(BaseModel):
    """Server-side order creation request validating INR currency, amount, and method."""

    campaign_id: int = Field(..., ge=1)
    amount: float = Field(..., ge=1, le=10_000_000, allow_inf_nan=False)
    payment_method: str = Field(default="upi")
    currency: str | None = Field(default="INR")

    @field_validator("amount")
    @classmethod
    def validate_finite_amount(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Donation amount must be a finite number.")
        return value

    @field_validator("payment_method", mode="before")
    @classmethod
    def norm_method(cls, value: object) -> str:
        if value is None or str(value).strip() == "":
            return "upi"
        return str(value).strip().lower()

    @field_validator("currency", mode="before")
    @classmethod
    def norm_currency(cls, value: object) -> str | None:
        if value is None or str(value).strip() == "":
            return None
        return str(value).strip().upper()


class OrderPrefill(BaseModel):
    name: str
    email: str


class CreateOrderResponse(BaseModel):
    payment_id: int
    order_id: str
    amount: float
    amount_paise: int
    currency: str
    payment_method: str
    status: str
    provider: str
    sandbox: bool
    key_id: str | None = None
    campaign_id: int
    campaign_title: str
    receipt: str
    prefill: OrderPrefill


class VerifyPaymentRequest(BaseModel):
    """Checkout verification payload (only IDs and HMAC signature; never raw card info)."""

    razorpay_order_id: str | None = None
    order_id: str | None = None
    razorpay_payment_id: str | None = None
    payment_id: str | None = None
    razorpay_signature: str | None = None
    signature: str | None = None
    payment_method: str | None = None

    @property
    def resolved_order_id(self) -> str:
        return str(self.razorpay_order_id or self.order_id or "").strip()

    @property
    def resolved_payment_id(self) -> str:
        return str(self.razorpay_payment_id or self.payment_id or "").strip()

    @property
    def resolved_signature(self) -> str:
        return str(self.razorpay_signature or self.signature or "").strip()


class SandboxSimulateRequest(BaseModel):
    """Local zero-money demo simulation request (blocked in live razorpay mode)."""

    order_id: str | None = None
    razorpay_order_id: str | None = None
    outcome: Literal["captured", "pending", "failed"] = "captured"
    payment_method: str | None = None
    reason: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=255)

    @property
    def resolved_order_id(self) -> str:
        return str(self.order_id or self.razorpay_order_id or "").strip()


class CancelPaymentRequest(BaseModel):
    order_id: str | None = None
    razorpay_order_id: str | None = None

    @property
    def resolved_order_id(self) -> str:
        return str(self.order_id or self.razorpay_order_id or "").strip()


class FailurePaymentRequest(BaseModel):
    order_id: str | None = None
    razorpay_order_id: str | None = None
    razorpay_payment_id: str | None = None
    payment_id: str | None = None
    description: str | None = None
    reason: str | None = None
    error_description: str | None = None
    reason_code: str | None = None

    @property
    def resolved_order_id(self) -> str:
        return str(self.order_id or self.razorpay_order_id or "").strip()

    @property
    def resolved_payment_id(self) -> str | None:
        val = str(self.razorpay_payment_id or self.payment_id or "").strip()
        return val or None

    @property
    def resolved_reason(self) -> str | None:
        return self.description or self.reason or self.error_description or self.reason_code


class PaymentTransactionRead(BaseModel):
    id: int
    user_id: int
    campaign_id: int
    campaign_title: str | None = None
    donation_id: int | None = None
    provider: str
    payment_method: str
    amount: float
    amount_inr: float
    amount_paise: int
    currency: str
    receipt: str
    provider_order_id: str | None = None
    provider_payment_id: str | None = None
    provider_refund_id: str | None = None
    status: str
    failure_reason: str | None = None
    created_at: datetime | str | None = None
    verified_at: datetime | str | None = None


class RefundRequest(BaseModel):
    reason: str = Field(default="Admin initiated refund", max_length=240)


class RefundResponse(BaseModel):
    refunded: bool
    duplicate: bool = False
    payment_id: int
    donation_id: int | None = None
    refund_id: str | None = None
    status: str
    deducted_amount: float = 0.0
    provider_response: dict[str, Any] | None = None
