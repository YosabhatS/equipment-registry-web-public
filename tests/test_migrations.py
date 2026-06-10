"""
test_migrations.py — verify that recent alembic migrations are reversible.

Each test:
  1. assumes the schema starts at HEAD,
  2. downgrades to the previous revision,
  3. asserts the schema reverted to the expected shape (column gone, nullable
     flag flipped, etc.),
  4. upgrades back to HEAD,
  5. asserts the schema is restored.

The try/finally guarantees the schema ends at HEAD even when assertions fail
— other tests in the session depend on the head-state schema.
"""
import os

import pytest
from alembic import command
from alembic.config import Config

from web.config import settings
from .conftest import _sync_fetchone


def _alembic_cfg() -> Config:
    here = os.path.dirname(os.path.abspath(__file__))
    cfg = Config(os.path.join(here, "..", "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", settings.database_url)
    return cfg


def _column_exists(table: str, column: str) -> bool:
    row = _sync_fetchone(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = %s AND column_name = %s",
        (table, column),
    )
    return row is not None


def _column_is_nullable(table: str, column: str) -> bool:
    row = _sync_fetchone(
        "SELECT is_nullable FROM information_schema.columns "
        "WHERE table_name = %s AND column_name = %s",
        (table, column),
    )
    assert row is not None, f"column {table}.{column} not found"
    return row[0] == "YES"


def test_migration_0003_roundtrip():
    """0003 adds users.pw_version; downgrade must drop it, upgrade must restore it."""
    cfg = _alembic_cfg()
    try:
        assert _column_exists("users", "pw_version"), "precondition: column should exist at HEAD"

        command.downgrade(cfg, "0002")
        assert not _column_exists("users", "pw_version"), \
            "downgrade 0003 should drop users.pw_version"

        command.upgrade(cfg, "head")
        assert _column_exists("users", "pw_version"), \
            "re-upgrade should restore users.pw_version"
    finally:
        # Always leave the schema at head so subsequent tests still work.
        command.upgrade(cfg, "head")


def test_migration_0004_roundtrip():
    """0004 adds equipment_location_history.user_id and makes location_id
    nullable; downgrade must reverse both changes, upgrade must reapply them."""
    cfg = _alembic_cfg()
    try:
        assert _column_exists("equipment_location_history", "user_id"), \
            "precondition: user_id should exist at HEAD"
        assert _column_is_nullable("equipment_location_history", "location_id"), \
            "precondition: location_id should be nullable at HEAD"

        command.downgrade(cfg, "0003")
        assert not _column_exists("equipment_location_history", "user_id"), \
            "downgrade 0004 should drop user_id"
        assert not _column_is_nullable("equipment_location_history", "location_id"), \
            "downgrade 0004 should make location_id NOT NULL again"

        command.upgrade(cfg, "head")
        assert _column_exists("equipment_location_history", "user_id"), \
            "re-upgrade should restore user_id"
        assert _column_is_nullable("equipment_location_history", "location_id"), \
            "re-upgrade should re-allow NULL on location_id"
    finally:
        command.upgrade(cfg, "head")
