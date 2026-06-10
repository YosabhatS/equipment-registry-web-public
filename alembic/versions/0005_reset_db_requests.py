"""reset_db_requests table — audit/control of destructive reset-database operations

Revision ID: 0005
Revises: 0004
Create Date: 2026-05-17
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "reset_db_requests",
        sa.Column("id",             sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("admin_user_id",  sa.Integer(),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("token_hash",     sa.String(64), nullable=False, unique=True),
        sa.Column("reason",         sa.Text(), nullable=False),
        sa.Column("client_ip",      sa.String(64), nullable=True),
        sa.Column("user_agent",     sa.String(255), nullable=True),
        sa.Column("requested_at",   sa.TIMESTAMP(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("not_before_at",  sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("expires_at",     sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("status",         sa.String(20), nullable=False, server_default="pending"),
        sa.Column("executed_at",    sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("snapshot_path",  sa.String(500), nullable=True),
        sa.Column("before_count",   sa.Integer(), nullable=True),
        sa.Column("cancel_reason",  sa.String(100), nullable=True),
    )
    op.create_index(
        "idx_reset_db_status_expires", "reset_db_requests", ["status", "expires_at"]
    )
    op.create_index(
        "idx_reset_db_admin_requested",
        "reset_db_requests",
        ["admin_user_id", sa.text("requested_at DESC")],
    )


def downgrade() -> None:
    op.drop_index("idx_reset_db_admin_requested", table_name="reset_db_requests")
    op.drop_index("idx_reset_db_status_expires", table_name="reset_db_requests")
    op.drop_table("reset_db_requests")
