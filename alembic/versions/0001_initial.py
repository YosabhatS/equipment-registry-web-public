"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-05-09
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "acquisition_method",
        sa.Column("id",   sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.Text(), nullable=False, unique=True),
    )

    op.create_table(
        "fund_type",
        sa.Column("id",   sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.Text(), nullable=False, unique=True),
    )

    op.create_table(
        "status",
        sa.Column("id",   sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.Text(), nullable=False, unique=True),
    )

    op.create_table(
        "location",
        sa.Column("id",          sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("building",    sa.Text()),
        sa.Column("description", sa.Text()),
        sa.Column("updated_at",  sa.TIMESTAMP(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("building", name="uq_location_building"),
    )

    op.create_table(
        "equipment",
        sa.Column("id",                    sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("registration_no",       sa.Text(), nullable=False, unique=True),
        sa.Column("name",                  sa.Text(), nullable=False),
        sa.Column("description",           sa.Text()),
        sa.Column("brand",                 sa.Text()),
        sa.Column("model",                 sa.Text()),
        sa.Column("country_of_origin",     sa.Text()),
        sa.Column("quantity",              sa.Integer(), nullable=False, server_default="1"),
        sa.Column("unit",                  sa.Text()),
        sa.Column("unit_price",            sa.Numeric(15, 2)),
        sa.Column("fiscal_year",           sa.Integer()),
        sa.Column("acquisition_method_id", sa.Integer(), sa.ForeignKey("acquisition_method.id")),
        sa.Column("fund_type_id",          sa.Integer(), sa.ForeignKey("fund_type.id")),
        sa.Column("status_id",             sa.Integer(), sa.ForeignKey("status.id")),
        sa.Column("current_location_id",   sa.Integer(), sa.ForeignKey("location.id")),
        sa.Column("created_at",            sa.TIMESTAMP(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at",            sa.TIMESTAMP(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("idx_equipment_registration_no",   "equipment", ["registration_no"])
    op.create_index("idx_equipment_fiscal_year",       "equipment", ["fiscal_year"])
    op.create_index("idx_equipment_status_id",         "equipment", ["status_id"])
    op.create_index("idx_equipment_current_location",  "equipment", ["current_location_id"])

    op.create_table(
        "equipment_location_history",
        sa.Column("id",           sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("equipment_id", sa.Integer(), sa.ForeignKey("equipment.id", ondelete="CASCADE"), nullable=False),
        sa.Column("location_id",  sa.Integer(), sa.ForeignKey("location.id"), nullable=False),
        sa.Column("moved_at",     sa.Date(), server_default=sa.func.current_date()),
        sa.Column("note",         sa.Text()),
        sa.Column("created_at",   sa.TIMESTAMP(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("idx_location_history_equipment", "equipment_location_history", ["equipment_id"])

    op.create_table(
        "users",
        sa.Column("id",              sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("username",        sa.Text(), nullable=False, unique=True),
        sa.Column("password",        sa.Text(), nullable=False),
        sa.Column("force_change_pw", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_active",       sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("role",            sa.String(20), nullable=False, server_default="'user'"),
        sa.Column("display_name",    sa.Text()),
        sa.Column("created_at",      sa.TIMESTAMP(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at",      sa.TIMESTAMP(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('admin', 'user')", name="ck_users_role"),
    )

    op.create_table(
        "roles",
        sa.Column("id",          sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name",        sa.Text(), nullable=False, unique=True),
        sa.Column("description", sa.Text()),
    )

    op.create_table(
        "user_roles",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("role_id", sa.Integer(), sa.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("user_roles")
    op.drop_table("roles")
    op.drop_table("users")
    op.drop_table("equipment_location_history")
    op.drop_table("equipment")
    op.drop_table("location")
    op.drop_table("status")
    op.drop_table("fund_type")
    op.drop_table("acquisition_method")
