"""reset_db_service — defense-in-depth orchestration for the destructive
'reset database' admin operation.

Two-step flow:
  1. request_reset()  — verify password, create token, audit "reset_db_request"
  2. execute_reset()  — verify token+phrase+IP+count, snapshot, delete, audit "reset_db_execute"

Every failure path commits the audit row explicitly before raising so the
forensic trail survives the outer get_db() rollback.
"""
import gzip
import hashlib
import json
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from web.config import settings
from web.database import queries as db_queries

logger = logging.getLogger(__name__)


class ResetDbError(Exception):
    """Raised by request_reset / execute_reset; carries HTTP status + detail."""
    def __init__(self, status_code: int, detail: str, cancel_reason: str | None = None):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.cancel_reason = cancel_reason


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def request_reset(
    db: AsyncSession,
    admin: dict,
    current_password: str,
    reason: str,
    *,
    client_ip: str | None,
    user_agent: str | None,
) -> dict:
    """Issue a one-time reset token after verifying the admin's password."""
    if not settings.allow_reset_db:
        raise ResetDbError(503, "ฟีเจอร์รีเซ็ตฐานข้อมูลถูกปิดในระบบนี้")

    verified = await db_queries.authenticate(db, admin["username"], current_password)
    if verified is None or verified["id"] != admin["id"]:
        # No audit row here (yet) — we don't want to leak password-guess
        # signal on the same channel as the reset audit. Login_fail-style
        # audit is intentionally out of scope for this flow.
        raise ResetDbError(401, "รหัสผ่านไม่ถูกต้อง")

    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_token(raw_token)
    now = datetime.now(timezone.utc)
    not_before_at = now + timedelta(seconds=settings.reset_db_cooldown_seconds)
    expires_at = now + timedelta(seconds=settings.reset_db_token_ttl_seconds)

    request_id = await db_queries.create_reset_db_request(
        db,
        admin_id=admin["id"],
        token_hash=token_hash,
        reason=reason,
        client_ip=client_ip,
        user_agent=user_agent,
        not_before_at=not_before_at,
        expires_at=expires_at,
    )

    expected_count = await db_queries.count_equipment(db)

    # Fail-loud audit (no try/except). If this raises, get_db() rolls back the
    # request row too — which is the correct outcome (no audit, no request).
    await db_queries.write_audit_log(
        db,
        admin["id"],
        "reset_db_request",
        detail={
            "request_id": request_id,
            "reason": reason,
            "ip": client_ip,
            "user_agent": user_agent,
            "expected_count": expected_count,
        },
    )

    return {
        "token": raw_token,
        "request_id": request_id,
        "expected_count": expected_count,
        "not_before_at": not_before_at.isoformat(),
        "expires_at": expires_at.isoformat(),
        "cooldown_seconds": settings.reset_db_cooldown_seconds,
    }


async def _cancel_and_raise(
    db: AsyncSession,
    *,
    request_id: int,
    admin_id: int,
    cancel_reason: str,
    client_ip: str | None,
    user_agent: str | None,
    status_code: int,
    detail: str,
) -> None:
    """Mark request cancelled + write blocked audit + commit explicitly, then raise."""
    try:
        await db_queries.mark_reset_db_request_cancelled(db, request_id, cancel_reason)
        await db_queries.write_audit_log(
            db,
            admin_id,
            "reset_db_blocked",
            detail={
                "request_id": request_id,
                "cancel_reason": cancel_reason,
                "ip": client_ip,
                "user_agent": user_agent,
            },
        )
        await db.commit()
    except Exception:
        # Best-effort: we still want to surface the user-facing error even if
        # the cancel-side bookkeeping itself fails.
        logger.exception("Failed to persist reset_db_blocked audit for request %s", request_id)
        try:
            await db.rollback()
        except Exception:
            pass
    raise ResetDbError(status_code, detail, cancel_reason=cancel_reason)


async def execute_reset(
    db: AsyncSession,
    admin: dict,
    raw_token: str,
    confirm_phrase: str,
    expected_count: int,
    *,
    client_ip: str | None,
    user_agent: str | None,
) -> dict:
    """Validate the token + every guard, snapshot, delete, and audit."""
    if not settings.allow_reset_db:
        raise ResetDbError(503, "ฟีเจอร์รีเซ็ตฐานข้อมูลถูกปิดในระบบนี้")

    token_hash = _hash_token(raw_token)
    row = await db_queries.get_reset_db_request_by_token(db, token_hash)
    if row is None:
        raise ResetDbError(404, "token ไม่ถูกต้องหรือถูกใช้แล้ว")

    request_id = row["id"]
    now = datetime.now(timezone.utc)

    # Layered guards — order matters: cheap/identity checks first.
    if row["status"] != "pending":
        await _cancel_and_raise(
            db, request_id=request_id, admin_id=admin["id"],
            cancel_reason="status_invalid", client_ip=client_ip, user_agent=user_agent,
            status_code=409, detail="คำขอนี้ถูกใช้หรือยกเลิกไปแล้ว",
        )

    if admin["id"] != row["admin_user_id"]:
        await _cancel_and_raise(
            db, request_id=request_id, admin_id=admin["id"],
            cancel_reason="admin_mismatch", client_ip=client_ip, user_agent=user_agent,
            status_code=403, detail="ผู้ใช้ปัจจุบันไม่ใช่คนที่สร้างคำขอนี้",
        )

    if now < row["not_before_at"]:
        remaining = int((row["not_before_at"] - now).total_seconds()) + 1
        await _cancel_and_raise(
            db, request_id=request_id, admin_id=admin["id"],
            cancel_reason="too_early", client_ip=client_ip, user_agent=user_agent,
            status_code=425, detail=f"ต้องรออีกประมาณ {remaining} วินาทีก่อนกดยืนยัน",
        )

    if now > row["expires_at"]:
        await _cancel_and_raise(
            db, request_id=request_id, admin_id=admin["id"],
            cancel_reason="expired", client_ip=client_ip, user_agent=user_agent,
            status_code=410, detail="token หมดอายุ กรุณาเริ่มขั้นตอนใหม่",
        )

    if confirm_phrase != settings.reset_db_required_phrase:
        await _cancel_and_raise(
            db, request_id=request_id, admin_id=admin["id"],
            cancel_reason="wrong_phrase", client_ip=client_ip, user_agent=user_agent,
            status_code=400, detail="วลียืนยันไม่ตรง",
        )

    if settings.reset_db_bind_ip and client_ip != row["client_ip"]:
        await _cancel_and_raise(
            db, request_id=request_id, admin_id=admin["id"],
            cancel_reason="ip_mismatch", client_ip=client_ip, user_agent=user_agent,
            status_code=403, detail="IP ปัจจุบันไม่ตรงกับ IP ตอนขออนุมัติ",
        )

    actual_count = await db_queries.count_equipment(db)
    if actual_count != expected_count:
        await _cancel_and_raise(
            db, request_id=request_id, admin_id=admin["id"],
            cancel_reason="count_mismatch", client_ip=client_ip, user_agent=user_agent,
            status_code=409,
            detail=(
                f"จำนวนข้อมูลเปลี่ยนระหว่างขออนุมัติ "
                f"(คาดว่า {expected_count} แต่พบ {actual_count})"
            ),
        )

    # ── snapshot BEFORE delete; if snapshot fails, abort and keep data ────────
    try:
        snapshot = await db_queries.dump_equipment_snapshot(db)
        os.makedirs(settings.reset_db_backup_dir, mode=0o700, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        snapshot_path = os.path.join(
            settings.reset_db_backup_dir,
            f"reset_db_{ts}_admin{admin['id']}.json.gz",
        )
        payload = json.dumps(snapshot, ensure_ascii=False, default=str).encode("utf-8")
        with gzip.open(snapshot_path, "wb") as f:
            f.write(payload)
        try:
            os.chmod(snapshot_path, 0o600)
        except OSError:
            # chmod can fail on some filesystems (e.g. Windows bind mounts); not fatal.
            logger.warning("chmod on snapshot %s failed; continuing", snapshot_path)
    except Exception as exc:
        logger.exception("Snapshot failed for request %s", request_id)
        await _cancel_and_raise(
            db, request_id=request_id, admin_id=admin["id"],
            cancel_reason="snapshot_fail", client_ip=client_ip, user_agent=user_agent,
            status_code=500, detail=f"สำรองข้อมูลล้มเหลว ยกเลิกการลบ: {exc}",
        )

    # ── delete (atomic via outer get_db() transaction) ────────────────────────
    result = await db_queries.reset_database(db)
    await db_queries.mark_reset_db_request_executed(
        db, request_id, snapshot_path, expected_count
    )
    # Fail-loud audit — if this raises, get_db() rolls back the DELETE too.
    # That is the desired all-or-nothing behavior.
    await db_queries.write_audit_log(
        db,
        admin["id"],
        "reset_db_execute",
        detail={
            "request_id": request_id,
            "before_count": expected_count,
            "snapshot_path": snapshot_path,
            "reason": row["reason"],
            "ip": client_ip,
            "user_agent": user_agent,
        },
    )
    return {
        "deleted": result["deleted"],
        "snapshot_path": snapshot_path,
        "request_id": request_id,
    }
