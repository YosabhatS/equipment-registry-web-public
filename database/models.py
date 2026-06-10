from sqlalchemy import (
    Boolean, Column, Date, Integer, MetaData, Numeric,
    String, Table, Text, TIMESTAMP, ForeignKey, Index,
    func, text,
)

metadata = MetaData()

acquisition_method = Table(
    "acquisition_method", metadata,
    Column("id",   Integer, primary_key=True, autoincrement=True),
    Column("name", Text, nullable=False, unique=True),
)

fund_type = Table(
    "fund_type", metadata,
    Column("id",   Integer, primary_key=True, autoincrement=True),
    Column("name", Text, nullable=False, unique=True),
)

status = Table(
    "status", metadata,
    Column("id",   Integer, primary_key=True, autoincrement=True),
    Column("name", Text, nullable=False, unique=True),
)

location = Table(
    "location", metadata,
    Column("id",          Integer, primary_key=True, autoincrement=True),
    Column("building",    Text, unique=True),
    Column("description", Text),
    Column("updated_at",  TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now()),
)

equipment = Table(
    "equipment", metadata,
    Column("id",                    Integer, primary_key=True, autoincrement=True),
    Column("registration_no",       Text, nullable=False, unique=True),
    Column("name",                  Text, nullable=False),
    Column("description",           Text),
    Column("brand",                 Text),
    Column("model",                 Text),
    Column("country_of_origin",     Text),
    Column("quantity",              Integer, nullable=False, server_default="1"),
    Column("unit",                  Text),
    Column("unit_price",            Numeric(15, 2)),
    Column("fiscal_year",           Integer),
    Column("acquisition_method_id", Integer, ForeignKey("acquisition_method.id")),
    Column("fund_type_id",          Integer, ForeignKey("fund_type.id")),
    Column("status_id",             Integer, ForeignKey("status.id")),
    Column("current_location_id",   Integer, ForeignKey("location.id")),
    Column("created_at",            TIMESTAMP(timezone=True), server_default=func.now()),
    Column("updated_at",            TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now()),
    Index("idx_equipment_registration_no", "registration_no"),
    Index("idx_equipment_fiscal_year",     "fiscal_year"),
    Index("idx_equipment_status_id",       "status_id"),
    Index("idx_equipment_current_location","current_location_id"),
)

equipment_location_history = Table(
    "equipment_location_history", metadata,
    Column("id",           Integer, primary_key=True, autoincrement=True),
    Column("equipment_id", Integer, ForeignKey("equipment.id", ondelete="CASCADE"), nullable=False),
    # location_id is nullable to support "location cleared" history rows.
    Column("location_id",  Integer, ForeignKey("location.id"), nullable=True),
    Column("user_id",      Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    Column("moved_at",     Date, server_default=func.current_date()),
    Column("note",         Text),
    Column("created_at",   TIMESTAMP(timezone=True), server_default=func.now()),
    Index("idx_location_history_equipment", "equipment_id"),
    Index("idx_loc_history_user_id",        "user_id"),
)

users = Table(
    "users", metadata,
    Column("id",              Integer, primary_key=True, autoincrement=True),
    Column("username",        Text, nullable=False, unique=True),
    Column("password",        Text, nullable=False),
    Column("force_change_pw", Boolean, nullable=False, server_default="false"),
    Column("is_active",       Boolean, nullable=False, server_default="true"),
    Column("role",            String(20), nullable=False, server_default="'user'"),
    Column("display_name",    Text),
    # pw_version is bumped on every password change so previously-issued JWTs
    # (which embed the version they were minted with) can be invalidated atomically.
    Column("pw_version",      Integer, nullable=False, server_default="0"),
    Column("created_at",      TIMESTAMP(timezone=True), server_default=func.now()),
    Column("updated_at",      TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now()),
)

audit_log = Table(
    "audit_log", metadata,
    Column("id",          Integer, primary_key=True, autoincrement=True),
    Column("user_id",     Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    Column("action",      String(50), nullable=False),
    Column("entity",      String(50), nullable=True),
    Column("entity_id",   Integer, nullable=True),
    Column("detail_json", Text, nullable=True),
    Column("created_at",  TIMESTAMP(timezone=True), server_default=func.now()),
    Index("idx_audit_log_user_id",    "user_id"),
    Index("idx_audit_log_entity",     "entity", "entity_id"),
    Index("idx_audit_log_created_at", "created_at"),
)

reset_db_requests = Table(
    "reset_db_requests", metadata,
    Column("id",            Integer, primary_key=True, autoincrement=True),
    Column("admin_user_id", Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    Column("token_hash",    String(64), nullable=False, unique=True),
    Column("reason",        Text, nullable=False),
    Column("client_ip",     String(64), nullable=True),
    Column("user_agent",    String(255), nullable=True),
    Column("requested_at",  TIMESTAMP(timezone=True), server_default=func.now(), nullable=False),
    Column("not_before_at", TIMESTAMP(timezone=True), nullable=False),
    Column("expires_at",    TIMESTAMP(timezone=True), nullable=False),
    Column("status",        String(20), nullable=False, server_default="pending"),
    Column("executed_at",   TIMESTAMP(timezone=True), nullable=True),
    Column("snapshot_path", String(500), nullable=True),
    Column("before_count",  Integer, nullable=True),
    Column("cancel_reason", String(100), nullable=True),
    Index("idx_reset_db_status_expires",  "status", "expires_at"),
    Index("idx_reset_db_admin_requested", "admin_user_id", text("requested_at DESC")),
)

# Phase 4+: RBAC stub tables — not active yet, referenced nowhere in current code
roles = Table(
    "roles", metadata,
    Column("id",          Integer, primary_key=True, autoincrement=True),
    Column("name",        Text, nullable=False, unique=True),
    Column("description", Text),
)

user_roles = Table(
    "user_roles", metadata,
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("role_id", Integer, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
)
