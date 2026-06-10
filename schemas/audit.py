"""
schemas/audit.py — Pydantic models for /api/admin/audit-log endpoints.

detail_json (TEXT in DB) is parsed into a dict at the router boundary so
the UI receives an object directly and doesn't need to call JSON.parse on
each row.
"""
from pydantic import BaseModel, Field


class AuditLogRow(BaseModel):
    id: int
    user_id: int | None = None
    user_username: str | None = None
    action: str
    entity: str | None = None
    entity_id: int | None = None
    detail: dict | None = None
    created_at: str  # ISO-8601 string


class AuditSearchResult(BaseModel):
    rows: list[AuditLogRow]
    total: int
    total_pages: int
    page: int


class AuditPurgeRequest(BaseModel):
    confirm_word: str = Field(min_length=1, max_length=20)
    # 30-day floor prevents an admin from typing "0" and obliterating the
    # entire audit trail; 3650 ≈ 10 years is a generous upper bound.
    older_than_days: int = Field(ge=30, le=3650)
