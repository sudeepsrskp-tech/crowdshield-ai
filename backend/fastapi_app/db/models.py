"""SQLAlchemy 2.0 ORM models mapping the 10 legacy tables and 7 CrowdShield AI tables."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from .base import Base

JSONData = JSON().with_variant(JSONB(), "postgresql")


class EmbeddingVector(TypeDecorator):
    """Stores pgvector VECTOR(dim) on PostgreSQL and JSON float arrays on SQLite tests."""

    impl = JSON
    cache_ok = True

    def __init__(self, dim: int = 384):
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Vector(self.dim))
        return dialect.type_descriptor(JSON())


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("failed_login_attempts >= 0", name="failed_login_attempts_non_negative"),
        CheckConstraint("token_version >= 1", name="token_version_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    username: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    email: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    full_name: Mapped[str | None] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(20))
    street_address: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(100))
    country: Mapped[str | None] = mapped_column(String(100))
    bio: Mapped[str | None] = mapped_column(String(500))
    profile_complete: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    token_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    keystroke_profile: Mapped["KeystrokeProfile | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    campaigns: Mapped[list["Campaign"]] = relationship(
        back_populates="creator", cascade="all, delete-orphan"
    )
    donations: Mapped[list["Donation"]] = relationship(
        back_populates="donor",
        foreign_keys="Donation.donor_id",
        cascade="all, delete-orphan",
    )


class KeystrokeProfile(Base):
    __tablename__ = "keystroke_profiles"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    avg_dwell_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    avg_flight_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    avg_total_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    protected_profile: Mapped[str | None] = mapped_column(Text)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="keystroke_profile")


class KeystrokeLog(Base):
    __tablename__ = "keystroke_logs"
    __table_args__ = (
        Index("ix_keystroke_logs_user_created", "user_id", "created_at"),
        Index("ix_keystroke_logs_suspicious", "is_suspicious"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    email_attempt: Mapped[str | None] = mapped_column(String(120))
    event_type: Mapped[str] = mapped_column(String(20), nullable=False)
    page: Mapped[str] = mapped_column(String(50), nullable=False)
    key_count: Mapped[int] = mapped_column(Integer, nullable=False)
    avg_dwell_ms: Mapped[float | None] = mapped_column(Float)
    avg_flight_ms: Mapped[float | None] = mapped_column(Float)
    pause_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    backspace_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    long_press_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    distance_score: Mapped[float | None] = mapped_column(Float)
    match_status: Mapped[str] = mapped_column(String(20), nullable=False, default="enrolled")
    is_suspicious: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    pow_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    pow_nonce: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LoginBlock(Base):
    __tablename__ = "login_blocks"
    __table_args__ = (Index("ix_login_blocks_user_until", "user_id", "blocked_until"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255))
    blocked_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    unblocked_early: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Campaign(Base):
    __tablename__ = "campaigns"
    __table_args__ = (
        CheckConstraint("goal_amount >= 100", name="goal_amount_min"),
        CheckConstraint("current_amount >= 0", name="current_amount_non_negative"),
        CheckConstraint("currency IN ('INR', 'USD')", name="currency_valid"),
        CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="status_valid"),
        Index("ix_campaigns_status_active", "status", "is_active"),
        Index("ix_campaigns_creator", "creator_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    goal_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    current_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    risk_flagged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    risk_reasons: Mapped[str | None] = mapped_column(Text)
    transparency_plan_json: Mapped[str | None] = mapped_column(Text)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    anonymized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now())
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    creator: Mapped["User"] = relationship(back_populates="campaigns")
    donations: Mapped[list["Donation"]] = relationship(back_populates="campaign", cascade="all, delete-orphan")
    documents: Mapped[list["Document"]] = relationship(back_populates="campaign", cascade="all, delete-orphan")
    investigations: Mapped[list["Investigation"]] = relationship(
        back_populates="campaign", cascade="all, delete-orphan"
    )
    blockchain_records: Mapped[list["BlockchainRecord"]] = relationship(
        back_populates="campaign", cascade="all, delete-orphan"
    )


class Donation(Base):
    __tablename__ = "donations"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("currency IN ('INR', 'USD')", name="currency_valid"),
        Index("ix_donations_campaign_donated", "campaign_id", "donated_at"),
        Index("ix_donations_donor", "donor_id"),
        Index("ix_donations_payment_status", "payment_status"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    donor_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    payment_method: Mapped[str] = mapped_column(String(30), nullable=False, default="upi")
    payment_status: Mapped[str] = mapped_column(String(20), nullable=False, default="paid")
    provider_order_id: Mapped[str | None] = mapped_column(String(100))
    provider_payment_id: Mapped[str | None] = mapped_column(String(100))
    is_suspicious: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    anomaly_score: Mapped[float | None] = mapped_column(Float)
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False, default="Low")
    risk_reasons: Mapped[str | None] = mapped_column(Text)
    review_status: Mapped[str] = mapped_column(String(30), nullable=False, default="none")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    tx_hash: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    donated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    campaign: Mapped["Campaign"] = relationship(back_populates="donations")
    donor: Mapped["User"] = relationship(back_populates="donations", foreign_keys=[donor_id])


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_read_created", "user_id", "is_read", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(String(30), nullable=False, default="info")
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class FraudRiskEvent(Base):
    __tablename__ = "fraud_risk_events"
    __table_args__ = (Index("ix_fraud_risk_events_status_created", "review_status", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(30), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    risk_score: Mapped[float | None] = mapped_column(Float)
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False, default="Low")
    reason_codes: Mapped[str | None] = mapped_column(Text)
    review_status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending_review")
    provider_event_id: Mapped[str | None] = mapped_column(String(120), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class PaymentTransaction(Base):
    __tablename__ = "payment_transactions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'paid', 'failed', 'cancelled', 'refunded')",
            name="status_valid",
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("amount_paise > 0", name="amount_paise_positive"),
        Index("ix_payment_transactions_user_status", "user_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    donation_id: Mapped[int | None] = mapped_column(ForeignKey("donations.id", ondelete="SET NULL"))
    provider: Mapped[str] = mapped_column(String(30), nullable=False, default="razorpay")
    payment_method: Mapped[str] = mapped_column(String(30), nullable=False, default="upi")
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    receipt: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    provider_order_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    provider_payment_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    provider_refund_id: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    failure_reason: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now())
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SandboxPayment(Base):
    __tablename__ = "sandbox_payments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('created', 'pending', 'authorized', 'captured', 'failed', 'refunded')",
            name="status_valid",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    provider_order_id: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    provider_payment_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    provider_refund_id: Mapped[str | None] = mapped_column(String(100))
    payment_method: Mapped[str] = mapped_column(String(30), nullable=False, default="upi")
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="created")
    failure_reason: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now())


# ─────────────────────────────────────────────
# CROWDSHIELD AI TABLES (Phases 7 - 13)
# ─────────────────────────────────────────────


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("file_size_bytes > 0 AND file_size_bytes <= 5242880", name="file_size_limit"),
        CheckConstraint(
            "ocr_status IN ('pending', 'processing', 'completed', 'failed')",
            name="ocr_status_valid",
        ),
        Index("ix_documents_campaign", "campaign_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    ocr_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    campaign: Mapped["Campaign"] = relationship(back_populates="documents")
    findings: Mapped[list["DocumentFinding"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class DocumentFinding(Base):
    __tablename__ = "document_findings"
    __table_args__ = (
        CheckConstraint(
            "review_status IN ('pending_review', 'confirmed_match', 'confirmed_mismatch', 'uncertain')",
            name="review_status_valid",
        ),
        Index("ix_document_findings_campaign", "campaign_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    extracted_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    extracted_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    extracted_currency: Mapped[str | None] = mapped_column(String(3))
    extracted_date: Mapped[str | None] = mapped_column(String(50))
    issuer_name: Mapped[str | None] = mapped_column(String(150))
    confidence_score: Mapped[float | None] = mapped_column(Float)
    mismatch_flagged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    mismatch_notes: Mapped[str | None] = mapped_column(Text)
    review_status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending_review")
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    document: Mapped["Document"] = relationship(back_populates="findings")


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index", name="document_chunk_order"),
        Index("ix_document_chunks_campaign", "campaign_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_text: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    embedding: Mapped[list[float] | None] = mapped_column(EmbeddingVector(384))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    document: Mapped["Document"] = relationship(back_populates="chunks")


class RiskAssessment(Base):
    __tablename__ = "risk_assessments"
    __table_args__ = (
        CheckConstraint("risk_band IN ('Low', 'Medium', 'High')", name="risk_band_valid"),
        Index("ix_risk_assessments_entity", "entity_type", "entity_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(30), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    model_version: Mapped[str] = mapped_column(String(50), nullable=False)
    raw_anomaly_score: Mapped[float | None] = mapped_column(Float)
    risk_band: Mapped[str] = mapped_column(String(20), nullable=False, default="Low")
    is_calibrated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reason_codes: Mapped[list[str]] = mapped_column(JSONData, nullable=False, default=list)
    graph_metrics: Mapped[dict[str, Any] | None] = mapped_column(JSONData)
    assessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Investigation(Base):
    __tablename__ = "investigations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'draft_ready', 'completed', 'failed')",
            name="status_valid",
        ),
        CheckConstraint(
            "human_decision IN ('pending', 'approved', 'rejected', 'needs_info')",
            name="human_decision_valid",
        ),
        Index("ix_investigations_campaign_created", "campaign_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    requested_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    summary: Mapped[str | None] = mapped_column(Text)
    evidence_items: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONData)
    open_questions: Mapped[list[str] | None] = mapped_column(JSONData)
    uncertainty_notes: Mapped[str | None] = mapped_column(Text)
    human_decision: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    decision_notes: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    campaign: Mapped["Campaign"] = relationship(back_populates="investigations")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_entity_created", "entity_type", "entity_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    actor_role: Mapped[str] = mapped_column(String(30), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(Integer)
    details_json: Mapped[dict[str, Any] | None] = mapped_column(JSONData)
    request_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class BlockchainRecord(Base):
    __tablename__ = "blockchain_records"
    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('pending', 'verified', 'mismatch', 'failed')",
            name="verification_status_valid",
        ),
        Index("ix_blockchain_records_campaign", "campaign_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    donation_id: Mapped[int | None] = mapped_column(ForeignKey("donations.id", ondelete="SET NULL"))
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    chain_id: Mapped[int] = mapped_column(Integer, nullable=False, default=11155111)
    contract_address: Mapped[str] = mapped_column(String(64), nullable=False)
    tx_hash: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    block_number: Mapped[int | None] = mapped_column(Integer)
    event_name: Mapped[str] = mapped_column(String(64), nullable=False, default="DonationStored")
    verification_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    campaign: Mapped["Campaign"] = relationship(back_populates="blockchain_records")
