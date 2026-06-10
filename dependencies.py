from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, status
import jwt
JWTError = jwt.PyJWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from web.config import settings
from web.database.engine import get_db
from web.database.models import users as users_table

ALGORITHM = "HS256"


def create_access_token(data: dict) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_expire_minutes)
    return jwt.encode({**data, "exp": expire, "type": "access"}, settings.secret_key, algorithm=ALGORITHM)


def create_refresh_token(data: dict) -> str:
    expire = datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days)
    return jwt.encode({**data, "exp": expire, "type": "refresh"}, settings.secret_key, algorithm=ALGORITHM)


def _decode_token(token: str, expected_type: str) -> dict:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
        if payload.get("type") != expected_type:
            raise JWTError("wrong token type")
        return payload
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="token ไม่ถูกต้องหรือหมดอายุ")


async def get_active_user(
    access_token: Annotated[str | None, Cookie()] = None,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Resolve the request's user from the access_token cookie.

    Validates the token, fetches the user row, checks that:
      - the user exists and is_active,
      - the token's pw_version (claim "pv") matches the DB row.

    Does NOT enforce force_change_pw — callers that must be reachable while the
    user is locked out for a password change (e.g. /change-password, /logout,
    /me) depend on this. All other endpoints depend on get_current_user.

    The "pv" claim defaults to 0 when missing for backward compatibility with
    tokens minted before the pw_version column existed.
    """
    if not access_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="กรุณาเข้าสู่ระบบ")
    payload = _decode_token(access_token, "access")
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="token ไม่ถูกต้อง")

    try:
        uid = int(user_id)
    except (ValueError, TypeError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="token ไม่ถูกต้อง")
    row = await db.execute(select(users_table).where(users_table.c.id == uid))
    user = row.mappings().fetchone()
    if user is None or not user["is_active"]:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="บัญชีไม่พร้อมใช้งาน")

    token_pv = payload.get("pv", 0)
    if token_pv != user["pw_version"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="เซสชันสิ้นสุดเนื่องจากมีการเปลี่ยนรหัสผ่าน กรุณาเข้าสู่ระบบใหม่",
        )
    return dict(user)


async def get_current_user(user: dict = Depends(get_active_user)) -> dict:
    """Same as get_active_user but rejects users whose force_change_pw flag is
    set — they must change their password (via /api/auth/change-password)
    before they can use any other endpoint."""
    if user.get("force_change_pw"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="กรุณาเปลี่ยนรหัสผ่านก่อนใช้งานระบบ",
        )
    return user


async def require_admin(current_user: dict = Depends(get_current_user)) -> dict:
    if current_user["role"] != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="เฉพาะผู้ดูแลระบบเท่านั้น")
    return current_user


def decode_refresh_token(token: str) -> dict:
    return _decode_token(token, "refresh")
