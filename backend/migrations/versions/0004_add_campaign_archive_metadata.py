"""Add archived_at and anonymized_at columns to campaigns table.

Revision ID: 0004_add_campaign_archive_metadata
Revises: 0003_add_campaign_transparency_plan
Create Date: 2026-12-27 17:00:00
"""

from alembic import context, op
import sqlalchemy as sa


revision = "0004_add_campaign_archive_metadata"
down_revision = "0003_add_campaign_transparency_plan"
branch_labels = None
depends_on = None


def _existing_campaign_columns() -> set[str]:
    if context.is_offline_mode():
        return set()
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return {col["name"] for col in inspector.get_columns("campaigns")}


def upgrade() -> None:
    existing_cols = _existing_campaign_columns()
    with op.batch_alter_table("campaigns") as batch_op:
        if "archived_at" not in existing_cols:
            batch_op.add_column(sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
        if "anonymized_at" not in existing_cols:
            batch_op.add_column(sa.Column("anonymized_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    existing_cols = _existing_campaign_columns()
    is_offline = context.is_offline_mode()
    with op.batch_alter_table("campaigns") as batch_op:
        if is_offline or "anonymized_at" in existing_cols:
            batch_op.drop_column("anonymized_at")
        if is_offline or "archived_at" in existing_cols:
            batch_op.drop_column("archived_at")
