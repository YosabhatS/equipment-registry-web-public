"""
test_conftest_guard.py — verify the DSN guard in conftest.assert_test_db()
refuses to run against production-looking database URLs.
"""
import pytest

from .conftest import assert_test_db


def test_guard_accepts_test_dsn(monkeypatch):
    """DSN ending in *_test should pass."""
    monkeypatch.delenv("PYTEST_ALLOW_PROD_DB", raising=False)
    assert_test_db("postgresql+asyncpg://u:p@host:5432/equipment_db_test")


def test_guard_accepts_dsn_with_test_substring(monkeypatch):
    """DSN whose db name merely contains 'test' should pass."""
    monkeypatch.delenv("PYTEST_ALLOW_PROD_DB", raising=False)
    assert_test_db("postgresql+asyncpg://u:p@host:5432/my_test_database")


def test_guard_rejects_prod_dsn(monkeypatch):
    """DSN without 'test' in the db name must raise SystemExit."""
    monkeypatch.delenv("PYTEST_ALLOW_PROD_DB", raising=False)
    with pytest.raises(SystemExit) as excinfo:
        assert_test_db("postgresql+asyncpg://u:p@host:5432/equipment_db")
    assert "non-test DB" in str(excinfo.value)


def test_guard_escape_hatch_allows_override(monkeypatch):
    """PYTEST_ALLOW_PROD_DB=1 must bypass the guard."""
    monkeypatch.setenv("PYTEST_ALLOW_PROD_DB", "1")
    assert_test_db("postgresql+asyncpg://u:p@host:5432/equipment_db")


def test_guard_strips_query_string(monkeypatch):
    """A DSN with trailing query params should still be inspected correctly."""
    monkeypatch.delenv("PYTEST_ALLOW_PROD_DB", raising=False)
    with pytest.raises(SystemExit):
        assert_test_db("postgresql+asyncpg://u:p@host:5432/prod_db?sslmode=require")
    assert_test_db("postgresql+asyncpg://u:p@host:5432/my_test_db?sslmode=require")
