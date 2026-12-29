"""Add token_version column to users for JWT session revocation

Revision ID: 0002_add_user_token_version
Revises: 0001_initial_crowdshield
Create Date: 2026-12-25 19:22:00
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0002_add_user_token_version"
down_revision: str | Sequence[str] | None = "0001_initial_crowdshield"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column("token_version", sa.Integer(), nullable=False, server_default=sa.text("1"))
        )
        batch_op.create_check_constraint(
            "ck_users_token_version_positive",
            "token_version >= 1",
        )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("ck_users_token_version_positive", type_="check")
        batch_op.drop_column("token_version")
