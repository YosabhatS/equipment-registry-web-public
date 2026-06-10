"""audit_log table

Revision ID: 0002
Revises: 0001
Create Date: 2026-05-09
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "audit_log",
        sa.Column("id",          sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id",     sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("action",      sa.String(50), nullable=False),
        sa.Column("entity",      sa.String(50), nullable=True),
        sa.Column("entity_id",   sa.Integer(), nullable=True),
        sa.Column("detail_json", sa.Text(), nullable=True),
        sa.Column("created_at",  sa.TIMESTAMP(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("idx_audit_log_user_id",   "audit_log", ["user_id"])
    op.create_index("idx_audit_log_entity",    "audit_log", ["entity", "entity_id"])
    op.create_index("idx_audit_log_created_at","audit_log", ["created_at"])


def downgrade() -> None:
    op.drop_table("audit_log")
