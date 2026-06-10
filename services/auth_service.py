from sqlalchemy.ext.asyncio import AsyncSession

from web.database import queries as db

MIN_PASSWORD_LEN: int = 6


class AuthError(Exception):
    pass


async def authenticate(session: AsyncSession, username: str, password: str) -> dict | None:
    if not username or not username.strip():
        raise AuthError("กรุณากรอกชื่อผู้ใช้")
    return await db.authenticate(session, username.strip(), password)


def validate_password_change(current: str, new: str, confirm: str) -> None:
    if not current:
        raise AuthError("กรุณากรอกรหัสผ่านปัจจุบัน")
    if len(new) < MIN_PASSWORD_LEN:
        raise AuthError(f"รหัสผ่านใหม่ต้องมีอย่างน้อย {MIN_PASSWORD_LEN} ตัวอักษร")
    if new != confirm:
        raise AuthError("รหัสผ่านใหม่และยืนยันไม่ตรงกัน")


async def change_password(
    session: AsyncSession,
    user: dict,
    current: str,
    new: str,
    confirm: str,
) -> None:
    validate_password_change(current, new, confirm)
    verified = await db.authenticate(session, user["username"], current)
    if verified is None:
        raise AuthError("รหัสผ่านปัจจุบันไม่ถูกต้อง")
    await db.change_password(session, user["id"], new)
    # Audit the self-change here (service layer) so every caller gets the hook
    # automatically — including any future endpoint that bypasses the router.
    import logging
    try:
        await db.write_audit_log(session, user["id"], "change_password")
    except Exception:
        logging.getLogger(__name__).error(
            "Failed to write audit log for change_password", exc_info=True,
        )
