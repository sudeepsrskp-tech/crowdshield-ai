"""Add transparency_plan_json column to campaigns table

Revision ID: 0003_add_campaign_transparency_plan
Revises: 0002_add_user_token_version
Create Date: 2026-12-26 19:20:00
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0003_add_campaign_transparency_plan"
down_revision: str | Sequence[str] | None = "0002_add_user_token_version"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("campaigns") as batch_op:
        batch_op.add_column(sa.Column("transparency_plan_json", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("campaigns") as batch_op:
        batch_op.drop_column("transparency_plan_json")
