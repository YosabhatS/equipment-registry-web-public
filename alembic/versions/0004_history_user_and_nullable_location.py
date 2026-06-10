"""location history user_id + nullable location_id

Revision ID: 0004
Revises: 0003
Create Date: 2026-05-17
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "equipment_location_history",
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "idx_loc_history_user_id", "equipment_location_history", ["user_id"]
    )
    # Allow recording a "location cleared" event (location_id = NULL).
    op.alter_column(
        "equipment_location_history",
        "location_id",
        nullable=True,
        existing_type=sa.Integer(),
    )


def downgrade() -> None:
    op.alter_column(
        "equipment_location_history",
        "location_id",
        nullable=False,
        existing_type=sa.Integer(),
    )
    op.drop_index("idx_loc_history_user_id", table_name="equipment_location_history")
    op.drop_column("equipment_location_history", "user_id")
