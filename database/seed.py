from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from web.database.queries import hash_password


async def run_seed(db: AsyncSession) -> None:
    """เพาะข้อมูล lookup เริ่มต้นและ default admin — ปลอดภัยที่จะเรียกซ้ำ"""
    acq_methods = [
        "วิธีตกลงราคา",
        "วิธีสอบราคา",
        "วิธีประมูลด้วยระบบอิเล็กทรอนิกส์ (e-auction)",
        "วิธีพิเศษ",
        "วิธีคัดเลือก",
        "e-bidding",
    ]
    for name in acq_methods:
        await db.execute(
            text("INSERT INTO acquisition_method (name) VALUES (:n) ON CONFLICT (name) DO NOTHING"),
            {"n": name},
        )

    for name in ("เงินรายได้", "เงินงบประมาณ"):
        await db.execute(
            text("INSERT INTO fund_type (name) VALUES (:n) ON CONFLICT (name) DO NOTHING"),
            {"n": name},
        )

    for name in ("ใช้งานได้", "ชำรุด", "ชำรุด/ส่งคืน", "จำหน่าย"):
        await db.execute(
            text("INSERT INTO status (name) VALUES (:n) ON CONFLICT (name) DO NOTHING"),
            {"n": name},
        )

    # สร้าง default admin ด้วย bcrypt (ถ้ายังไม่มี)
    # admin ที่สร้างด้วย PBKDF2 จากเวอร์ชันเก่ายังใช้งานได้ผ่าน verify_password
    row = await db.execute(text("SELECT id FROM users WHERE username = 'admin'"))
    if row.fetchone() is None:
        await db.execute(
            text(
                "INSERT INTO users (username, password, force_change_pw, role) "
                "VALUES ('admin', :pw, true, 'admin')"
            ),
            {"pw": hash_password("admin")},
        )

    await db.commit()
