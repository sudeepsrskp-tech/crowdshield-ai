"""Initial CrowdShield AI PostgreSQL schema (10 legacy + 7 AI/audit tables)

Revision ID: 0001_initial_crowdshield
Revises:
Create Date: 2026-12-25 18:50:00
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

from fastapi_app.db.models import EmbeddingVector, JSONData

revision: str = "0001_initial_crowdshield"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # Requires pgvector installed on PostgreSQL server for VECTOR(384) storage.
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("username", sa.String(length=50), nullable=False),
        sa.Column("email", sa.String(length=120), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("full_name", sa.String(length=100), nullable=True),
        sa.Column("phone", sa.String(length=20), nullable=True),
        sa.Column("street_address", sa.String(length=255), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("country", sa.String(length=100), nullable=True),
        sa.Column("bio", sa.String(length=500), nullable=True),
        sa.Column("profile_complete", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("failed_login_attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("failed_login_attempts >= 0", name="ck_users_failed_login_attempts_non_negative"),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.UniqueConstraint("username", name="uq_users_username"),
    )

    op.create_table(
        "sandbox_payments",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("provider_order_id", sa.String(length=100), nullable=False),
        sa.Column("provider_payment_id", sa.String(length=100), nullable=True),
        sa.Column("provider_refund_id", sa.String(length=100), nullable=True),
        sa.Column("payment_method", sa.String(length=30), nullable=False, server_default="upi"),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="INR"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="created"),
        sa.Column("failure_reason", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('created', 'pending', 'authorized', 'captured', 'failed', 'refunded')",
            name="ck_sandbox_payments_status_valid",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sandbox_payments"),
        sa.UniqueConstraint("provider_order_id", name="uq_sandbox_payments_provider_order_id"),
        sa.UniqueConstraint("provider_payment_id", name="uq_sandbox_payments_provider_payment_id"),
    )

    op.create_table(
        "keystroke_profiles",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("avg_dwell_ms", sa.Float(), nullable=False, server_default=sa.text("0")),
        sa.Column("avg_flight_ms", sa.Float(), nullable=False, server_default=sa.text("0")),
        sa.Column("avg_total_ms", sa.Float(), nullable=False, server_default=sa.text("0")),
        sa.Column("protected_profile", sa.Text(), nullable=True),
        sa.Column("sample_count", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_keystroke_profiles_user_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_keystroke_profiles"),
        sa.UniqueConstraint("user_id", name="uq_keystroke_profiles_user_id"),
    )

    op.create_table(
        "keystroke_logs",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("email_attempt", sa.String(length=120), nullable=True),
        sa.Column("event_type", sa.String(length=20), nullable=False),
        sa.Column("page", sa.String(length=50), nullable=False),
        sa.Column("key_count", sa.Integer(), nullable=False),
        sa.Column("avg_dwell_ms", sa.Float(), nullable=True),
        sa.Column("avg_flight_ms", sa.Float(), nullable=True),
        sa.Column("pause_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("backspace_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("long_press_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("distance_score", sa.Float(), nullable=True),
        sa.Column("match_status", sa.String(length=20), nullable=False, server_default="enrolled"),
        sa.Column("is_suspicious", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("pow_hash", sa.String(length=64), nullable=False),
        sa.Column("pow_nonce", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_keystroke_logs_user_id_users", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_keystroke_logs"),
    )
    op.create_index("ix_keystroke_logs_user_created", "keystroke_logs", ["user_id", "created_at"], unique=False)
    op.create_index("ix_keystroke_logs_suspicious", "keystroke_logs", ["is_suspicious"], unique=False)

    op.create_table(
        "login_blocks",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=255), nullable=True),
        sa.Column("blocked_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("unblocked_early", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_login_blocks_user_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_login_blocks"),
    )
    op.create_index("ix_login_blocks_user_until", "login_blocks", ["user_id", "blocked_until"], unique=False)

    op.create_table(
        "campaigns",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("title", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("goal_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("current_amount", sa.Numeric(precision=12, scale=2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="INR"),
        sa.Column("creator_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="pending"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("risk_flagged", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("risk_reasons", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("goal_amount >= 100", name="ck_campaigns_goal_amount_min"),
        sa.CheckConstraint("current_amount >= 0", name="ck_campaigns_current_amount_non_negative"),
        sa.CheckConstraint("currency IN ('INR', 'USD')", name="ck_campaigns_currency_valid"),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="ck_campaigns_status_valid"),
        sa.ForeignKeyConstraint(["creator_id"], ["users.id"], name="fk_campaigns_creator_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_campaigns"),
    )
    op.create_index("ix_campaigns_status_active", "campaigns", ["status", "is_active"], unique=False)
    op.create_index("ix_campaigns_creator", "campaigns", ["creator_id"], unique=False)

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=150), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("type", sa.String(length=30), nullable=False, server_default="info"),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_notifications_user_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_notifications"),
    )
    op.create_index("ix_notifications_user_read_created", "notifications", ["user_id", "is_read", "created_at"], unique=False)

    op.create_table(
        "fraud_risk_events",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("entity_type", sa.String(length=30), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("risk_score", sa.Float(), nullable=True),
        sa.Column("risk_level", sa.String(length=20), nullable=False, server_default="Low"),
        sa.Column("reason_codes", sa.Text(), nullable=True),
        sa.Column("review_status", sa.String(length=30), nullable=False, server_default="pending_review"),
        sa.Column("provider_event_id", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], name="fk_fraud_risk_events_reviewed_by_users", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_fraud_risk_events_user_id_users", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_fraud_risk_events"),
        sa.UniqueConstraint("provider_event_id", name="uq_fraud_risk_events_provider_event_id"),
    )
    op.create_index("ix_fraud_risk_events_status_created", "fraud_risk_events", ["review_status", "created_at"], unique=False)

    op.create_table(
        "donations",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="INR"),
        sa.Column("campaign_id", sa.Integer(), nullable=False),
        sa.Column("donor_id", sa.Integer(), nullable=False),
        sa.Column("payment_method", sa.String(length=30), nullable=False, server_default="upi"),
        sa.Column("payment_status", sa.String(length=20), nullable=False, server_default="paid"),
        sa.Column("provider_order_id", sa.String(length=100), nullable=True),
        sa.Column("provider_payment_id", sa.String(length=100), nullable=True),
        sa.Column("is_suspicious", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("anomaly_score", sa.Float(), nullable=True),
        sa.Column("risk_level", sa.String(length=20), nullable=False, server_default="Low"),
        sa.Column("risk_reasons", sa.Text(), nullable=True),
        sa.Column("review_status", sa.String(length=30), nullable=False, server_default="none"),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("tx_hash", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("donated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_donations_amount_positive"),
        sa.CheckConstraint("currency IN ('INR', 'USD')", name="ck_donations_currency_valid"),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], name="fk_donations_campaign_id_campaigns", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["donor_id"], ["users.id"], name="fk_donations_donor_id_users", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], name="fk_donations_reviewed_by_users", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_donations"),
    )
    op.create_index("ix_donations_campaign_donated", "donations", ["campaign_id", "donated_at"], unique=False)
    op.create_index("ix_donations_donor", "donations", ["donor_id"], unique=False)
    op.create_index("ix_donations_payment_status", "donations", ["payment_status"], unique=False)

    op.create_table(
        "payment_transactions",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("campaign_id", sa.Integer(), nullable=False),
        sa.Column("donation_id", sa.Integer(), nullable=True),
        sa.Column("provider", sa.String(length=30), nullable=False, server_default="razorpay"),
        sa.Column("payment_method", sa.String(length=30), nullable=False, server_default="upi"),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="INR"),
        sa.Column("receipt", sa.String(length=80), nullable=False),
        sa.Column("provider_order_id", sa.String(length=100), nullable=True),
        sa.Column("provider_payment_id", sa.String(length=100), nullable=True),
        sa.Column("provider_refund_id", sa.String(length=100), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="pending"),
        sa.Column("failure_reason", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("amount > 0", name="ck_payment_transactions_amount_positive"),
        sa.CheckConstraint("amount_paise > 0", name="ck_payment_transactions_amount_paise_positive"),
        sa.CheckConstraint(
            "status IN ('pending', 'paid', 'failed', 'cancelled', 'refunded')",
            name="ck_payment_transactions_status_valid",
        ),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], name="fk_payment_transactions_campaign_id_campaigns", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["donation_id"], ["donations.id"], name="fk_payment_transactions_donation_id_donations", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_payment_transactions_user_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_payment_transactions"),
        sa.UniqueConstraint("provider_order_id", name="uq_payment_transactions_provider_order_id"),
        sa.UniqueConstraint("provider_payment_id", name="uq_payment_transactions_provider_payment_id"),
        sa.UniqueConstraint("receipt", name="uq_payment_transactions_receipt"),
    )
    op.create_index("ix_payment_transactions_user_status", "payment_transactions", ["user_id", "status"], unique=False)

    op.create_table(
        "documents",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("campaign_id", sa.Integer(), nullable=False),
        sa.Column("uploaded_by", sa.Integer(), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256_hash", sa.String(length=64), nullable=False),
        sa.Column("ocr_status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("file_size_bytes > 0 AND file_size_bytes <= 5242880", name="ck_documents_file_size_limit"),
        sa.CheckConstraint(
            "ocr_status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_documents_ocr_status_valid",
        ),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], name="fk_documents_campaign_id_campaigns", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"], name="fk_documents_uploaded_by_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_documents"),
        sa.UniqueConstraint("storage_key", name="uq_documents_storage_key"),
    )
    op.create_index("ix_documents_campaign", "documents", ["campaign_id"], unique=False)

    op.create_table(
        "document_findings",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("campaign_id", sa.Integer(), nullable=False),
        sa.Column("extracted_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("extracted_amount", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("extracted_currency", sa.String(length=3), nullable=True),
        sa.Column("extracted_date", sa.String(length=50), nullable=True),
        sa.Column("issuer_name", sa.String(length=150), nullable=True),
        sa.Column("confidence_score", sa.Float(), nullable=True),
        sa.Column("mismatch_flagged", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("mismatch_notes", sa.Text(), nullable=True),
        sa.Column("review_status", sa.String(length=30), nullable=False, server_default="pending_review"),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "review_status IN ('pending_review', 'confirmed_match', 'confirmed_mismatch', 'uncertain')",
            name="ck_document_findings_review_status_valid",
        ),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], name="fk_document_findings_campaign_id_campaigns", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], name="fk_document_findings_document_id_documents", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], name="fk_document_findings_reviewed_by_users", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_document_findings"),
    )
    op.create_index("ix_document_findings_campaign", "document_findings", ["campaign_id"], unique=False)

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("campaign_id", sa.Integer(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("chunk_text", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("embedding", EmbeddingVector(384), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], name="fk_document_chunks_campaign_id_campaigns", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], name="fk_document_chunks_document_id_documents", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_document_chunks"),
        sa.UniqueConstraint("document_id", "chunk_index", name="uq_document_chunks_document_chunk_order"),
    )
    op.create_index("ix_document_chunks_campaign", "document_chunks", ["campaign_id"], unique=False)

    op.create_table(
        "risk_assessments",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("entity_type", sa.String(length=30), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("model_version", sa.String(length=50), nullable=False),
        sa.Column("raw_anomaly_score", sa.Float(), nullable=True),
        sa.Column("risk_band", sa.String(length=20), nullable=False, server_default="Low"),
        sa.Column("is_calibrated", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("reason_codes", JSONData, nullable=False),
        sa.Column("graph_metrics", JSONData, nullable=True),
        sa.Column("assessed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("risk_band IN ('Low', 'Medium', 'High')", name="ck_risk_assessments_risk_band_valid"),
        sa.PrimaryKeyConstraint("id", name="pk_risk_assessments"),
    )
    op.create_index("ix_risk_assessments_entity", "risk_assessments", ["entity_type", "entity_id"], unique=False)

    op.create_table(
        "investigations",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("campaign_id", sa.Integer(), nullable=False),
        sa.Column("requested_by", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="queued"),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("evidence_items", JSONData, nullable=True),
        sa.Column("open_questions", JSONData, nullable=True),
        sa.Column("uncertainty_notes", sa.Text(), nullable=True),
        sa.Column("human_decision", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("decision_notes", sa.Text(), nullable=True),
        sa.Column("decided_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'draft_ready', 'completed', 'failed')",
            name="ck_investigations_status_valid",
        ),
        sa.CheckConstraint(
            "human_decision IN ('pending', 'approved', 'rejected', 'needs_info')",
            name="ck_investigations_human_decision_valid",
        ),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], name="fk_investigations_campaign_id_campaigns", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"], name="fk_investigations_decided_by_users", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"], name="fk_investigations_requested_by_users", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_investigations"),
    )
    op.create_index("ix_investigations_campaign_created", "investigations", ["campaign_id", "created_at"], unique=False)

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("actor_role", sa.String(length=30), nullable=False),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("entity_type", sa.String(length=40), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("details_json", JSONData, nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], name="fk_audit_logs_actor_id_users", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_audit_logs"),
    )
    op.create_index("ix_audit_logs_entity_created", "audit_logs", ["entity_type", "entity_id", "created_at"], unique=False)

    op.create_table(
        "blockchain_records",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("donation_id", sa.Integer(), nullable=True),
        sa.Column("campaign_id", sa.Integer(), nullable=False),
        sa.Column("chain_id", sa.Integer(), nullable=False, server_default=sa.text("11155111")),
        sa.Column("contract_address", sa.String(length=64), nullable=False),
        sa.Column("tx_hash", sa.String(length=100), nullable=False),
        sa.Column("block_number", sa.Integer(), nullable=True),
        sa.Column("event_name", sa.String(length=64), nullable=False, server_default="DonationStored"),
        sa.Column("verification_status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "verification_status IN ('pending', 'verified', 'mismatch', 'failed')",
            name="ck_blockchain_records_verification_status_valid",
        ),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], name="fk_blockchain_records_campaign_id_campaigns", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["donation_id"], ["donations.id"], name="fk_blockchain_records_donation_id_donations", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_blockchain_records"),
        sa.UniqueConstraint("tx_hash", name="uq_blockchain_records_tx_hash"),
    )
    op.create_index("ix_blockchain_records_campaign", "blockchain_records", ["campaign_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_blockchain_records_campaign", table_name="blockchain_records")
    op.drop_table("blockchain_records")
    op.drop_index("ix_audit_logs_entity_created", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index("ix_investigations_campaign_created", table_name="investigations")
    op.drop_table("investigations")
    op.drop_index("ix_risk_assessments_entity", table_name="risk_assessments")
    op.drop_table("risk_assessments")
    op.drop_index("ix_document_chunks_campaign", table_name="document_chunks")
    op.drop_table("document_chunks")
    op.drop_index("ix_document_findings_campaign", table_name="document_findings")
    op.drop_table("document_findings")
    op.drop_index("ix_documents_campaign", table_name="documents")
    op.drop_table("documents")
    op.drop_index("ix_payment_transactions_user_status", table_name="payment_transactions")
    op.drop_table("payment_transactions")
    op.drop_index("ix_donations_payment_status", table_name="donations")
    op.drop_index("ix_donations_donor", table_name="donations")
    op.drop_index("ix_donations_campaign_donated", table_name="donations")
    op.drop_table("donations")
    op.drop_index("ix_fraud_risk_events_status_created", table_name="fraud_risk_events")
    op.drop_table("fraud_risk_events")
    op.drop_index("ix_notifications_user_read_created", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_campaigns_creator", table_name="campaigns")
    op.drop_index("ix_campaigns_status_active", table_name="campaigns")
    op.drop_table("campaigns")
    op.drop_index("ix_login_blocks_user_until", table_name="login_blocks")
    op.drop_table("login_blocks")
    op.drop_index("ix_keystroke_logs_suspicious", table_name="keystroke_logs")
    op.drop_index("ix_keystroke_logs_user_created", table_name="keystroke_logs")
    op.drop_table("keystroke_logs")
    op.drop_table("keystroke_profiles")
    op.drop_table("sandbox_payments")
    op.drop_table("users")
