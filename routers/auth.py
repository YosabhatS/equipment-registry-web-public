import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, Cookie, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from web.config import settings
from web.database.engine import get_db
from web.database import queries as db_queries
from web.database.models import users as users_table
from web.dependencies import (
    create_access_token, create_refresh_token,
    decode_refresh_token, get_active_user,
)
from web.limiter import limiter
from web.schemas.auth import ChangePasswordRequest, LoginRequest, UserInfo
from web.services.auth_service import AuthError, change_password

router = APIRouter()
logger = logging.getLogger(__name__)

# samesite="strict" prevents CSRF — cross-site requests never carry the cookie
_COOKIE_OPTS = dict(httponly=True, samesite="strict", secure=settings.secure_cookies)


@router.post("/login")
@limiter.limit(settings.login_rate_limit)
async def login(request: Request, body: LoginRequest, response: Response, db: AsyncSession = Depends(get_db)):
    from web.services.auth_service import authenticate
    try:
        user = await authenticate(db, body.username, body.password)
    except AuthError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    if user is None:
        # Commit the audit row explicitly because we are about to raise
        # HTTPException — get_db()'s rollback would otherwise discard it,
        # and a login_fail entry that never lands defeats the audit trail.
        try:
            await db_queries.write_audit_log(db, None, "login_fail", detail={"username": body.username})
            await db.commit()
        except Exception:
            logger.error("Failed to write audit log for login_fail", exc_info=True)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง")

    if not user["is_active"]:
        try:
            await db_queries.write_audit_log(db, user["id"], "login_fail", detail={"reason": "inactive"})
            await db.commit()
        except Exception:
            logger.error("Failed to write audit log for inactive login", exc_info=True)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="บัญชีถูกระงับการใช้งาน")

    token_data = {"sub": str(user["id"]), "role": user["role"], "pv": user["pw_version"]}
    access_token  = create_access_token(token_data)
    refresh_token = create_refresh_token(token_data)

    response.set_cookie("access_token",  access_token,  max_age=30 * 60,       **_COOKIE_OPTS)
    response.set_cookie("refresh_token", refresh_token, max_age=7 * 24 * 3600, **_COOKIE_OPTS)

    try:
        await db_queries.write_audit_log(db, user["id"], "login")
    except Exception:
        logger.error("Failed to write audit log for login", exc_info=True)

    return UserInfo(
        id=user["id"],
        username=user["username"],
        role=user["role"],
        display_name=user.get("display_name"),
        force_change_pw=bool(user["force_change_pw"]),
    )


@router.post("/logout")
async def logout(
    response: Response,
    access_token: str | None = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
):
    # Best-effort user_id capture so we can audit the session end. A decode
    # failure (expired/invalid token) just leaves user_id NULL — the row
    # still records that *someone* logged out from this client.
    uid: int | None = None
    if access_token:
        import jwt as _jwt
        try:
            payload = _jwt.decode(
                access_token, settings.secret_key, algorithms=["HS256"]
            )
            uid = int(payload.get("sub")) if payload.get("sub") else None
        except Exception:
            uid = None
    response.delete_cookie("access_token",  **_COOKIE_OPTS)
    response.delete_cookie("refresh_token", **_COOKIE_OPTS)
    try:
        await db_queries.write_audit_log(db, uid, "logout")
        await db.commit()
    except Exception:
        logger.error("Failed to write audit log for logout", exc_info=True)
    return {"ok": True}


async def _audit_refresh_fail(db: AsyncSession, uid: int | None, reason: str) -> None:
    """Record a refresh-token rejection and commit explicitly — get_db() would
    otherwise rollback the row with the HTTPException."""
    try:
        await db_queries.write_audit_log(db, uid, "refresh_fail", detail={"reason": reason})
        await db.commit()
    except Exception:
        logger.error("Failed to write audit log for refresh_fail", exc_info=True)


@router.post("/refresh")
async def refresh(
    response: Response,
    refresh_token: str | None = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
):
    if not refresh_token:
        await _audit_refresh_fail(db, None, "missing_cookie")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="ไม่มี refresh token")
    payload = decode_refresh_token(refresh_token)
    try:
        uid = int(payload["sub"])
    except (KeyError, ValueError, TypeError):
        # KeyError catches refresh tokens that decode successfully but omit `sub`
        # (would otherwise propagate as an uncaught 500 and bypass the audit log).
        await _audit_refresh_fail(db, None, "bad_sub")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="token ไม่ถูกต้อง")
    row = await db.execute(select(users_table).where(users_table.c.id == uid))
    user = row.mappings().fetchone()
    if user is None or not user["is_active"]:
        await _audit_refresh_fail(db, uid, "inactive_or_missing")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="บัญชีไม่พร้อมใช้งาน")
    # Reject the refresh if the password has been changed since the refresh
    # token was minted (token's pw_version no longer matches the DB).
    token_pv = payload.get("pv", 0)
    if token_pv != user["pw_version"]:
        await _audit_refresh_fail(db, uid, "pw_version_mismatch")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="เซสชันสิ้นสุดเนื่องจากมีการเปลี่ยนรหัสผ่าน กรุณาเข้าสู่ระบบใหม่",
        )
    # Re-read role from DB so a demotion/promotion takes effect immediately on
    # the next refresh rather than waiting for the token to expire.
    token_data = {"sub": payload["sub"], "role": user["role"], "pv": user["pw_version"]}
    new_access   = create_access_token(token_data)
    new_refresh  = create_refresh_token(token_data)
    response.set_cookie("access_token",  new_access,  max_age=30 * 60,       **_COOKIE_OPTS)
    response.set_cookie("refresh_token", new_refresh, max_age=7 * 24 * 3600, **_COOKIE_OPTS)
    return {"ok": True}


@router.post("/change-password")
@limiter.limit(settings.change_password_rate_limit)
async def change_pw(
    request: Request,
    body: ChangePasswordRequest,
    response: Response,
    current_user: dict = Depends(get_active_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        await change_password(db, current_user, body.current_password, body.new_password, body.confirm_password)
    except AuthError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    # Re-mint cookies with the bumped pw_version so the current session keeps
    # working. Tokens on other devices still carry the old pv and are
    # invalidated on their next request, which is the intended security
    # behaviour of F3.
    row = await db.execute(select(users_table).where(users_table.c.id == current_user["id"]))
    fresh = row.mappings().fetchone()
    token_data = {"sub": str(fresh["id"]), "role": fresh["role"], "pv": fresh["pw_version"]}
    response.set_cookie("access_token",  create_access_token(token_data),  max_age=30 * 60,       **_COOKIE_OPTS)
    response.set_cookie("refresh_token", create_refresh_token(token_data), max_age=7 * 24 * 3600, **_COOKIE_OPTS)
    return {"ok": True}


@router.get("/me", response_model=UserInfo)
async def me(current_user: dict = Depends(get_active_user)):
    return UserInfo(
        id=current_user["id"],
        username=current_user["username"],
        role=current_user["role"],
        display_name=current_user.get("display_name"),
        force_change_pw=bool(current_user["force_change_pw"]),
    )
