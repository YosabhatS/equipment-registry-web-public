import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from web.config import settings
from web.database.engine import get_db
from web.database.models import users as users_table
from web.database.queries import hash_password, verify_password
from web.dependencies import get_current_user, require_admin
from web.limiter import limiter, _client_ip
from web.schemas.users import UserCreate, UserOut, UserResetPassword, UserUpdate
from web.services import reset_db_service
from web.services.reset_db_service import ResetDbError

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("", response_model=list[UserOut])
async def list_users(
    page: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    _: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(users_table).order_by(users_table.c.id).limit(limit).offset(page * limit)
    )
    return [dict(r) for r in result.mappings().all()]


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: UserCreate,
    current_admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if body.role not in ("admin", "user"):
        raise HTTPException(400, "role ต้องเป็น admin หรือ user")
    existing = await db.execute(select(users_table).where(users_table.c.username == body.username))
    if existing.fetchone():
        raise HTTPException(400, f"ชื่อผู้ใช้ '{body.username}' มีอยู่แล้ว")
    result = await db.execute(
        users_table.insert().values(
            username=body.username,
            password=hash_password(body.password),
            role=body.role,
            display_name=body.display_name,
            force_change_pw=True,
            is_active=True,
        )
    )
    new_id = result.inserted_primary_key[0]
    row = await db.execute(select(users_table).where(users_table.c.id == new_id))
    try:
        from web.database.queries import write_audit_log
        await write_audit_log(db, current_admin["id"], "create", "user", new_id,
                              detail={"username": body.username, "role": body.role})
    except Exception:
        logger.error("Failed to write audit log for user create", exc_info=True)
    return dict(row.mappings().fetchone())


@router.get("/{user_id}", response_model=UserOut)
async def get_user(
    user_id: int,
    _: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    row = await db.execute(select(users_table).where(users_table.c.id == user_id))
    user = row.mappings().fetchone()
    if user is None:
        raise HTTPException(404, "ไม่พบผู้ใช้")
    return dict(user)


@router.put("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: int,
    body: UserUpdate,
    current_user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if current_user["id"] == user_id:
        raise HTTPException(400, "ไม่สามารถแก้ไขบัญชีของตัวเองได้ที่นี่")

    row = await db.execute(select(users_table).where(users_table.c.id == user_id))
    if row.fetchone() is None:
        raise HTTPException(404, "ไม่พบผู้ใช้")

    updates = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if body.is_active is not None:
        updates["is_active"] = body.is_active
    # Coerce an explicit empty display_name to NULL so the column never holds "".
    if updates.get("display_name") == "":
        updates["display_name"] = None
    if updates:
        await db.execute(users_table.update().where(users_table.c.id == user_id).values(**updates))

    try:
        from web.database.queries import write_audit_log
        await write_audit_log(db, current_user["id"], "update", "user", user_id, detail=updates)
    except Exception:
        logger.error("Failed to write audit log for user update", exc_info=True)
    row = await db.execute(select(users_table).where(users_table.c.id == user_id))
    return dict(row.mappings().fetchone())


@router.post("/{user_id}/reset-password")
@limiter.limit(settings.reset_password_rate_limit)
async def reset_password(
    request: Request,
    user_id: int,
    body: UserResetPassword,
    current_user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if current_user["id"] == user_id:
        raise HTTPException(400, "ใช้ /api/auth/change-password เพื่อเปลี่ยนรหัสผ่านตัวเอง")
    row = await db.execute(select(users_table).where(users_table.c.id == user_id))
    if row.fetchone() is None:
        raise HTTPException(404, "ไม่พบผู้ใช้")
    # Step-up auth: admin must re-prove their own password before rotating
    # someone else's. Mitigates stolen-cookie / over-shoulder scenarios where a
    # short-lived session could otherwise rotate every user's password.
    if not verify_password(current_user["password"], body.current_password):
        try:
            from web.database.queries import write_audit_log
            await write_audit_log(
                db, current_user["id"], "reset_password_fail", "user", user_id,
                detail={"reason": "wrong_admin_pw"},
            )
            await db.commit()
        except Exception:
            logger.error("Failed to write audit log for reset_password_fail", exc_info=True)
        raise HTTPException(401, "รหัสผ่านปัจจุบันของคุณไม่ถูกต้อง")
    from web.services.auth_service import MIN_PASSWORD_LEN
    if len(body.new_password) < MIN_PASSWORD_LEN:
        raise HTTPException(400, f"รหัสผ่านต้องมีอย่างน้อย {MIN_PASSWORD_LEN} ตัวอักษร")
    await db.execute(
        users_table.update().where(users_table.c.id == user_id).values(
            password=hash_password(body.new_password),
            force_change_pw=True,
            pw_version=users_table.c.pw_version + 1,
        )
    )
    try:
        from web.database.queries import write_audit_log
        await write_audit_log(db, current_user["id"], "reset_password", "user", user_id)
    except Exception:
        logger.error("Failed to write audit log for password reset", exc_info=True)
    return {"ok": True}


@router.delete("/{user_id}")
async def delete_user(
    user_id: int,
    current_user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if current_user["id"] == user_id:
        raise HTTPException(400, "ไม่สามารถลบบัญชีของตัวเองได้")
    row = await db.execute(select(users_table).where(users_table.c.id == user_id))
    if row.fetchone() is None:
        raise HTTPException(404, "ไม่พบผู้ใช้")
    await db.execute(users_table.update().where(users_table.c.id == user_id).values(is_active=False))
    try:
        from web.database.queries import write_audit_log
        await write_audit_log(db, current_user["id"], "deactivate", "user", user_id)
    except Exception:
        logger.error("Failed to write audit log for user delete", exc_info=True)
    return {"ok": True}


class ResetDbRequestBody(BaseModel):
    current_password: str = Field(min_length=1)
    reason: str = Field(min_length=10, max_length=500)


class ResetDbExecuteBody(BaseModel):
    token: str = Field(min_length=20)
    confirm_phrase: str
    expected_count: int = Field(ge=0)


def _ua(request: Request) -> str:
    return request.headers.get("user-agent", "")[:255]


@router.post("/admin/reset-database/request", status_code=201)
@limiter.limit(settings.reset_db_request_rate_limit)
async def reset_db_request(
    request: Request,
    body: ResetDbRequestBody,
    current_admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Step 1 of two-step destructive reset. Verifies password, issues a
    one-time token (returned once, hashed in DB), and records an audit row.
    The returned token must be presented to /execute within the TTL window."""
    try:
        return await reset_db_service.request_reset(
            db, current_admin, body.current_password, body.reason,
            client_ip=_client_ip(request),
            user_agent=_ua(request),
        )
    except ResetDbError as e:
        raise HTTPException(e.status_code, e.detail)


@router.post("/admin/reset-database/execute")
@limiter.limit(settings.reset_db_execute_rate_limit)
async def reset_db_execute(
    request: Request,
    body: ResetDbExecuteBody,
    current_admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Step 2 of two-step destructive reset. Snapshots equipment to a .json.gz
    file, then deletes equipment + history atomically."""
    try:
        return await reset_db_service.execute_reset(
            db, current_admin, body.token, body.confirm_phrase, body.expected_count,
            client_ip=_client_ip(request),
            user_agent=_ua(request),
        )
    except ResetDbError as e:
        raise HTTPException(e.status_code, e.detail)
