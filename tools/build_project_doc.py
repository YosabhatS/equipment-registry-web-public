"""สร้างเอกสารโปรเจกต์ฉบับสมบูรณ์เป็น .docx

รันด้วย venv:
    .\\.venv\\Scripts\\python.exe tools\\build_project_doc.py

output: PROJECT_DOCUMENTATION.docx ที่ root โปรเจกต์
"""

from __future__ import annotations

import os
from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

THAI_FONT = "TH Sarabun New"
MONO_FONT = "Consolas"


# ─── style helpers ────────────────────────────────────────────────────────────

def set_thai_font(run, size: int = 14, bold: bool = False, color: tuple | None = None,
                  font: str = THAI_FONT, italic: bool = False):
    run.font.name = font
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    if color:
        run.font.color.rgb = RGBColor(*color)
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        from docx.oxml import OxmlElement
        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    rFonts.set(qn("w:ascii"), font)
    rFonts.set(qn("w:hAnsi"), font)
    rFonts.set(qn("w:cs"), font)
    rFonts.set(qn("w:eastAsia"), font)


def add_heading(doc, text: str, level: int = 1):
    sizes = {0: 28, 1: 22, 2: 18, 3: 16, 4: 15}
    colors = {0: (15, 60, 110), 1: (15, 60, 110), 2: (30, 90, 150),
              3: (60, 90, 130), 4: (80, 80, 80)}
    p = doc.add_paragraph()
    if level == 0:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(text)
    set_thai_font(r, size=sizes.get(level, 14), bold=True,
                  color=colors.get(level, (0, 0, 0)))
    p.paragraph_format.space_before = Pt(12 if level <= 2 else 6)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.keep_with_next = True
    return p


def add_para(doc, text: str, size: int = 14, bold: bool = False,
             italic: bool = False, indent_cm: float = 0):
    p = doc.add_paragraph()
    if indent_cm:
        p.paragraph_format.left_indent = Cm(indent_cm)
    r = p.add_run(text)
    set_thai_font(r, size=size, bold=bold)
    if italic:
        r.italic = True
    p.paragraph_format.space_after = Pt(4)
    return p


def add_bullets(doc, items: list[str], size: int = 14):
    for item in items:
        p = doc.add_paragraph(style="List Bullet")
        r = p.add_run(item)
        set_thai_font(r, size=size)
        p.paragraph_format.space_after = Pt(2)


def add_numbered(doc, items: list[str], size: int = 14):
    for item in items:
        p = doc.add_paragraph(style="List Number")
        r = p.add_run(item)
        set_thai_font(r, size=size)
        p.paragraph_format.space_after = Pt(2)


def add_code(doc, text: str, size: int = 11):
    # use a single paragraph with a light grey shading
    p = doc.add_paragraph()
    r = p.add_run(text)
    set_thai_font(r, size=size, font=MONO_FONT)
    pPr = p._element.get_or_add_pPr()
    from docx.oxml import OxmlElement
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), "F4F4F4")
    pPr.append(shd)
    p.paragraph_format.left_indent = Cm(0.4)
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(4)


def add_table(doc, headers: list[str], rows: list[list[str]],
              col_widths: list[float] | None = None,
              header_size: int = 13, body_size: int = 12):
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Light Grid Accent 1"

    if col_widths:
        for i, w in enumerate(col_widths):
            for cell in table.columns[i].cells:
                cell.width = Cm(w)

    # header row
    hdr_cells = table.rows[0].cells
    for i, h in enumerate(headers):
        cell = hdr_cells[i]
        cell.paragraphs[0].clear()
        r = cell.paragraphs[0].add_run(h)
        set_thai_font(r, size=header_size, bold=True, color=(255, 255, 255))
        # shading
        from docx.oxml import OxmlElement
        tcPr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), "1F4E79")
        tcPr.append(shd)

    # body rows
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            cell = table.rows[i + 1].cells[j]
            cell.paragraphs[0].clear()
            r = cell.paragraphs[0].add_run(str(val))
            set_thai_font(r, size=body_size)

    # spacing after
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_page_break(doc):
    doc.add_page_break()


# ─── main builder ─────────────────────────────────────────────────────────────

def build():
    doc = Document()

    # default style adjustments
    style = doc.styles["Normal"]
    style.font.name = THAI_FONT
    style.font.size = Pt(14)
    rPr = style.element.get_or_add_rPr()
    from docx.oxml import OxmlElement
    rFonts = OxmlElement("w:rFonts")
    for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
        rFonts.set(qn(f"w:{attr}"), THAI_FONT)
    rPr.append(rFonts)

    sec = doc.sections[0]
    sec.top_margin = Cm(2)
    sec.bottom_margin = Cm(2)
    sec.left_margin = Cm(2.2)
    sec.right_margin = Cm(2.2)

    # ── COVER ────────────────────────────────────────────────────────────────
    for _ in range(4):
        doc.add_paragraph()
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("เอกสารโครงการ"); set_thai_font(r, 26, bold=True, color=(15, 60, 110))
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("ระบบทะเบียนครุภัณฑ์ (Equipment Registry Web)"); set_thai_font(r, 30, bold=True, color=(15, 60, 110))
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("เวอร์ชันเว็บแอปพลิเคชัน (Version 2.0.0)"); set_thai_font(r, 18)

    for _ in range(3):
        doc.add_paragraph()

    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("FastAPI · PostgreSQL · Vue 3 · Docker"); set_thai_font(r, 16, italic=True, color=(80, 80, 80))

    for _ in range(8):
        doc.add_paragraph()

    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("จัดทำเพื่ออธิบายภาพรวม สถาปัตยกรรม การติดตั้ง การตั้งค่า"); set_thai_font(r, 14)
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("และการใช้งานระบบทะเบียนครุภัณฑ์เวอร์ชันเว็บแอปพลิเคชัน"); set_thai_font(r, 14)

    add_page_break(doc)

    # ── สารบัญ (manual) ─────────────────────────────────────────────────────
    add_heading(doc, "สารบัญ", level=1)
    toc_items = [
        "1. บทนำ",
        "2. ภาพรวมระบบและฟีเจอร์",
        "3. เทคโนโลยีที่ใช้และเหตุผลที่เลือก",
        "4. สถาปัตยกรรมและการออกแบบ",
        "5. โครงสร้างไฟล์ของโปรเจกต์",
        "6. ฐานข้อมูลและ Schema",
        "7. API Reference",
        "8. ระบบความปลอดภัย",
        "9. ระบบบันทึกกิจกรรม (Audit Log)",
        "10. ระบบ Reset ฐานข้อมูล (Defense-in-Depth 8 ชั้น)",
        "11. การนำเข้า/ส่งออกข้อมูล Excel",
        "12. Frontend (Vue 3 SPA)",
        "13. การติดตั้งระบบ",
        "14. การตั้งค่า (Environment Variables)",
        "15. คู่มือการใช้งาน",
        "16. การ Deploy บน Server หน่วยงาน",
        "17. การสำรอง/กู้คืนข้อมูล",
        "18. การทดสอบระบบ (Tests)",
        "19. การแก้ปัญหาเบื้องต้น",
        "20. ข้อจำกัดและแนวทางพัฒนาต่อ",
    ]
    for t in toc_items:
        p = doc.add_paragraph()
        r = p.add_run(t); set_thai_font(r, 14)
        p.paragraph_format.space_after = Pt(2)
    add_page_break(doc)

    # ── 1. บทนำ ─────────────────────────────────────────────────────────────
    add_heading(doc, "1. บทนำ", level=1)
    add_heading(doc, "1.1 ที่มาและความสำคัญ", level=2)
    add_para(doc,
        "ระบบทะเบียนครุภัณฑ์เวอร์ชันเว็บแอปพลิเคชัน (Equipment Registry Web) "
        "เป็นระบบที่พัฒนาขึ้นเพื่อใช้ภายในหน่วยงาน สำหรับบริหารจัดการรายการครุภัณฑ์ "
        "ตั้งแต่การบันทึก ค้นหา แก้ไข ลบ ติดตามประวัติการเคลื่อนย้าย ไปจนถึงการ "
        "นำเข้า/ส่งออกข้อมูลในรูปแบบ Excel เพื่อให้สอดคล้องกับกระบวนการทำงานเดิม "
        "ของหน่วยงานที่ยังใช้ไฟล์ตารางคำนวณเป็นแบบบันทึกหลัก")
    add_para(doc,
        "ระบบนี้พัฒนาต่อยอดจากเวอร์ชัน Desktop ที่เคยใช้ฐานข้อมูล SQLite และ "
        "อินเทอร์เฟซเฉพาะเครื่องเดียว ให้กลายเป็นเว็บแอปพลิเคชันที่รองรับ "
        "ผู้ใช้หลายคนพร้อมกัน มีระบบสิทธิ์ผู้ดูแล (admin) แยกจากผู้ใช้ทั่วไป "
        "และเก็บบันทึกการเปลี่ยนแปลงข้อมูลทุกขั้นตอนผ่านระบบ Audit Log "
        "เพื่อให้สามารถตรวจสอบย้อนหลังได้ทั้งหมด")

    add_heading(doc, "1.2 ขอบเขตการใช้งาน", level=2)
    add_para(doc,
        "ระบบถูกออกแบบให้ใช้งานเฉพาะภายในเครือข่ายของหน่วยงานเท่านั้น "
        "(intranet) ไม่ได้มุ่งหวังให้เปิดให้บริการสาธารณะบนอินเทอร์เน็ต "
        "ข้อสันนิษฐานนี้ส่งผลต่อทางเลือกด้านความปลอดภัยและการ deploy โดยตรง "
        "เช่น ไม่บังคับ HTTPS, ไม่ออกแบบเพื่อรับมือกับ DDoS, "
        "ไม่จำเป็นต้อง mitigate Host header attack แบบเข้ม "
        "(แต่ก็ยังเปิดทางเลือกให้ตั้งค่าเพิ่มได้เมื่อจำเป็น)")

    add_heading(doc, "1.3 กลุ่มผู้ใช้เป้าหมาย", level=2)
    add_bullets(doc, [
        "ผู้ดูแลระบบ (Admin) — รับผิดชอบการตั้งค่าเริ่มต้น "
        "การจัดการบัญชีผู้ใช้ การนำเข้าข้อมูล และการกู้คืนข้อมูล",
        "เจ้าหน้าที่ทั่วไป (User) — เข้าใช้งานเพื่อบันทึก แก้ไข ค้นหา "
        "และส่งออกข้อมูลครุภัณฑ์ในความรับผิดชอบ",
        "ผู้ตรวจสอบภายใน — เข้าตรวจสอบประวัติการเปลี่ยนแปลงผ่านระบบ Audit Log",
    ])
    add_page_break(doc)

    # ── 2. ภาพรวมและฟีเจอร์ ──────────────────────────────────────────────────
    add_heading(doc, "2. ภาพรวมระบบและฟีเจอร์", level=1)
    add_heading(doc, "2.1 ลักษณะของระบบ", level=2)
    add_para(doc,
        "ระบบเป็น Single Page Application (SPA) ที่ใช้ Vue 3 โหลดผ่าน CDN "
        "ไม่มีขั้นตอน build/bundle frontend แยกต่างหาก ฝั่ง backend ใช้ "
        "FastAPI (async) เป็น API server เชื่อมต่อ PostgreSQL ผ่าน "
        "SQLAlchemy 2.0 (asyncio mode) + asyncpg")
    add_para(doc,
        "ทุกองค์ประกอบรันใน Docker Container — ผู้ติดตั้งไม่จำเป็นต้อง "
        "ติดตั้ง Python, Node.js หรือ PostgreSQL บนเครื่องโดยตรง "
        "เพียงมี Docker Desktop หรือ Docker Engine + Compose v2 ก็พร้อมใช้งาน")

    add_heading(doc, "2.2 ฟีเจอร์หลัก", level=2)
    add_bullets(doc, [
        "ค้นหา — ค้นหาและกรองครุภัณฑ์แบบทันที (ชื่อ เลขทะเบียน ยี่ห้อ รุ่น) "
        "พร้อม pagination 50 รายการ/หน้า และเรียงลำดับตามคอลัมน์ที่เลือกได้ "
        "ทุกอักขระพิเศษ (%, _) ใน query จะถูก escape เป็น literal เสมอ",
        "เพิ่ม/แก้ไข/ลบ ครุภัณฑ์ — รองรับการป้อนทีละรายการ ป้องกัน registration_no "
        "ซ้ำซ้อนแม้มี race condition ด้วย ON CONFLICT DO NOTHING",
        "นำเข้าข้อมูลจาก Excel — รองรับไฟล์ .xls และ .xlsx 2 รูปแบบ "
        "(Format A: รายการงบประมาณ, Format B: รายการตรวจครุภัณฑ์) "
        "พร้อมหน้า preview 10 แถวก่อนยืนยันนำเข้าจริง (admin เท่านั้น)",
        "ส่งออกข้อมูล — ออกเป็น .xlsx (รูปแบบสวยพร้อมหัวคอลัมน์ภาษาไทย) "
        "หรือ .csv (UTF-8 with BOM เพื่อให้ Excel บน Windows อ่านภาษาไทยได้ถูก) "
        "พร้อม filter ปีงบประมาณ/สถานะ/วิธีได้มา/ประเภทเงิน "
        "และจำกัดจำนวนแถวสูงสุดผ่าน EXPORT_MAX_ROWS",
        "ดูรายละเอียดและประวัติการเคลื่อนย้าย — ทุกครั้งที่เปลี่ยนสถานที่จัดเก็บ "
        "ระบบจะบันทึกแถวใหม่ลง equipment_location_history พร้อม user_id ของ "
        "ผู้แก้ไข และรองรับเหตุการณ์ ‘ลบที่อยู่’ (location_id = NULL)",
        "จัดการผู้ใช้ (admin) — เพิ่ม แก้ไข เปิด/ปิด รีเซ็ตรหัสผ่าน "
        "พร้อม step-up auth (ต้องใส่รหัสผ่านของตัว admin เองทุกครั้งที่จะ "
        "รีเซ็ตรหัสผ่านคนอื่น)",
        "บันทึกกิจกรรม (Audit Log) — เก็บทุก action ที่กระทบความปลอดภัย "
        "ดูประวัติย้อนหลัง พร้อม filter (action, user, ช่วงวันที่) "
        "และสามารถ export เป็น CSV (มี formula-injection escape) หรือ "
        "purge log เก่าได้ (ขั้นต่ำ 30 วัน)",
        "Reset ฐานข้อมูล — เฉพาะ admin เท่านั้น มีกลไกป้องกัน 8 ชั้น "
        "และสร้าง snapshot อัตโนมัติก่อนลบ",
        "ตั้งค่าส่วนตัว — เปลี่ยนรหัสผ่านของบัญชีตัวเอง บังคับเปลี่ยน "
        "ครั้งแรกหลัง deploy (force_change_pw flag)",
    ])
    add_page_break(doc)

    # ── 3. เทคโนโลยี ─────────────────────────────────────────────────────────
    add_heading(doc, "3. เทคโนโลยีที่ใช้และเหตุผลที่เลือก", level=1)
    add_heading(doc, "3.1 ภาพรวม Stack", level=2)
    add_table(doc,
        ["ชั้น", "เทคโนโลยี", "เวอร์ชัน", "บทบาท"],
        [
            ["Web framework", "FastAPI", "0.115.6", "API server (async)"],
            ["ASGI server", "uvicorn[standard]", "0.32.1", "รัน FastAPI app"],
            ["ORM / DB toolkit", "SQLAlchemy 2.0 (async)", "2.0.36", "Data access"],
            ["DB driver", "asyncpg", "0.30.0", "PostgreSQL driver (async)"],
            ["Migrations", "Alembic", "1.14.0", "Schema versioning"],
            ["Validation", "Pydantic (+ email)", "2.10.3", "Request/response schema"],
            ["Config", "pydantic-settings", "2.6.1", "อ่าน .env"],
            ["Auth", "PyJWT", "≥2.8.0", "JSON Web Tokens"],
            ["Password", "bcrypt", "4.3.0", "Password hashing"],
            ["Rate limit", "slowapi", "0.1.9", "Per-IP rate limiting"],
            ["Excel .xlsx", "openpyxl", "3.1.5", "อ่าน/เขียน xlsx"],
            ["Excel .xls", "xlrd", "2.0.2", "อ่าน xls (Excel 97–2003)"],
            ["Frontend", "Vue 3", "(CDN)", "SPA framework"],
            ["CSS", "Tailwind CSS", "(CDN JIT)", "Utility-first styling"],
            ["Database", "PostgreSQL", "15-alpine", "RDBMS"],
            ["Containerization", "Docker + Compose", "v2", "Deployment"],
        ],
        col_widths=[3.5, 4.0, 2.5, 6.0]
    )

    add_heading(doc, "3.2 เหตุผลที่เลือกแต่ละเทคโนโลยี", level=2)
    rationale = [
        ("FastAPI",
         "เพราะรองรับ async/await โดยตรง มี dependency injection ที่สะอาด "
         "auto-generate OpenAPI/Swagger docs และทำงานเข้ากับ Pydantic ได้ดี "
         "เหมาะกับงานที่ต้องเรียก database หลายเรื่องพร้อมกัน เช่น import Excel "
         "หรือ export ข้อมูลจำนวนมาก"),
        ("PostgreSQL (แทน SQLite ของเวอร์ชัน Desktop)",
         "รองรับ concurrent writes ของผู้ใช้หลายคนได้จริง มี ON CONFLICT ที่ใช้แก้ "
         "race condition ของการ insert ซ้ำ และ ILIKE ที่ใช้ค้นหาภาษาไทยแบบ "
         "case-insensitive ได้ทันทีโดยไม่ต้อง collation พิเศษ"),
        ("SQLAlchemy 2.0 (async)",
         "ผสม Core (Table object สำหรับ data access) กับ text() (สำหรับ JOIN "
         "ที่ซับซ้อน) ได้ในไฟล์เดียว มี type safety ของชนิดข้อมูลผ่าน Pydantic "
         "ที่ผูกอยู่ข้างนอก"),
        ("asyncpg",
         "เป็น PostgreSQL driver ที่เร็วที่สุดในกลุ่ม Python เพราะใช้ binary "
         "protocol และไม่ขึ้นกับ libpq มี server_settings สำหรับ "
         "statement_timeout ต่อ connection"),
        ("Pydantic v2 + pydantic-settings",
         "validate input ที่ขอบเขต API ช่วยให้ไม่มี data malformed หลุดเข้า "
         "ระบบภายใน และทำให้ schema เป็น single source of truth ทั้งฝั่ง "
         "request/response และ documentation"),
        ("PyJWT",
         "ย้ายจาก python-jose ที่มี CVE-2022-29217 และไม่ active แล้ว PyJWT "
         "active maintain และมี typing ที่ดีกว่า"),
        ("bcrypt",
         "ใช้ memory-hard hash ที่ทนต่อ brute-force ดีกว่า PBKDF2 ใน "
         "เวอร์ชัน Desktop เดิม รองรับการ migrate รหัสผ่านเก่าอัตโนมัติ "
         "เมื่อ user log-in สำเร็จ"),
        ("slowapi",
         "rate limiter ที่ผสานเข้ากับ FastAPI dependency injection ได้สะดวก "
         "รองรับการเขียน key function เอง (เราใช้ trusted-proxy aware key)"),
        ("Vue 3 (โหลดผ่าน CDN, single-file SPA)",
         "ไม่ต้องตั้ง build toolchain (npm/webpack/vite) ลดความซับซ้อน "
         "การ deploy ระยะยาว — เอกสารโค้ดทั้งหมดอยู่ที่ static/app.js "
         "หน่วยงานเปิดดูได้ทันที"),
        ("Tailwind CSS (CDN JIT)",
         "ทำให้ HTML อ่านสไตล์ออกได้ในที่เดียว ไม่ต้องสลับไฟล์ระหว่าง .html "
         "กับ .css และไม่ต้องมี build step ของ Tailwind"),
        ("Docker + Compose v2",
         "แพ็กทุกอย่าง (Python runtime, Postgres, ฟอนต์ไทย, snapshot dir) ลงใน "
         "container เดียวที่ deploy ได้บน Linux server ทุกตัวที่มี Docker "
         "ผู้ติดตั้งไม่ต้อง install Python/Postgres เอง"),
        ("Alembic",
         "เก็บประวัติการเปลี่ยน schema เป็นไฟล์ migration ทำให้ทุกครั้งที่ "
         "deploy ใหม่ schema ถูก upgrade ให้ตรงโดยอัตโนมัติผ่าน "
         "docker-entrypoint.sh"),
    ]
    for name, why in rationale:
        p = doc.add_paragraph()
        r = p.add_run(name + " — "); set_thai_font(r, 14, bold=True)
        r2 = p.add_run(why); set_thai_font(r2, 14)
        p.paragraph_format.space_after = Pt(4)

    add_page_break(doc)

    # ── 4. สถาปัตยกรรม ──────────────────────────────────────────────────────
    add_heading(doc, "4. สถาปัตยกรรมและการออกแบบ", level=1)
    add_heading(doc, "4.1 ภาพรวมโครงสร้าง", level=2)
    add_para(doc, "ระบบใช้ Layered architecture แบ่งความรับผิดชอบเป็นชั้นชัดเจน:")
    add_code(doc,
        "  Browser (Vue 3 SPA: static/app.js)\n"
        "        │  HTTP (cookies: access_token, refresh_token)\n"
        "        ▼\n"
        "  ┌────────────────────────────────────────────┐\n"
        "  │ FastAPI App (main.py)                      │\n"
        "  │  ├─ Middleware: TrustedHost, CORS,         │\n"
        "  │  │              security headers           │\n"
        "  │  ├─ Rate limiter (slowapi)                 │\n"
        "  │  └─ Routers: auth, equipment, users,       │\n"
        "  │             import_export, lookups,        │\n"
        "  │             locations, audit               │\n"
        "  └────────────────────────────────────────────┘\n"
        "                  │\n"
        "                  ▼\n"
        "  ┌────────────────────────────────────────────┐\n"
        "  │ Service layer (services/)                  │\n"
        "  │  - auth_service: validate + change_password│\n"
        "  │  - equipment_service: save/update/delete   │\n"
        "  │  - reset_db_service: 2-step destructive    │\n"
        "  └────────────────────────────────────────────┘\n"
        "                  │\n"
        "                  ▼\n"
        "  ┌────────────────────────────────────────────┐\n"
        "  │ Data Access Layer (database/queries.py)    │\n"
        "  │  + Models (database/models.py)             │\n"
        "  │  + Engine (database/engine.py)             │\n"
        "  └────────────────────────────────────────────┘\n"
        "                  │\n"
        "                  ▼\n"
        "  PostgreSQL 15 (asyncpg) — Docker volume pgdata"
    )

    add_heading(doc, "4.2 หลักการแบ่งชั้น", level=2)
    add_bullets(doc, [
        "Router — รับ HTTP request, parse/validate ผ่าน Pydantic schema, "
        "เรียก service ที่เกี่ยวข้อง, return response model ทำหน้าที่บางๆ ไม่มี "
        "business logic",
        "Service — รวม business rule และ orchestrate การเรียก data access "
        "หลายตัวภายในการกระทำเดียว เช่น save_equipment ต้อง upsert location "
        "ก่อนแล้วค่อย insert equipment + เขียน location_history",
        "Data Access (queries.py) — แค่ SQL ล้วน ใช้ SQLAlchemy Core "
        "หรือ text() กลุ่ม function เป็น stateless รับ AsyncSession เป็น argument",
        "Models — ประกาศ table schema ด้วย SQLAlchemy Core (ไม่ใช่ ORM "
        "เพราะไม่ต้องการ session.add() กับ object graph ซับซ้อน)",
        "Engine — กำหนด connection pool, statement_timeout, "
        "expire_on_commit=False ให้ session คืน dict ได้หลัง commit",
    ])

    add_heading(doc, "4.3 เส้นทาง Request ทั่วไป", level=2)
    add_para(doc, "ตัวอย่าง: ผู้ใช้กดบันทึกครุภัณฑ์ใหม่ในหน้าเว็บ")
    add_numbered(doc, [
        "Browser ส่ง POST /api/equipment พร้อม cookie access_token "
        "และ JSON body",
        "TrustedHostMiddleware ตรวจ Host header ผ่าน ALLOWED_HOSTS",
        "CORSMiddleware ตรวจ Origin (ถ้าเป็น cross-origin request)",
        "security_headers middleware ใส่ X-Frame-Options, CSP, Referrer-Policy "
        "ลงใน response (ที่จะเกิด)",
        "routers/equipment.py:create() ถูกเรียก dependencies "
        "get_current_user (decode JWT + ตรวจ pw_version + ตรวจ "
        "force_change_pw) ถูก resolve ก่อน",
        "Pydantic แปลง JSON body เป็น EquipmentCreate (ถ้า invalid 422)",
        "เรียก equipment_service.save_equipment() — validate + resolve location "
        "+ insert_equipment_if_new (ON CONFLICT) + เขียน location_history",
        "เขียน audit_log แบบ best-effort ผ่าน write_audit_log()",
        "get_db dependency commit transaction ที่ตัว yield",
        "Response 201 Created กลับไปยัง browser พร้อม Set-Cookie ใหม่ "
        "ถ้ามี",
    ])
    add_page_break(doc)

    # ── 5. โครงสร้างไฟล์ ────────────────────────────────────────────────────
    add_heading(doc, "5. โครงสร้างไฟล์ของโปรเจกต์", level=1)
    add_para(doc,
        "โค้ดทั้งหมดอยู่ที่ root ของ repo (ไม่มี directory web/ แยกข้างนอก) "
        "Dockerfile จะ COPY ทั้ง root ลงเป็น /app/web/ ใน container "
        "เพื่อให้ import path เป็น web.config, web.routers ฯลฯ")

    add_heading(doc, "5.1 ไฟล์ระดับ root", level=2)
    files_root = [
        ("main.py", "Entry point ของ FastAPI ประกาศ middleware (TrustedHost, "
         "CORS, security headers) ลงทะเบียน router ทั้ง 7 กลุ่ม กำหนด "
         "lifespan สำหรับเรียก run_seed ตอน startup และ SPA fallback "
         "(GET ทุก path ที่ไม่ใช่ /api ส่ง index.html)"),
        ("config.py", "ใช้ pydantic-settings โหลด .env validate ค่าสำคัญ "
         "เช่น SECRET_KEY ห้ามเป็น default ถ้า ENVIRONMENT=production "
         "และ log warning ถ้า ALLOW_RESET_DB=true ใน production"),
        ("dependencies.py", "สร้าง JWT (access/refresh), decode + verify "
         "(เช็ค type, exp, pw_version) และ dependency get_active_user, "
         "get_current_user (เพิ่มเช็ค force_change_pw), require_admin"),
        ("limiter.py", "slowapi Limiter พร้อม key function ที่ trusted-proxy "
         "aware — ถ้า peer คือ proxy ที่ระบุใน TRUSTED_PROXIES จะอ่าน "
         "X-Forwarded-For ตัวซ้ายสุด มิฉะนั้น fallback เป็น peer IP จริง"),
        ("Dockerfile", "Base image python:3.12-slim ติดตั้ง fonts-thai-tlwg "
         "(สำหรับ PDF test report) install requirements.txt และ COPY ทั้งหมด "
         "ลง /app/web/ entrypoint คือ docker-entrypoint.sh"),
        ("Dockerfile.test", "Base image mcr.microsoft.com/playwright/python "
         "ที่ ship Chromium มาเรียบร้อย ใช้ build image สำหรับรัน frontend "
         "Playwright tests เท่านั้น ไม่ใช้ใน production"),
        ("docker-compose.yml", "ประกอบ 2 service: db (postgres:15-alpine) "
         "และ web (build จาก Dockerfile) กำหนด healthcheck ของ postgres, "
         "force POSTGRES_PASSWORD ต้องมีใน .env, bind mount ./backups เพื่อ "
         "เก็บ reset-db snapshot ข้ามการ rebuild image"),
        ("docker-compose.test.yml", "Override ที่สลับ Dockerfile.test มา "
         "build web service ใช้คู่กับ docker-compose.yml เพื่อรัน frontend tests"),
        ("docker-entrypoint.sh", "Shell script ที่ run alembic upgrade head ก่อน "
         "แล้วค่อย exec uvicorn รับ port 8000"),
        ("alembic.ini", "Config ของ Alembic ระบุ script_location"),
        ("requirements.txt", "Runtime + test dependency ทั้งหมด ที่ install "
         "ลง production image"),
        ("requirements-test.txt", "Playwright + pytest-playwright สำหรับ "
         "test image แยก (Chromium ใหญ่เกินไป ไม่อยาก ship เข้า prod)"),
        ("pytest.ini", "Config ของ pytest — asyncio_mode=auto, "
         "test paths, marker"),
        (".env.example", "ตัวอย่าง .env สำหรับ dev environment"),
        (".env.production.example", "Production checklist + ตัวแปร env "
         "ที่ใช้ทั้งหมดพร้อมคำอธิบาย"),
        (".dockerignore", "กัน .env, backups/, .git, .venv ฯลฯ ไม่ให้ถูก COPY "
         "เข้า image (ลด attack surface + ลดขนาด image)"),
        (".gitignore", "กัน venv, .env, backups, test reports, .claude"),
        ("README.md", "เอกสารหลักสำหรับนักพัฒนา — quick start, ฟีเจอร์, "
         "โครงสร้าง, การรัน test"),
        ("DEPLOYMENT.md", "คู่มือ deploy บน Linux server หน่วยงาน "
         "(7 ขั้นตอนหลัก + backup + troubleshooting)"),
    ]
    for fn, desc in files_root:
        p = doc.add_paragraph()
        r = p.add_run(fn); set_thai_font(r, 13, bold=True, font=MONO_FONT)
        r2 = p.add_run(" — " + desc); set_thai_font(r2, 13)
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.left_indent = Cm(0.4)

    add_heading(doc, "5.2 routers/ (HTTP API)", level=2)
    routers_files = [
        ("auth.py", "/login, /logout, /refresh, /change-password, /me — "
         "ออก access + refresh JWT cookies (httponly, samesite=strict), "
         "เขียน audit row ก่อน raise เพื่อกัน rollback ของ get_db()"),
        ("equipment.py", "GET / (search + filter), POST / (create), "
         "GET /{id}, PUT /{id}, DELETE /{id} — เรียก equipment_service "
         "เป็นหลัก, audit ทุก mutation"),
        ("users.py", "Admin-only user management + endpoint reset-database "
         "request/execute (mount ใต้ /api/users/admin/...) — มี step-up "
         "auth ตอน reset password ผู้อื่น"),
        ("import_export.py", "/import/preview, /import (admin), /export — "
         "max file size 10MB, blockset extension (.xls/.xlsx/.xlsm), "
         "ใช้ run_in_threadpool สำหรับ parse Excel ที่ sync"),
        ("lookups.py", "/api/lookups รวม 5 ตาราง lookup + ปีงบประมาณ "
         "ใน 1 endpoint ลด round-trip ตอน load หน้าเว็บ"),
        ("locations.py", "POST /api/locations (admin upsert), "
         "GET /api/equipment/{id}/history — ใช้ LEFT JOIN เพราะ "
         "location_id เป็น NULL ได้ (เหตุการณ์ ‘ลบที่อยู่’)"),
        ("audit.py", "Admin-only GET /audit-log (paginate + filter + "
         "date range), POST /audit-log/purge (ขั้นต่ำ 30 วัน), "
         "GET /audit-log/export (CSV with formula-injection escape)"),
    ]
    for fn, desc in routers_files:
        p = doc.add_paragraph()
        r = p.add_run("routers/" + fn); set_thai_font(r, 13, bold=True, font=MONO_FONT)
        r2 = p.add_run(" — " + desc); set_thai_font(r2, 13)
        p.paragraph_format.left_indent = Cm(0.4)
        p.paragraph_format.space_after = Pt(3)

    add_heading(doc, "5.3 services/ (Business logic)", level=2)
    services_files = [
        ("auth_service.py", "validate_password_change, change_password "
         "(verify current pw ใหม่ → bump pw_version → audit)"),
        ("equipment_service.py", "save_equipment, update_equipment, "
         "delete_equipment + การ resolve building → location_id และ "
         "การเขียน location_history ทุกครั้งที่ location เปลี่ยน "
         "(รวมเหตุการณ์ X→None และ None→Y)"),
        ("reset_db_service.py", "request_reset + execute_reset — "
         "เป็น orchestrator ของ defense-in-depth 8 ชั้น "
         "(อธิบายในหัวข้อ 10)"),
    ]
    for fn, desc in services_files:
        p = doc.add_paragraph()
        r = p.add_run("services/" + fn); set_thai_font(r, 13, bold=True, font=MONO_FONT)
        r2 = p.add_run(" — " + desc); set_thai_font(r2, 13)
        p.paragraph_format.left_indent = Cm(0.4)
        p.paragraph_format.space_after = Pt(3)

    add_heading(doc, "5.4 database/ (Data layer)", level=2)
    db_files = [
        ("engine.py", "create_async_engine กับ pool_size=10, max_overflow=5, "
         "pool_recycle=1800 และ statement_timeout ที่ส่งเข้า server_settings "
         "ของ asyncpg + get_db dependency ที่ commit/rollback อัตโนมัติ"),
        ("models.py", "SQLAlchemy Core Table 8 ตัว: acquisition_method, "
         "fund_type, status, location, equipment, equipment_location_history, "
         "users, audit_log, reset_db_requests (+ stub roles/user_roles)"),
        ("queries.py", "function ทั้งหมดที่แตะ DB — auth (hash/verify), "
         "lookup (get + upsert), equipment (search/CRUD/export), "
         "location history, audit (write + search + purge), reset_db "
         "(create_request + lookup_by_token FOR UPDATE + execute + "
         "snapshot dump)"),
        ("seed.py", "เพาะ lookup เริ่มต้น (วิธีได้มา 6 รายการ, ประเภทเงิน 2, "
         "สถานะ 4) และ default admin (admin/admin + force_change_pw=true) "
         "เรียกตอน FastAPI lifespan startup ปลอดภัยที่จะรันซ้ำเพราะ "
         "ใช้ ON CONFLICT DO NOTHING"),
    ]
    for fn, desc in db_files:
        p = doc.add_paragraph()
        r = p.add_run("database/" + fn); set_thai_font(r, 13, bold=True, font=MONO_FONT)
        r2 = p.add_run(" — " + desc); set_thai_font(r2, 13)
        p.paragraph_format.left_indent = Cm(0.4)
        p.paragraph_format.space_after = Pt(3)

    add_heading(doc, "5.5 schemas/ (Pydantic models)", level=2)
    schemas_files = [
        ("_password.py", "PasswordBytes — Annotated[str, AfterValidator] "
         "กัน password ที่เกิน 72 bytes UTF-8 (ภาษาไทย ≈ 24 ตัวอักษร) "
         "เพราะ bcrypt จะ silently truncate เกินจุดนี้"),
        ("auth.py", "LoginRequest, ChangePasswordRequest, UserInfo (response)"),
        ("equipment.py", "EquipmentBase + Create/Update/Detail, EquipmentRow "
         "(search row), SearchResult, LocationHistoryItem"),
        ("users.py", "UserCreate, UserUpdate (role: Literal['admin','user']), "
         "UserResetPassword, UserOut"),
        ("lookup.py", "LookupItem, LocationItem, LookupValues (response รวม 5 ตาราง)"),
        ("audit.py", "AuditLogRow (มี detail dict ที่ parse แล้ว), "
         "AuditSearchResult, AuditPurgeRequest (older_than_days ≥ 30)"),
    ]
    for fn, desc in schemas_files:
        p = doc.add_paragraph()
        r = p.add_run("schemas/" + fn); set_thai_font(r, 13, bold=True, font=MONO_FONT)
        r2 = p.add_run(" — " + desc); set_thai_font(r2, 13)
        p.paragraph_format.left_indent = Cm(0.4)
        p.paragraph_format.space_after = Pt(3)

    add_heading(doc, "5.6 lib/ (External format helpers)", level=2)
    lib_files = [
        ("excel_exporter.py", "export_xlsx_to_buffer (openpyxl) + "
         "export_csv_to_bytes (UTF-8 BOM) — ทั้งคู่มี safe_cell() prefix "
         "ด้วย ' ถ้าค่าขึ้นต้นด้วย =, +, -, @, tab หรือ CR เพื่อกัน "
         "formula injection"),
        ("excel_importer.py", "parse_excel_sync — detect Format A หรือ B "
         "แล้ว parse cell ตามตำแหน่ง, get_preview_rows (10 แถวแรก), "
         "import_records (upsert lookup ครั้งเดียวก่อน loop, "
         "ใช้ savepoint ต่อแถว เพื่อให้ row error ไม่ทำให้ทั้งไฟล์ fail), "
         "sanitize ความยาว string ตาม schema"),
    ]
    for fn, desc in lib_files:
        p = doc.add_paragraph()
        r = p.add_run("lib/" + fn); set_thai_font(r, 13, bold=True, font=MONO_FONT)
        r2 = p.add_run(" — " + desc); set_thai_font(r2, 13)
        p.paragraph_format.left_indent = Cm(0.4)
        p.paragraph_format.space_after = Pt(3)

    add_heading(doc, "5.7 alembic/ (Database migrations)", level=2)
    migrations = [
        ("0001_initial.py", "Schema เริ่มต้น (acquisition_method, fund_type, "
         "status, location, equipment, equipment_location_history, users)"),
        ("0002_audit_log.py", "เพิ่มตาราง audit_log + index"),
        ("0003_add_pw_version.py", "เพิ่ม users.pw_version (เพื่อ revoke JWT "
         "ทันทีเมื่อเปลี่ยนรหัสผ่าน)"),
        ("0004_history_user_and_nullable_location.py", "เพิ่ม "
         "equipment_location_history.user_id และทำให้ location_id nullable "
         "(รองรับเหตุการณ์ ‘ลบที่อยู่’)"),
        ("0005_reset_db_requests.py", "เพิ่มตาราง reset_db_requests "
         "สำหรับ two-step destructive flow"),
    ]
    for fn, desc in migrations:
        p = doc.add_paragraph()
        r = p.add_run("alembic/versions/" + fn); set_thai_font(r, 12, bold=True, font=MONO_FONT)
        r2 = p.add_run(" — " + desc); set_thai_font(r2, 12)
        p.paragraph_format.left_indent = Cm(0.4)
        p.paragraph_format.space_after = Pt(3)

    add_heading(doc, "5.8 static/ + templates/ (Frontend)", level=2)
    front_files = [
        ("templates/index.html", "SPA shell ที่ Jinja2 render — โหลด Vue 3, "
         "Tailwind, และ static/app.js"),
        ("static/app.js", "Vue 3 SPA แบบ single-file (~1700 บรรทัด) ครอบคลุม "
         "หน้า login, search, detail, form (เพิ่ม/แก้ไข), import preview, "
         "export, จัดการผู้ใช้, audit log, reset DB modal 4 ขั้น"),
        ("static/style.css", "global style เพิ่มเติม (toast, modal animation)"),
    ]
    for fn, desc in front_files:
        p = doc.add_paragraph()
        r = p.add_run(fn); set_thai_font(r, 13, bold=True, font=MONO_FONT)
        r2 = p.add_run(" — " + desc); set_thai_font(r2, 13)
        p.paragraph_format.left_indent = Cm(0.4)
        p.paragraph_format.space_after = Pt(3)

    add_heading(doc, "5.9 tests/", level=2)
    tests_files = [
        ("conftest.py", "Auto rewrite DATABASE_URL ให้ลงท้ายด้วย _test "
         "ก่อนรัน + create DB + alembic upgrade head + DSN guard "
         "(ไม่ยอมรันบน prod DB ถ้าไม่มี PYTEST_ALLOW_PROD_DB)"),
        ("test_auth.py", "Login + logout + refresh + change-password + "
         "force_change_pw + token revocation (pw_version)"),
        ("test_equipment.py", "CRUD + search + ILIKE escape + filter + "
         "pagination + location history"),
        ("test_users.py", "Admin user management + step-up auth"),
        ("test_reset_db.py", "Two-step reset-db: 15 tests ครอบคลุม "
         "8 ชั้นป้องกัน + snapshot rollback"),
        ("test_import_export.py", "Excel import/export + admin gating + "
         "savepoint per row + 10MB limit"),
        ("test_security.py", "Security headers, rate limits, CORS, "
         "statement_timeout, X-Forwarded-For spoofing"),
        ("test_audit_endpoint.py", "Audit list + filter + purge + export CSV"),
        ("test_audit_log.py", "Audit content assertions ของทุก security event"),
        ("test_auth_service.py", "validate_password + bcrypt migration จาก pbkdf2"),
        ("test_concurrency.py", "asyncio.gather race condition ของ insert"),
        ("test_migrations.py", "Alembic upgrade/downgrade roundtrip"),
        ("test_conftest_guard.py", "DSN guard ตัวเอง"),
        ("test_real_files.py", "End-to-end กับไฟล์ .xls/.xlsx จริง"),
        ("frontend/test_*.py", "Playwright E2E: login, navigation, CRUD, "
         "audit log, reset-db (รัน Chromium ในไม่ใช่ headless จริง)"),
    ]
    for fn, desc in tests_files:
        p = doc.add_paragraph()
        r = p.add_run("tests/" + fn); set_thai_font(r, 12, bold=True, font=MONO_FONT)
        r2 = p.add_run(" — " + desc); set_thai_font(r2, 12)
        p.paragraph_format.left_indent = Cm(0.4)
        p.paragraph_format.space_after = Pt(2)

    add_heading(doc, "5.10 tools/", level=2)
    tools_files = [
        ("generate_test_report.py", "รวม tests/reports/*.json ทุกไฟล์ "
         "แล้ว build PDF (font Garuda จาก fonts-thai-tlwg) summary หน้าแรก "
         "+ breakdown ต่อ module + fail message"),
        ("migrate_sqlite_to_pg.py", "Script ครั้งเดียวสำหรับนำข้อมูลจาก "
         "SQLite เดิม (เวอร์ชัน Desktop) ขึ้น PostgreSQL"),
        ("test_api.py, test_phase1.py, test_phase2.py, test_coverage_gaps.py",
         "Script ad-hoc สมัย dev — ไม่ได้ใช้แล้ว เก็บไว้เป็น reference"),
        ("build_project_doc.py", "Script สร้างไฟล์เอกสารฉบับนี้"),
    ]
    for fn, desc in tools_files:
        p = doc.add_paragraph()
        r = p.add_run("tools/" + fn); set_thai_font(r, 12, bold=True, font=MONO_FONT)
        r2 = p.add_run(" — " + desc); set_thai_font(r2, 12)
        p.paragraph_format.left_indent = Cm(0.4)
        p.paragraph_format.space_after = Pt(2)

    add_page_break(doc)

    # ── 6. ฐานข้อมูล ────────────────────────────────────────────────────────
    add_heading(doc, "6. ฐานข้อมูลและ Schema", level=1)
    add_heading(doc, "6.1 ภาพรวม", level=2)
    add_para(doc,
        "ใช้ PostgreSQL 15 (Docker image postgres:15-alpine) "
        "ฐานข้อมูลชื่อ equipment_db (override ผ่าน POSTGRES_DB) "
        "ทุก timestamp ใช้ TIMESTAMP WITH TIME ZONE และ default เป็น now() "
        "ทุก foreign key ที่ลบได้ใช้ ON DELETE CASCADE หรือ SET NULL "
        "ตามความหมาย")

    add_heading(doc, "6.2 ตารางทั้งหมด", level=2)
    tables_desc = [
        ("acquisition_method", "วิธีได้มา (lookup) — id, name UNIQUE"),
        ("fund_type", "ประเภทเงิน (lookup) — id, name UNIQUE"),
        ("status", "สถานะครุภัณฑ์ (lookup) — id, name UNIQUE "
         "(seed: ใช้งานได้/ชำรุด/ชำรุดส่งคืน/จำหน่าย)"),
        ("location", "สถานที่จัดเก็บ — id, building UNIQUE, description, "
         "updated_at (auto-update)"),
        ("equipment", "ครุภัณฑ์หลัก — id, registration_no UNIQUE, name, "
         "description, brand, model, country_of_origin, quantity, unit, "
         "unit_price (Numeric 15,2), fiscal_year, acquisition_method_id (FK), "
         "fund_type_id (FK), status_id (FK), current_location_id (FK), "
         "created_at, updated_at + index 4 ตัว"),
        ("equipment_location_history", "ประวัติการเคลื่อนย้าย — id, "
         "equipment_id (FK CASCADE), location_id (FK, NULLABLE), "
         "user_id (FK SET NULL), moved_at (Date), note, created_at"),
        ("users", "ผู้ใช้ระบบ — id, username UNIQUE, password (bcrypt), "
         "force_change_pw, is_active, role (admin/user), display_name, "
         "pw_version (INT, default 0 — bump ทุกครั้งที่เปลี่ยนรหัส "
         "เพื่อ revoke JWT เก่า), created_at, updated_at"),
        ("audit_log", "บันทึกกิจกรรม — id, user_id (FK SET NULL), action, "
         "entity, entity_id, detail_json (TEXT, parse เป็น dict ก่อนส่งออก), "
         "created_at + index บน user_id / (entity, entity_id) / created_at"),
        ("reset_db_requests", "ใบขออนุมัติ reset DB — id, admin_user_id, "
         "token_hash UNIQUE (SHA256), reason, client_ip, user_agent, "
         "requested_at, not_before_at, expires_at, status "
         "(pending/executed/cancelled), executed_at, snapshot_path, "
         "before_count, cancel_reason"),
        ("roles, user_roles", "Stub ของ RBAC ขั้นถัดไป — ยังไม่ใช้งานจริง"),
    ]
    for name, desc in tables_desc:
        p = doc.add_paragraph()
        r = p.add_run(name); set_thai_font(r, 13, bold=True, font=MONO_FONT)
        r2 = p.add_run(" — " + desc); set_thai_font(r2, 13)
        p.paragraph_format.left_indent = Cm(0.4)
        p.paragraph_format.space_after = Pt(3)

    add_heading(doc, "6.3 ความสัมพันธ์ระหว่างตาราง", level=2)
    add_bullets(doc, [
        "equipment.acquisition_method_id → acquisition_method.id",
        "equipment.fund_type_id → fund_type.id",
        "equipment.status_id → status.id",
        "equipment.current_location_id → location.id",
        "equipment_location_history.equipment_id → equipment.id (CASCADE delete)",
        "equipment_location_history.location_id → location.id (nullable)",
        "equipment_location_history.user_id → users.id (SET NULL on delete)",
        "audit_log.user_id → users.id (SET NULL on delete)",
        "reset_db_requests.admin_user_id → users.id (SET NULL on delete)",
    ])

    add_heading(doc, "6.4 Migrations", level=2)
    add_para(doc,
        "ทุกครั้งที่ docker container start, docker-entrypoint.sh จะรัน "
        "alembic upgrade head ก่อน — แปลว่าอัปเดต schema ให้ตรงกับโค้ดเสมอ "
        "โดยอัตโนมัติ ผู้ติดตั้งไม่ต้องรัน migration เอง")
    add_para(doc,
        "การ rollback ทำผ่าน alembic downgrade <revision> "
        "(แต่ระบบไม่มี downgrade UI — ใช้สำหรับนักพัฒนาเท่านั้น)")
    add_page_break(doc)

    # ── 7. API Reference ────────────────────────────────────────────────────
    add_heading(doc, "7. API Reference", level=1)
    add_para(doc,
        "ทุก endpoint ต้องการ cookie access_token (ยกเว้น /login) "
        "Endpoint admin-only จะมี dependency require_admin ระบุไว้ "
        "FastAPI สร้าง OpenAPI doc อัตโนมัติที่ /docs และ /redoc")

    api_groups = [
        ("Auth (/api/auth)", [
            ("POST /login", "no auth", "Login + ออก access_token + refresh_token cookies"),
            ("POST /logout", "auth (best-effort)", "ลบ cookies + audit logout"),
            ("POST /refresh", "refresh cookie", "ออก access token ใหม่ + เช็ค pw_version"),
            ("POST /change-password", "active user", "เปลี่ยนรหัสตัวเอง + bump pw_version"),
            ("GET /me", "active user", "ข้อมูล user ปัจจุบัน"),
        ]),
        ("Equipment (/api/equipment)", [
            ("GET /", "user", "Search + filter + pagination"),
            ("POST /", "user", "เพิ่มครุภัณฑ์ใหม่"),
            ("GET /{id}", "user", "รายละเอียดครุภัณฑ์"),
            ("PUT /{id}", "user", "แก้ไขครุภัณฑ์ (เขียน location_history ถ้าย้าย)"),
            ("DELETE /{id}", "user", "ลบครุภัณฑ์"),
        ]),
        ("Lookups + Locations (/api)", [
            ("GET /lookups", "user", "รวม 5 ตาราง lookup + fiscal_years"),
            ("GET /equipment/{id}/history", "user", "ประวัติการเคลื่อนย้าย"),
            ("POST /locations", "admin", "เพิ่ม/upsert สถานที่"),
        ]),
        ("Import/Export (/api)", [
            ("POST /import/preview", "admin", "Preview 10 แถวจากไฟล์ Excel"),
            ("POST /import", "admin", "นำเข้าจริง + audit"),
            ("GET /export", "user", "ส่งออก xlsx หรือ csv (มี EXPORT_MAX_ROWS)"),
        ]),
        ("Users (/api/users)", [
            ("GET /", "admin", "List + pagination"),
            ("POST /", "admin", "เพิ่ม user (force_change_pw=true เสมอ)"),
            ("GET /{id}", "admin", "รายละเอียด user"),
            ("PUT /{id}", "admin", "แก้ไข role/display_name/is_active"),
            ("POST /{id}/reset-password", "admin + step-up", "รีเซ็ตรหัส user"),
            ("DELETE /{id}", "admin", "ปิดบัญชี (soft delete = is_active=false)"),
            ("POST /admin/reset-database/request", "admin", "ขออนุมัติ reset DB"),
            ("POST /admin/reset-database/execute", "admin", "ลงมือลบ DB"),
        ]),
        ("Audit (/api/admin)", [
            ("GET /audit-log", "admin", "List + filter + date range + paging"),
            ("POST /audit-log/purge", "admin", "ล้าง log เก่า ≥ 30 วัน + confirm"),
            ("GET /audit-log/export", "admin", "Export CSV (Thai, BOM, formula escape)"),
        ]),
    ]
    for group_name, endpoints in api_groups:
        add_heading(doc, group_name, level=3)
        add_table(doc,
            ["Method + Path", "สิทธิ์", "หน้าที่"],
            [list(ep) for ep in endpoints],
            col_widths=[6.0, 3.5, 7.0],
        )
    add_page_break(doc)

    # ── 8. ความปลอดภัย ──────────────────────────────────────────────────────
    add_heading(doc, "8. ระบบความปลอดภัย", level=1)
    add_para(doc,
        "ระบบใช้กลยุทธ์ defense-in-depth — ไม่พึ่งพากลไกใดเพียงตัวเดียว "
        "แต่ซ้อนทับชั้นป้องกันหลายชั้นเพื่อให้ failure ของชั้นใดชั้นหนึ่ง "
        "ไม่ทำให้ระบบทั้งหมดถูก compromise")

    add_heading(doc, "8.1 Authentication", level=2)
    add_bullets(doc, [
        "JWT (HS256) เก็บใน HttpOnly cookie + SameSite=Strict + "
        "Secure (เปิดผ่าน SECURE_COOKIES เมื่อมี HTTPS) — กัน XSS อ่าน token "
        "และกัน CSRF ผ่าน same-site rule",
        "Access token อายุ 30 นาที, refresh token อายุ 7 วัน — "
        "endpoint /refresh ออก access ใหม่โดยตรวจ pw_version อีกครั้ง",
        "Token payload มี sub (user id), role, pv (pw_version), exp, type "
        "(access หรือ refresh) — type ถูกตรวจสอบทุกครั้งเพื่อกัน "
        "refresh-as-access attack",
    ])

    add_heading(doc, "8.2 Password security", level=2)
    add_bullets(doc, [
        "bcrypt 4.3 (auto-gensalt) สำหรับ user ใหม่ทุกราย",
        "รองรับการ migrate รหัสผ่านเก่า (PBKDF2 จาก desktop version) "
        "อัตโนมัติเมื่อ user login สำเร็จ — verify ด้วย format เดิม "
        "แล้วเขียน hash ใหม่เป็น bcrypt ทันที",
        "PasswordBytes validator (schemas/_password.py) reject password "
        "ที่ encode UTF-8 แล้วเกิน 72 bytes — ภาษาไทย ≈ 24 ตัวอักษร — "
        "เพราะ bcrypt จะ silently truncate เกินจุดนี้",
        "ขั้นต่ำ 6 ตัวอักษร (MIN_PASSWORD_LEN ใน auth_service.py)",
        "force_change_pw = true ตอนสร้าง user หรือเมื่อ admin รีเซ็ตรหัส — "
        "user เปลี่ยนรหัสก่อนจึงจะใช้ endpoint อื่นได้ (get_current_user)",
        "pw_version (JWT revocation): ทุกครั้งที่ user เปลี่ยนรหัสผ่าน "
        "หรือ admin รีเซ็ตรหัส ระบบ bump pw_version ใน DB — token ที่ออก "
        "ก่อนหน้าจะถูก reject ทันทีในการเรียกครั้งต่อไป",
        "Step-up auth: admin ที่จะรีเซ็ตรหัสคนอื่น ต้องใส่รหัสผ่านของ "
        "ตัวเองอีกครั้ง (กัน cookie theft / over-shoulder)",
    ])

    add_heading(doc, "8.3 Rate Limiting", level=2)
    add_para(doc,
        "ใช้ slowapi โดยมี key function ที่ trusted-proxy aware "
        "— ถ้า peer คือ IP ที่อยู่ใน TRUSTED_PROXIES จะอ่าน X-Forwarded-For "
        "ตัวซ้ายสุด เพื่อให้ rate limit นับตาม IP จริงของผู้ใช้ปลายทาง "
        "ไม่ใช่ IP ของ reverse proxy")
    add_table(doc, ["Endpoint", "Default limit"], [
        ["POST /login", "5/minute"],
        ["POST /change-password", "10/hour"],
        ["POST /users/{id}/reset-password (admin)", "5/hour"],
        ["POST /import", "10/hour"],
        ["POST /import/preview", "20/hour"],
        ["GET /export", "30/hour"],
        ["POST /reset-database/request", "3/hour"],
        ["POST /reset-database/execute", "2/hour"],
    ], col_widths=[8.0, 4.0])

    add_heading(doc, "8.4 Security headers + CORS", level=2)
    add_bullets(doc, [
        "TrustedHostMiddleware — reject request ที่ Host header ไม่อยู่ใน "
        "ALLOWED_HOSTS (กัน Host header injection)",
        "CORSMiddleware — allow_credentials=True, allow_origins อ่านจาก "
        "ALLOWED_ORIGINS (production ต้องระบุ domain ของ frontend จริง)",
        "X-Frame-Options: DENY + CSP frame-ancestors 'none' — กัน clickjacking",
        "X-Content-Type-Options: nosniff — กัน MIME sniffing",
        "Referrer-Policy: strict-origin-when-cross-origin",
        "Permissions-Policy: geolocation=() camera=() microphone=()",
        "Content-Security-Policy — script-src 'self' + Vue/Tailwind CDN, "
        "'unsafe-eval' จำเป็นเพราะ Vue runtime compiler ใช้ new Function()",
    ])

    add_heading(doc, "8.5 SQL Injection prevention", level=2)
    add_bullets(doc, [
        "ทุก query ใช้ SQLAlchemy Core หรือ text() กับ bound parameters — "
        "ไม่มีการ concat string user input ลงใน SQL",
        "ORDER BY ใช้ allow-list (SORT_COLUMN_MAP + _ALLOWED_ORDER) — "
        "double-gated ก่อนแปลงเป็น raw SQL",
        "ILIKE wildcards (%, _, \\) ถูก escape ก่อนเป็น literal เสมอ + "
        "ใช้ ESCAPE '\\' clause",
        "upsert_lookup ใช้ f-string กับ table_name แต่ตรวจ allow-list ก่อน "
        "(\"acquisition_method\", \"fund_type\", \"status\")",
    ])

    add_heading(doc, "8.6 Input validation", level=2)
    add_bullets(doc, [
        "ทุก request body ผ่าน Pydantic schema ที่ระบุ min/max length, "
        "type, range (เช่น fiscal_year 2400–2700)",
        "Query parameters ใช้ Query(ge=0, gt=0, max_length=N) — clamp "
        "และ reject ค่าผิดที่ FastAPI layer ก่อนถึง business logic",
        "search/audit limit/offset ถูก clamp อีกชั้นใน queries.py "
        "(defense-in-depth)",
    ])

    add_heading(doc, "8.7 Excel/CSV formula injection", level=2)
    add_para(doc,
        "เซลล์ใน Excel/LibreOffice ที่ขึ้นต้นด้วย =, +, -, @, tab หรือ CR "
        "ถูกประมวลผลเป็นสูตร — attacker สามารถใส่ค่าเช่น =cmd|'/c calc'!A1 "
        "ในชื่อครุภัณฑ์เพื่อให้ Excel ของผู้ที่เปิดไฟล์ export รัน command")
    add_para(doc,
        "lib/excel_exporter.py:safe_cell() prefix ค่าด้วย ' "
        "(apostrophe) ทำให้ Excel มองเป็น literal text — ใช้ทั้งใน xlsx "
        "และ csv export รวมถึง audit log export")

    add_heading(doc, "8.8 Statement timeout + connection pool", level=2)
    add_para(doc,
        "PostgreSQL statement_timeout ตั้งผ่าน asyncpg server_settings "
        "(ค่า default 30,000 ms) — query ใดที่ใช้เวลานานกว่านี้ "
        "ถูก abort อัตโนมัติด้วย QueryCanceledError — กัน slow query "
        "ค้าง worker pool")

    add_heading(doc, "8.9 .env + secrets", level=2)
    add_bullets(doc, [
        ".env ถูก list ใน .gitignore — กัน secret leak ผ่าน commit",
        ".dockerignore กัน .env + backups/ + .git ไม่ให้ถูก COPY เข้า image",
        "config.py validate ใน production: SECRET_KEY ห้ามเป็น default "
        "(raise ValueError ที่ startup), DATABASE_URL ห้ามเป็น dev default, "
        "ALLOWED_ORIGINS ห้ามว่าง, ALLOW_RESET_DB ควรเป็น false",
        "docker-compose.yml force POSTGRES_PASSWORD ต้องมีใน .env "
        "ด้วย ${POSTGRES_PASSWORD:?required} — refuse boot ถ้าไม่ตั้ง",
    ])
    add_page_break(doc)

    # ── 9. Audit Log ────────────────────────────────────────────────────────
    add_heading(doc, "9. ระบบบันทึกกิจกรรม (Audit Log)", level=1)
    add_heading(doc, "9.1 Action ที่ระบบบันทึก", level=2)
    actions_table = [
        ["login", "Login สำเร็จ"],
        ["login_fail", "Login ผิด (เก็บ username ที่กรอก)"],
        ["logout", "Logout"],
        ["refresh_fail", "Refresh token ถูก reject (เก็บ reason)"],
        ["change_password", "User เปลี่ยนรหัสผ่านตัวเอง"],
        ["reset_password", "Admin reset รหัสคนอื่นสำเร็จ"],
        ["reset_password_fail", "Admin reset ผิด (step-up fail)"],
        ["create / update / delete (equipment)", "CRUD ครุภัณฑ์"],
        ["import", "Excel import (เก็บชื่อไฟล์, จำนวน imported/skipped)"],
        ["create / update / deactivate (user)", "Admin user management"],
        ["reset_db_request", "ขออนุมัติ reset DB"],
        ["reset_db_execute", "ลงมือ reset DB สำเร็จ"],
        ["reset_db_blocked", "Reset DB ถูก block ในแต่ละชั้นป้องกัน"],
        ["audit_purge", "Admin ล้าง log เก่า"],
    ]
    add_table(doc, ["action", "ความหมาย"], actions_table,
              col_widths=[5.5, 9.0])

    add_heading(doc, "9.2 หลักการเขียน Audit row", level=2)
    add_bullets(doc, [
        "Audit row ถูกเขียนผ่าน write_audit_log() ที่รับ db, user_id (อาจ None), "
        "action, entity, entity_id, detail (dict)",
        "ใน path ปกติ ใช้ try/except แบบ best-effort เพราะ audit failure "
        "ไม่ควรทำให้ business operation ล้ม",
        "ใน security-sensitive failure (login_fail, refresh_fail, "
        "reset_password_fail, reset_db_blocked) จะ commit explicit ก่อน raise — "
        "ป้องกัน get_db() rollback ลบ audit row ที่เป็นหลักฐาน",
        "detail_json เก็บเป็น TEXT (json.dumps ensure_ascii=False) — "
        "router parse กลับเป็น dict ก่อนส่งให้ frontend",
        "ดูได้เฉพาะ admin ผ่าน /api/admin/audit-log",
        "Filter ได้: user_id, action, entity, entity_id, ช่วงวันที่ "
        "(YYYY-MM-DD), order_dir, limit/offset (สูงสุด 200/page)",
        "Export CSV (UTF-8 BOM, formula-injection escape) — capped ที่ "
        "EXPORT_MAX_ROWS",
        "Purge: ขั้นต่ำ 30 วัน, สูงสุด 3650 วัน, ต้องกรอก ‘ยืนยัน’ พอดี — "
        "audit_purge action เองก็ถูกเก็บใน log",
    ])
    add_page_break(doc)

    # ── 10. Reset DB ────────────────────────────────────────────────────────
    add_heading(doc, "10. ระบบ Reset ฐานข้อมูล (Defense-in-Depth 8 ชั้น)", level=1)
    add_para(doc,
        "Reset ฐานข้อมูลเป็น operation ที่ทำลายข้อมูลถาวร — ระบบจึงออกแบบ "
        "เป็น two-step flow ที่มีกลไกป้องกัน 8 ชั้น ทับซ้อนกันก่อนจะลงมือลบจริง")

    add_heading(doc, "10.1 ชั้นป้องกัน 8 ชั้น", level=2)
    layers = [
        ["1", "Kill-switch", "ALLOW_RESET_DB=false ปิด endpoint ทั้งหมด "
         "(503 Service Unavailable) — แนะนำตั้งใน production"],
        ["2", "Role check", "เฉพาะ admin (require_admin dependency)"],
        ["3", "Rate limit", "request 3/hr, execute 2/hr (per-IP)"],
        ["4", "Two-step token", "/request ออก token แบบ urlsafe 32 bytes "
         "(เก็บเฉพาะ SHA256 hash ใน DB) — /execute ต้องส่ง token เดียวกัน"],
        ["5", "Multiple bindings", "re-auth (รหัสผ่านตอน /request) + "
         "วลีตรงพอดี (ลบฐานข้อมูลครุภัณฑ์ทั้งหมด) + "
         "expected_count match + IP/UA binding + admin_id match"],
        ["6", "Time window", "cool-down 10 วินาที (not_before_at) + "
         "token TTL 5 นาที (expires_at)"],
        ["7", "Snapshot ก่อนลบ", "JSON gzip ใน backups/reset_db_<ts>_admin<id>.json.gz "
         "(permissions 0600) — ถ้า snapshot fail ระบบไม่ลบและ cancel request"],
        ["8", "Fail-loud audit", "ทุก request/execute/block commit audit "
         "row ก่อน raise — เก็บ IP, UA, reason, before_count, snapshot_path"],
    ]
    add_table(doc, ["ชั้น", "กลไก", "รายละเอียด"], layers,
              col_widths=[1.5, 3.5, 9.5])

    add_heading(doc, "10.2 ขั้นตอนใช้งานฝั่ง UI", level=2)
    add_numbered(doc, [
        "หน้า ‘ตั้งค่า’ — กดปุ่มสีแดง ‘รีเซ็ตฐานข้อมูล…’ → modal คำเตือน",
        "กด ‘ดำเนินการต่อ’ → form ที่ต้องกรอก 3 ช่อง: วลีตรงพอดี, "
        "เหตุผล (ขั้นต่ำ 10 ตัวอักษร, บันทึก audit), รหัสผ่านปัจจุบัน",
        "กด ‘ขออนุมัติลบ’ → ระบบสร้าง token + แสดงหน้า cooldown 10 วินาที "
        "+ จำนวนรายการที่จะลบ",
        "รอ countdown → กด ‘ลบทันที’ → ระบบ snapshot ทั้งหมด + ลบ + "
        "ส่ง path ของ snapshot กลับ",
    ])

    add_heading(doc, "10.3 พฤติกรรมของแต่ละ guard", level=2)
    add_para(doc,
        "ลำดับการตรวจใน execute_reset() ถูกออกแบบให้ check ที่ราคาถูกอยู่ก่อน "
        "(status → admin_id → not_before → expired → phrase → IP → count) "
        "ทุก guard ที่ fail จะ:")
    add_bullets(doc, [
        "เรียก mark_reset_db_request_cancelled (WHERE status=pending) — "
        "เปลี่ยนสถานะเฉพาะแถวที่ยัง pending เท่านั้น เพื่อไม่ทับ executed "
        "หรือ cancel_reason เดิม",
        "เขียน reset_db_blocked audit row พร้อม cancel_reason "
        "(status_invalid / admin_mismatch / too_early / expired / "
        "wrong_phrase / ip_mismatch / count_mismatch / snapshot_fail)",
        "Commit ก่อน raise HTTPException — กัน rollback ของ get_db() ลบหลักฐาน",
    ])

    add_heading(doc, "10.4 สิ่งที่ลบและไม่ลบ", level=2)
    add_para(doc, "Reset DB จะลบ:")
    add_bullets(doc, [
        "ตาราง equipment ทั้งหมด",
        "ตาราง equipment_location_history ทั้งหมด",
        "audit_log แถวที่ entity = 'equipment' (เพื่อไม่ให้ id ใหม่ที่ "
        "เริ่มจาก 1 inherit ประวัติของเก่า)",
        "Reset sequence equipment_id_seq และ equipment_location_history_id_seq",
    ])
    add_para(doc, "Reset DB ไม่ลบ:")
    add_bullets(doc, [
        "บัญชีผู้ใช้ทั้งหมด",
        "Lookup tables (acquisition_method, fund_type, status, location)",
        "audit_log ของ login/logout/change_password/user/reset_db",
        "reset_db_requests (ประวัติคำขอ reset ยังคงอยู่)",
    ])

    add_heading(doc, "10.5 การกู้คืนจาก snapshot", level=2)
    add_para(doc,
        "Snapshot อยู่ใน backups/reset_db_<timestamp>_admin<id>.json.gz "
        "(host bind-mount จาก docker-compose.yml) อ่านโครงสร้างได้ด้วย:")
    add_code(doc,
        "python -c \"import gzip,json; \\\n"
        "  d = json.load(gzip.open('backups/reset_db_xxx.json.gz')); \\\n"
        "  print('equipment:', len(d['equipment']), \\\n"
        "        'history:', len(d['equipment_location_history']))\"")
    add_para(doc,
        "การ restore จริงต้องเขียน script เอง — ระบบไม่มี UI กู้คืน "
        "เพราะการ restore เกี่ยวข้องกับ sequence + foreign key ที่ "
        "ต้องเตรียมก่อน")
    add_page_break(doc)

    # ── 11. Import/Export ───────────────────────────────────────────────────
    add_heading(doc, "11. การนำเข้า/ส่งออกข้อมูล Excel", level=1)
    add_heading(doc, "11.1 รูปแบบที่รองรับสำหรับ Import", level=2)
    add_para(doc, "Format A — รายการงบประมาณ")
    add_bullets(doc, [
        "ไฟล์มีหัวตาราง ‘เลขทะเบียน’ + ‘ชื่อครุภัณฑ์’",
        "ปีงบประมาณอ่านจาก year-header เช่น ‘B 2568’ ที่อยู่ก่อนกลุ่มแถว",
        "Column mapping: COL_REGNO=4, COL_NAME=1, COL_QTY=5 ฯลฯ (constants ใน "
        "lib/excel_importer.py)",
    ])
    add_para(doc, "Format B — รายการตรวจครุภัณฑ์ (Asset List)")
    add_bullets(doc, [
        "ไฟล์มีแถวที่ขึ้นต้น ‘Asset :’ หรือ ‘Tag Number’",
        "ปีงบประมาณแยกจากเลขทะเบียน เช่น M-00558-24/56 → ปี 2556 "
        "หรือจากวันที่รับ",
        "Column mapping: B_COL_REGNO=1, B_COL_NAME=2, B_COL_DATE=3 ฯลฯ",
    ])
    add_para(doc,
        "ระบบ detect format อัตโนมัติ — lookup ที่ยังไม่มีในระบบ "
        "(วิธีได้มา, ประเภทเงิน, สถานที่) จะถูก upsert ครั้งเดียวก่อน "
        "loop main เพื่อ avoid round-trip ต่อแถว")

    add_heading(doc, "11.2 ข้อจำกัด Import", level=2)
    add_bullets(doc, [
        "ขนาดไฟล์สูงสุด 10 MB (HTTP 413 ถ้าเกิน)",
        "นามสกุลที่รับ: .xls, .xlsx, .xlsm",
        "Rate limit: 10 import/ชั่วโมง (full) + 20 preview/ชั่วโมง",
        "Admin เท่านั้น (require_admin)",
        "แต่ละแถว parse + insert ภายใต้ savepoint — ถ้าแถวใดผิด, savepoint "
        "rollback เฉพาะแถวนั้น แล้ว loop ต่อ",
        "Result คืน {imported, skipped, errors} — admin เห็นในหน้า import "
        "ทันที + audit row บันทึก filename + counts",
    ])

    add_heading(doc, "11.3 Export", level=2)
    add_bullets(doc, [
        "Format: xlsx (default) หรือ csv",
        "xlsx — TH Sarabun New, header สีน้ำเงิน 1F4E79, freeze panes A2, "
        "border ครบ ทุก cell",
        "csv — UTF-8 BOM (utf-8-sig) เพื่อให้ Excel บน Windows อ่าน "
        "ภาษาไทยได้ถูก",
        "filename: ทะเบียนครุภัณฑ์_YYYYMMDD_HHMMSS.{xlsx,csv} ส่งผ่าน "
        "Content-Disposition แบบ RFC 5987 (UTF-8 percent-encoded)",
        "Filter: q (search text), fiscal_year, status_id, acquisition_method_id, "
        "fund_type_id — ตรงกับ query บนหน้า search",
        "Capped ที่ EXPORT_MAX_ROWS (default 50,000) — count ก่อน export, "
        "ถ้าเกินจะ return 413 พร้อมข้อความให้กรองให้แคบลง",
        "safe_cell() prefix ' กัน formula injection ทั้ง xlsx และ csv",
    ])
    add_page_break(doc)

    # ── 12. Frontend ────────────────────────────────────────────────────────
    add_heading(doc, "12. Frontend (Vue 3 SPA)", level=1)
    add_para(doc,
        "Frontend ทั้งหมดอยู่ที่ static/app.js (~1,700 บรรทัด) — เป็น Vue 3 "
        "single-file ที่ใช้ Composition API ภายใต้ <script setup>-style "
        "(แต่เขียนใน plain JS ไม่ผ่าน build) โหลด Vue และ Tailwind จาก CDN")
    add_heading(doc, "12.1 หน้าหลัก", level=2)
    add_bullets(doc, [
        "LoginPage — ฟอร์ม login + redirect ไปยัง ChangePasswordPage "
        "ถ้า force_change_pw=true",
        "SearchPage — ตารางครุภัณฑ์ + search box + filter dropdowns + "
        "pagination + sort column",
        "EquipmentForm — เพิ่ม/แก้ไขครุภัณฑ์ (modal)",
        "EquipmentDetail — รายละเอียด + ประวัติการเคลื่อนย้าย",
        "ImportPage — upload + preview 10 แถว + confirm import",
        "ExportPage — เลือก filter + format (xlsx/csv) + count preview",
        "UsersPage — admin จัดการผู้ใช้",
        "AuditLogPage — admin filter audit + export CSV",
        "SettingsPage — เปลี่ยนรหัสตัวเอง + reset DB (admin)",
    ])
    add_heading(doc, "12.2 ความปลอดภัยฝั่ง client", level=2)
    add_bullets(doc, [
        "ไม่มีการเก็บ JWT ใน localStorage — token อยู่ใน HttpOnly cookie "
        "JS ไม่สามารถอ่านได้",
        "ไม่ใช้ v-html / innerHTML กับ user input — Vue auto-escape "
        "ทุก {{ binding }}",
        "ทุก fetch ใช้ credentials: 'include' เพื่อแนบ cookie ไปด้วย",
        "Function api() ตรวจ status 401 อัตโนมัติ — ถ้าหมดอายุจะลอง "
        "/refresh ก่อน, ถ้ายัง 401 จะ redirect ไป login",
        "ใช้ same-origin fetch ทั้งหมด (frontend และ backend อยู่ที่ "
        "origin เดียวกัน — CORS ไม่เปิด credentials cross-site)",
    ])
    add_page_break(doc)

    # ── 13. การติดตั้ง ──────────────────────────────────────────────────────
    add_heading(doc, "13. การติดตั้งระบบ", level=1)
    add_heading(doc, "13.1 ความต้องการของระบบ", level=2)
    add_table(doc, ["รายการ", "เวอร์ชัน"], [
        ["Docker Desktop", "4.0 หรือใหม่กว่า"],
        ["Docker Compose", "v2 (รวมอยู่ใน Docker Desktop แล้ว)"],
    ], col_widths=[5.0, 7.0])
    add_para(doc, "ไม่ต้องติดตั้ง Python, Node.js, PostgreSQL หรือเครื่องมืออื่น — "
                  "ทุกอย่างรันใน container")

    add_heading(doc, "13.2 ขั้นตอนสำหรับ development", level=2)
    add_numbered(doc, [
        "Clone โปรเจกต์: git clone https://github.com/YosabhatS/equipment-registry-web.git",
        "เข้าไปยัง directory: cd equipment-registry-web",
        "สร้างไฟล์ .env ตามตัวอย่างใน .env.example (อย่างน้อย POSTGRES_USER, "
        "POSTGRES_PASSWORD, POSTGRES_DB)",
        "รัน: docker compose up -d",
        "เปิดเบราว์เซอร์ที่ http://localhost:8000",
        "Login ด้วย admin / admin → ระบบจะบังคับเปลี่ยนรหัสทันที",
    ])

    add_heading(doc, "13.3 คำสั่งที่ใช้บ่อย", level=2)
    add_code(doc,
        "# เริ่ม services\n"
        "docker compose up -d\n\n"
        "# หยุด services\n"
        "docker compose down\n\n"
        "# ดู log แบบ real-time\n"
        "docker compose logs web -f\n\n"
        "# rebuild image หลังแก้โค้ด\n"
        "docker compose build web\n"
        "docker compose up -d\n\n"
        "# ดูสถานะ\n"
        "docker compose ps\n\n"
        "# restart เฉพาะ web\n"
        "docker compose restart web")
    add_page_break(doc)

    # ── 14. ตั้งค่า env ─────────────────────────────────────────────────────
    add_heading(doc, "14. การตั้งค่า (Environment Variables)", level=1)
    add_para(doc, "ตัวแปรทั้งหมดที่ระบบรองรับ — ตั้งใน .env ที่ root ของโปรเจกต์")

    add_heading(doc, "14.1 ฐานข้อมูล", level=2)
    add_table(doc, ["ตัวแปร", "Default", "หมายเหตุ"], [
        ["DATABASE_URL",
         "postgresql+asyncpg://postgres:postgres@localhost:5432/equipment_db",
         "compose สร้างให้อัตโนมัติจาก POSTGRES_*"],
        ["POSTGRES_USER", "postgres", "container Postgres user"],
        ["POSTGRES_PASSWORD", "required",
         "compose refuse boot ถ้าไม่ตั้ง — กัน deploy ด้วย default"],
        ["POSTGRES_DB", "equipment_db", "container database name"],
        ["STATEMENT_TIMEOUT_MS", "30000", "PostgreSQL statement_timeout"],
    ], col_widths=[5.0, 4.5, 5.5])

    add_heading(doc, "14.2 ความปลอดภัย", level=2)
    add_table(doc, ["ตัวแปร", "Default", "หมายเหตุ"], [
        ["SECRET_KEY", "dev-secret-key-change-in-production",
         "ห้ามใช้ default ใน production"],
        ["ENVIRONMENT", "development",
         "ตั้ง production เพื่อ enforce validation"],
        ["SECURE_COOKIES", "false", "true เมื่อมี HTTPS"],
        ["ALLOWED_ORIGINS", "[]",
         "JSON list — frontend domain (CORS)"],
        ["ALLOWED_HOSTS", "['*']",
         "JSON list — Host header (production pin)"],
        ["TRUSTED_PROXIES", "[]",
         "IP ของ reverse proxy ที่ได้รับอนุญาตใช้ X-Forwarded-For"],
    ], col_widths=[5.0, 4.0, 6.0])

    add_heading(doc, "14.3 Rate limits", level=2)
    add_table(doc, ["ตัวแปร", "Default"], [
        ["LOGIN_RATE_LIMIT", "5/minute"],
        ["CHANGE_PASSWORD_RATE_LIMIT", "10/hour"],
        ["RESET_PASSWORD_RATE_LIMIT", "5/hour"],
        ["IMPORT_RATE_LIMIT", "10/hour"],
        ["IMPORT_PREVIEW_RATE_LIMIT", "20/hour"],
        ["EXPORT_RATE_LIMIT", "30/hour"],
        ["RESET_DB_REQUEST_RATE_LIMIT", "3/hour"],
        ["RESET_DB_EXECUTE_RATE_LIMIT", "2/hour"],
    ], col_widths=[7.0, 4.0])

    add_heading(doc, "14.4 Export และ Reset-DB", level=2)
    add_table(doc, ["ตัวแปร", "Default", "หมายเหตุ"], [
        ["EXPORT_MAX_ROWS", "50000", "Cap ของ export"],
        ["ALLOW_RESET_DB", "true",
         "Production แนะนำ false"],
        ["RESET_DB_TOKEN_TTL_SECONDS", "300", "อายุ token 5 นาที"],
        ["RESET_DB_COOLDOWN_SECONDS", "10", "Wait ก่อน execute"],
        ["RESET_DB_BACKUP_DIR", "/app/backups",
         "Bind-mount จาก ./backups"],
        ["RESET_DB_REQUIRED_PHRASE", "ลบฐานข้อมูลครุภัณฑ์ทั้งหมด",
         "วลียืนยัน"],
        ["RESET_DB_BIND_IP", "true",
         "Execute ต้องมาจาก IP เดียวกับ request"],
    ], col_widths=[5.5, 4.0, 5.5])
    add_page_break(doc)

    # ── 15. คู่มือใช้งาน ────────────────────────────────────────────────────
    add_heading(doc, "15. คู่มือการใช้งาน", level=1)

    add_heading(doc, "15.1 เข้าสู่ระบบครั้งแรก", level=2)
    add_numbered(doc, [
        "เปิดเบราว์เซอร์ไปที่ http://<ip-server>:8000",
        "Login ด้วย admin / admin",
        "ระบบบังคับเปลี่ยนรหัสทันที — กรอกรหัสใหม่อย่างน้อย 6 ตัวอักษร "
        "(แนะนำ ≥ 12 ตัว ผสมตัวเลข+ตัวอักษร)",
        "หลังเปลี่ยนรหัสสำเร็จ ระบบจะออก token ใหม่ที่มี pw_version=1 "
        "อัตโนมัติ",
    ])

    add_heading(doc, "15.2 สร้าง user ใหม่ (admin)", level=2)
    add_numbered(doc, [
        "ไปที่เมนู ‘จัดการผู้ใช้’ (ใช้เฉพาะ admin)",
        "กด ‘เพิ่มผู้ใช้’ → กรอก username, password ชั่วคราว, role, ชื่อแสดง",
        "User ใหม่จะมี force_change_pw=true — ต้องเปลี่ยนรหัสก่อนใช้งานจริง",
    ])

    add_heading(doc, "15.3 ค้นหาและกรองครุภัณฑ์", level=2)
    add_bullets(doc, [
        "พิมพ์คำในช่อง search — ค้นหาจาก registration_no, name, brand, model "
        "พร้อมกัน (ILIKE)",
        "อักขระ % และ _ ใน query ถูก escape เป็น literal (พิมพ์ ‘50%’ "
        "หามาตรฐาน 50% ไม่ใช่ ‘ขึ้นต้นด้วย 50’)",
        "Filter dropdown: ปีงบประมาณ, สถานะ, วิธีได้มา, ประเภทเงิน, สถานที่",
        "Sort: กดหัวคอลัมน์เพื่อสลับ ASC/DESC",
        "Pagination: 50 รายการ/หน้า — หน้าสุดท้าย clamp ที่ total_pages-1",
    ])

    add_heading(doc, "15.4 นำเข้าจาก Excel", level=2)
    add_numbered(doc, [
        "เมนู ‘นำเข้าข้อมูล’ — เลือกไฟล์ .xls หรือ .xlsx",
        "ระบบ preview 10 แถวแรกพร้อมตรวจรูปแบบ",
        "ถ้าถูกต้อง กด ‘นำเข้าทั้งหมด’ — ระบบ parse + insert + รายงาน "
        "{imported, skipped, errors}",
        "ครุภัณฑ์ที่ registration_no ซ้ำกับของเดิมจะถูก skip ไม่ทับเดิม",
    ])

    add_heading(doc, "15.5 ส่งออกเป็น Excel/CSV", level=2)
    add_numbered(doc, [
        "เมนู ‘ส่งออกข้อมูล’ — เลือก filter ที่ต้องการ",
        "กดดูจำนวนแถวที่จะ export ก่อน (count preview)",
        "เลือก format: Excel (.xlsx) หรือ CSV",
        "ไฟล์ดาวน์โหลดอัตโนมัติ ชื่อไฟล์เป็นภาษาไทย",
    ])

    add_heading(doc, "15.6 ดูประวัติการเคลื่อนย้าย", level=2)
    add_para(doc,
        "ในหน้า EquipmentDetail จะมีตาราง ‘ประวัติการย้าย’ — แสดง location_id, "
        "ชื่ออาคาร, วันที่ย้าย, user ที่ย้าย, note (เช่น ‘ลบที่อยู่’ "
        "ถ้า location ถูกตั้งเป็น null)")

    add_heading(doc, "15.7 ดู Audit Log (admin)", level=2)
    add_para(doc,
        "เมนู ‘บันทึกกิจกรรม’ — เลือก action, user, ช่วงวันที่ → กด ‘ค้นหา’ "
        "→ ดูรายการ + คลิกที่ detail เพื่อดู JSON เต็ม → "
        "Export CSV ได้ตามต้องการ")
    add_page_break(doc)

    # ── 16. Deploy บน server ────────────────────────────────────────────────
    add_heading(doc, "16. การ Deploy บน Server หน่วยงาน", level=1)
    add_para(doc, "Server ที่แนะนำ: Ubuntu 22.04 หรือ Debian 12 ขึ้นไป "
                  "RAM 2GB, Disk 20GB, network ภายในเครือข่ายหน่วยงาน")

    add_heading(doc, "16.1 ขั้นตอนสรุป (7 ขั้น)", level=2)
    add_numbered(doc, [
        "ติดตั้ง Docker บน server: curl -fsSL https://get.docker.com | sh "
        "→ sudo usermod -aG docker $USER → newgrp docker",
        "นำโค้ดขึ้น server: git clone หรือ scp -r",
        "สร้าง SECRET_KEY: python3 -c \"import secrets; print(secrets.token_hex(32))\"",
        "สร้างไฟล์ .env ตามตัวอย่างใน .env.production.example "
        "(SECRET_KEY, ENVIRONMENT=production, ALLOWED_HOSTS=['ชื่อ-server'], "
        "ALLOW_RESET_DB=false, POSTGRES_PASSWORD=…)",
        "Build + start: docker compose build web && docker compose up -d",
        "เปิด port: sudo ufw allow 8000/tcp && sudo ufw enable",
        "Lockdown admin/admin — เปลี่ยนรหัสทันทีหลัง deploy "
        "(force_change_pw บังคับอยู่แล้วแต่ใครเข้าเว็บก่อนเป็น admin ได้)",
    ])

    add_heading(doc, "16.2 Production checklist", level=2)
    add_bullets(doc, [
        "SECRET_KEY เป็น random 32-byte hex (ไม่ใช่ default)",
        "DATABASE_URL ชี้ไป production PostgreSQL",
        "ENVIRONMENT=production",
        "SECURE_COOKIES=true (ถ้ามี HTTPS) — บน intranet HTTP false ได้",
        "ALLOWED_HOSTS pin เป็น hostname/IP ของ server (ไม่ใช้ ['*'])",
        "TRUSTED_PROXIES ระบุ IP nginx/proxy (ถ้ามี)",
        ".env อยู่ใน .gitignore (ระบบใส่ให้แล้ว)",
        "ALLOW_RESET_DB=false — เปิดเฉพาะตอนต้องการลบจริง แล้วปิดทันที",
        "Backup ฐานข้อมูลก่อนทุกครั้งที่อัปเดต (alembic อาจรัน migration ใหม่)",
        "Port 8000 เปิดเฉพาะใน internal network",
        "Default admin password admin/admin ถูกเปลี่ยนแล้ว",
    ])

    add_heading(doc, "16.3 การอัปเดตระบบ", level=2)
    add_code(doc,
        "cd equipment-registry-web\n"
        "# 1) backup ก่อน (สำคัญ — alembic อาจรัน migration ใหม่)\n"
        "docker compose exec db pg_dump -U postgres equipment_db \\\n"
        "  > backup_$(date +%Y%m%d_%H%M%S).sql\n\n"
        "# 2) pull + rebuild + restart\n"
        "git pull\n"
        "docker compose build web\n"
        "docker compose up -d")
    add_para(doc, "Container ใหม่จะรัน alembic upgrade head อัตโนมัติ — "
                  "schema sync ทันที ข้อมูลเดิมยังครบ")
    add_page_break(doc)

    # ── 17. Backup ──────────────────────────────────────────────────────────
    add_heading(doc, "17. การสำรอง/กู้คืนข้อมูล", level=1)
    add_heading(doc, "17.1 Backup ฐานข้อมูล", level=2)
    add_code(doc,
        "docker compose exec db pg_dump -U postgres equipment_db \\\n"
        "  > backup_$(date +%Y%m%d_%H%M%S).sql")

    add_heading(doc, "17.2 Restore", level=2)
    add_code(doc,
        "# หยุด web ก่อน restore\n"
        "docker compose stop web\n\n"
        "# Restore\n"
        "docker compose exec -T db psql -U postgres equipment_db \\\n"
        "  < backup_YYYYMMDD_HHMMSS.sql\n\n"
        "# Start web กลับมา\n"
        "docker compose start web")

    add_heading(doc, "17.3 Backup อัตโนมัติด้วย cron", level=2)
    add_code(doc,
        "# crontab -e — backup ทุกตี 2 เก็บไว้ 30 วัน\n"
        "0 2 * * * cd /home/user/equipment-registry-web && \\\n"
        "  docker compose exec -T db pg_dump -U postgres equipment_db \\\n"
        "  > /home/user/backups/backup_$(date +\\%Y\\%m\\%d).sql && \\\n"
        "  find /home/user/backups -name 'backup_*.sql' -mtime +30 -delete")

    add_heading(doc, "17.4 Reset-DB snapshot", level=2)
    add_para(doc,
        "ทุกครั้งที่ admin ใช้ Reset DB ระบบสร้าง snapshot อัตโนมัติใน "
        "./backups/reset_db_<timestamp>_admin<id>.json.gz "
        "(permissions 0600) — เก็บไว้เป็นหลักฐานและ reference data")
    add_para(doc, "แนะนำ rotate ทุก 90 วัน:")
    add_code(doc, "find backups/ -name 'reset_db_*.json.gz' -mtime +90 -delete")
    add_page_break(doc)

    # ── 18. Tests ───────────────────────────────────────────────────────────
    add_heading(doc, "18. การทดสอบระบบ (Tests)", level=1)
    add_heading(doc, "18.1 สรุปจำนวน Tests", level=2)
    add_para(doc,
        "ระบบมี test suite ประมาณ 234 tests แบ่งเป็น 2 ส่วน:")
    add_bullets(doc, [
        "Backend (~221 tests, pytest + httpx ASGI client) — auth, CRUD, "
        "import/export, security, audit, concurrency, migrations, reset-db",
        "Frontend (~13 tests, Playwright Chromium) — E2E ของ login, "
        "search, CRUD, audit log, reset-db modal",
    ])

    add_heading(doc, "18.2 การแยก Test DB", level=2)
    add_para(doc,
        "tests/conftest.py จะ rewrite DATABASE_URL ให้ลงท้ายด้วย _test "
        "อัตโนมัติ ก่อน create DB + alembic upgrade head — "
        "ป้องกันการเขียนทับ production DB และทำให้รัน test ซ้ำได้สะอาด")
    add_para(doc,
        "test_conftest_guard.py ยืนยันว่า fixture นี้ทำงานจริง — "
        "ถ้า DSN ที่ใช้รัน test ไม่ลงท้ายด้วย _test และไม่มี "
        "PYTEST_ALLOW_PROD_DB จะ refuse run")

    add_heading(doc, "18.3 รัน Backend tests", level=2)
    add_code(doc,
        "docker compose build web\n"
        "docker compose run --rm --entrypoint \"\" web \\\n"
        "  sh -c \"cd /app/web && python -m pytest tests/ -q \\\n"
        "         --ignore=tests/frontend\"")

    add_heading(doc, "18.4 รัน Frontend (Playwright)", level=2)
    add_code(doc,
        "docker compose -f docker-compose.yml -f docker-compose.test.yml \\\n"
        "  build web\n"
        "docker compose -f docker-compose.yml -f docker-compose.test.yml \\\n"
        "  run --rm --entrypoint \"\" web \\\n"
        "  sh -c \"cd /app/web && python -m pytest tests/frontend/ -q\"")

    add_heading(doc, "18.5 สร้าง PDF Test Report", level=2)
    add_para(doc,
        "tools/generate_test_report.py รวม tests/reports/*.json ทุกไฟล์ "
        "เป็น PDF (font ภาษาไทย Garuda ติดตั้งใน image แล้ว) — "
        "หน้าแรกเป็น summary + module breakdown, หน้าถัดไปแยกตาม module")
    add_para(doc, "ขั้นตอน (3 step เพราะ pytest-asyncio ของ backend ขัด "
                  "กับ uvicorn-in-thread fixture ของ Playwright ถ้ารัน "
                  "ใน invocation เดียวกัน):")
    add_numbered(doc, [
        "Run backend → produce tests/reports/unit.json",
        "Run frontend → produce tests/reports/frontend.json",
        "Run generator → produce TEST_REPORT.pdf (bind-mount "
        "tests/reports เข้า container เพื่อให้ generator เห็นทั้ง 2 JSON)",
    ])
    add_page_break(doc)

    # ── 19. แก้ปัญหา ────────────────────────────────────────────────────────
    add_heading(doc, "19. การแก้ปัญหาเบื้องต้น", level=1)
    add_heading(doc, "19.1 เข้าหน้าเว็บไม่ได้", level=2)
    add_code(doc,
        "docker compose ps                        # ตรวจ service ทำงานอยู่หรือไม่\n"
        "docker compose logs web --tail=50        # ดู error log\n"
        "sudo ss -tlnp | grep 8000                # ตรวจ port")

    add_heading(doc, "19.2 ฐานข้อมูลไม่ ready", level=2)
    add_code(doc, "docker compose restart web")

    add_heading(doc, "19.3 POSTGRES_PASSWORD env required", level=2)
    add_para(doc, "docker-compose.yml จงใจ refuse boot ถ้าไม่ตั้ง — "
                  "กัน deploy ด้วย default credentials")
    add_code(doc,
        "grep '^POSTGRES_PASSWORD=' .env           # ตรวจมีหรือยัง\n"
        "# ถ้าไม่มี เพิ่มลงไป:\n"
        "echo \"POSTGRES_USER=postgres\" >> .env\n"
        "echo \"POSTGRES_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')\" >> .env\n"
        "echo \"POSTGRES_DB=equipment_db\" >> .env\n"
        "docker compose up -d")

    add_heading(doc, "19.4 หลัง server reboot ไม่ start", level=2)
    add_code(doc,
        "sudo systemctl enable docker\n"
        "sudo systemctl start docker")
    add_para(doc, "ระบบตั้ง restart: unless-stopped — เมื่อ Docker daemon "
                  "start, container จะ start ตามอัตโนมัติ")

    add_heading(doc, "19.5 Disk เต็ม", level=2)
    add_code(doc,
        "docker image prune -f         # ลบ image เก่าที่ไม่ใช้\n"
        "docker system df              # ดูการใช้เนื้อที่")
    add_page_break(doc)

    # ── 20. ข้อจำกัด ────────────────────────────────────────────────────────
    add_heading(doc, "20. ข้อจำกัดและแนวทางพัฒนาต่อ", level=1)
    add_heading(doc, "20.1 ขอบเขตปัจจุบัน", level=2)
    add_bullets(doc, [
        "ใช้งานภายใน intranet หน่วยงานเดียวเท่านั้น (ตามที่ระบุในขอบเขต)",
        "ไม่มีระบบ HTTPS ในตัว — ถ้าต้องการ HTTPS ให้ใช้ reverse proxy "
        "เช่น nginx + Let’s Encrypt ภายนอก",
        "ไม่มีระบบ RBAC ละเอียด — role มีแค่ admin/user (ตาราง roles/user_roles "
        "เป็น stub สำหรับขยายภายหลัง)",
        "ไม่มี UI กู้คืนข้อมูลจาก reset-db snapshot — ต้องเขียน script เอง",
        "ไม่รองรับการ import ที่มี attachment (รูปภาพครุภัณฑ์) — "
        "schema เก็บแค่ text",
    ])

    add_heading(doc, "20.2 แนวทางพัฒนาต่อ (Future work)", level=2)
    add_bullets(doc, [
        "เพิ่มรูปภาพครุภัณฑ์ (file upload + Object Storage)",
        "RBAC จริง (per-permission, ผูกกับ user_roles)",
        "Notification — แจ้งเตือนเมื่อมี import/reset/delete สำคัญ "
        "ผ่าน email หรือ LINE Notify",
        "UI สำหรับ restore จาก snapshot",
        "Report dashboard (จำนวนครุภัณฑ์/สถานะ/อายุการใช้งาน)",
        "Mobile-friendly view + barcode/QR scan",
        "Multi-department mode (ถ้าจะขยายไปหลายหน่วยงาน) — เพิ่ม "
        "tenant_id และแยก scope ของ search",
    ])

    add_heading(doc, "20.3 สรุปสถานะปัจจุบัน", level=2)
    add_para(doc,
        "ระบบผ่านการ review รวม 11 รอบ มี test suite 234 tests ที่ pass "
        "ทั้งหมด ครอบคลุม auth, CRUD, import/export, security, audit, "
        "concurrency, migrations และ reset-db flow ครบทั้ง 8 ชั้น")
    add_para(doc,
        "ระดับคุณภาพปัจจุบันเหมาะกับ deployment ใน intranet ของหน่วยงานเดียว "
        "ตามขอบเขตที่ระบุในบทนำ — งาน harden เพิ่มเติม (HSTS, "
        "container non-root, HMAC token hash, RBAC ละเอียด) ถูก document "
        "ไว้แต่ยังไม่จำเป็นสำหรับ scope นี้")

    # final note
    doc.add_paragraph()
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("— สิ้นสุดเอกสาร —"); set_thai_font(r, 14, italic=True, color=(120, 120, 120))

    # save
    out = Path(__file__).resolve().parents[1] / "PROJECT_DOCUMENTATION.docx"
    doc.save(str(out))
    print(f"OK -> {out}")
    return out


if __name__ == "__main__":
    build()
