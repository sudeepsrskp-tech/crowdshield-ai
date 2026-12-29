
"""add unique donation id to blockchain records

Revision ID: bd8efde6e6b0
Revises: 0004_add_campaign_archive_metadata
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "bd8efde6e6b0"
down_revision: str | Sequence[str] | None = "0004_add_campaign_archive_metadata"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("blockchain_records") as batch_op:
        batch_op.create_unique_constraint(
            "uq_blockchain_records_donation_id",
            ["donation_id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("blockchain_records") as batch_op:
        batch_op.drop_constraint(
            "uq_blockchain_records_donation_id",
            type_="unique",
        )
