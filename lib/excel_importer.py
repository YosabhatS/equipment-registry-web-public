"""
web/lib/excel_importer.py — async-capable port of excel_importer.py

Parsing logic identical to desktop version.
DB calls changed to async via web.database.queries.

Public API:
  parse_excel_sync(filepath, lookups)  — sync, run via run_in_threadpool
  get_preview_rows(records, max_rows)  — sync, formats records for preview
  import_records(db, records)          — async, upserts lookups/locations and inserts
"""

import logging
import re
import os
from datetime import datetime
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from web.database import queries as db_queries

logger = logging.getLogger(__name__)

# ── Input sanitization ────────────────────────────────────────────────────────

_MAX_FIELD_LENGTHS: dict[str, int] = {
    "registration_no":   100,
    "name":              500,
    "description":      2000,
    "brand":             200,
    "model":             200,
    "country_of_origin": 100,
    "unit":               50,
}


def _sanitize_record(rec: dict) -> dict:
    """Trim string fields to max DB-safe lengths and strip leading/trailing whitespace."""
    out = dict(rec)
    for field, max_len in _MAX_FIELD_LENGTHS.items():
        if field in out and isinstance(out[field], str):
            out[field] = out[field][:max_len].strip()
    return out


# ── Constants (identical to desktop) ─────────────────────────────────────────

HEADER_KEYWORDS = ["เลขทะเบียน", "ชื่อครุภัณฑ์", "registration"]
FORMAT_B_KEYWORDS = ["asset :", "asset:", "tag number"]

COL_SEQ = 0; COL_NAME = 1; COL_DESC = 2; COL_BMC = 3; COL_REGNO = 4
COL_QTY = 5; COL_UNIT = 6; COL_PRICE = 7; COL_ACQ = 8; COL_FUND = 9
COL_LOC = 10; COL_STATUS = 11

B_COL_REGNO = 1; B_COL_NAME = 2; B_COL_DATE = 3; B_COL_PRICE = 4
B_COL_ACQ = 5; B_COL_FUND = 6; B_COL_DEPT = 8; B_COL_LOC = 11
B_COL_STATUS = 13; B_COL_NOTE = 14

YEAR_RE = re.compile(r"(\d{4})")
FISCAL_YEAR_MARKER = re.compile(r"งบประมาณ\s*(\d{4})", re.IGNORECASE)


# ── Sheet readers (identical to desktop) ─────────────────────────────────────

def _read_xls(filepath: str) -> list[list]:
    import xlrd
    wb = xlrd.open_workbook(filepath)
    ws = wb.sheet_by_index(0)
    return [[ws.cell_value(r, c) for c in range(ws.ncols)] for r in range(ws.nrows)]


def _read_xlsx(filepath: str) -> list[list]:
    from openpyxl import load_workbook
    wb = load_workbook(filepath, read_only=True, data_only=True)
    ws = wb.active
    rows = [list(row) for row in ws.iter_rows(values_only=True)]
    wb.close()
    return rows


def read_sheet(filepath: str) -> list[list]:
    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".xls":
        return _read_xls(filepath)
    elif ext in (".xlsx", ".xlsm"):
        return _read_xlsx(filepath)
    else:
        raise ValueError(f"ไม่รองรับนามสกุลไฟล์: {ext}  (รองรับ: .xls, .xlsx)")


# ── Row classifiers (identical to desktop) ───────────────────────────────────

def _cell_str(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _cell_at(row: list, idx: int) -> str:
    return _cell_str(row[idx]) if idx < len(row) else ""


def find_header_row(rows: list[list]) -> Optional[int]:
    for i, row in enumerate(rows[:30]):
        text = " ".join(_cell_str(v) for v in row)
        if any(kw in text for kw in HEADER_KEYWORDS):
            return i
    return None


def is_year_header(row: list) -> bool:
    text = _cell_str(row[0]) if row else ""
    return ("งบประมาณ" in text or "ปีงบประมาณ" in text) and bool(YEAR_RE.search(text))


def extract_fiscal_year(row: list) -> Optional[int]:
    text = " ".join(_cell_str(v) for v in row)
    m = FISCAL_YEAR_MARKER.search(text)
    if m:
        return int(m.group(1))
    for m2 in YEAR_RE.finditer(text):
        y = int(m2.group(1))
        if 2540 <= y <= 2600:
            return y
    return None


def is_summary_row(row: list) -> bool:
    text = _cell_str(row[0]) if row else ""
    return "จำนวน" in text and ("รายการ" in text or "ราคา" in text)


def is_empty_row(row: list) -> bool:
    return all(_cell_str(v) == "" for v in row)


def is_data_row(row: list, min_cols: int = 5) -> bool:
    if len(row) < min_cols:
        return False
    seq = _cell_str(row[COL_SEQ])
    regno = _cell_str(row[COL_REGNO]) if len(row) > COL_REGNO else ""
    if not seq or not regno:
        return False
    try:
        float(seq)
    except ValueError:
        return False
    return True


# ── Field parsers (identical to desktop) ─────────────────────────────────────

def parse_brand_model_country(text: str) -> tuple[str, str, str]:
    parts = [p.strip() for p in text.split("/")]
    brand   = parts[0] if len(parts) > 0 else ""
    model   = parts[1] if len(parts) > 1 else ""
    country = parts[2] if len(parts) > 2 else ""
    brand   = brand   if brand   and brand   not in ("-", " ") else ""
    model   = model   if model   and model   not in ("-", " ") else ""
    country = country if country and country not in ("-", " ") else ""
    return brand, model, country


def parse_quantity(value, warnings: list | None = None, context: str = "") -> int:
    s = _cell_str(value)
    if not s:
        return 1
    try:
        return int(float(s))
    except (ValueError, TypeError):
        if warnings is not None:
            label = f" ({context})" if context else ""
            warnings.append(f"จำนวน '{s}'{label} ไม่ถูกต้อง — ใช้ค่าเริ่มต้น 1")
        return 1


def parse_price(value) -> Optional[float]:
    try:
        s = _cell_str(value).replace(",", "")
        return float(s) if s else None
    except (ValueError, TypeError):
        return None


def _lookup_id(name: str, lookup: list[dict]) -> Optional[int]:
    """Exact (case-insensitive, trimmed) match only.

    Substring matching previously silently mis-routed records — "แดง" would
    collide with "แดงสด". If the spelling doesn't match a lookup, leave the
    foreign-key id as None so the import pre-pass upserts the new value.
    """
    if not name:
        return None
    name_lower = name.lower().strip()
    for item in lookup:
        if name_lower == item["name"].lower().strip():
            return item["id"]
    return None


# ── Format detection (identical to desktop) ──────────────────────────────────

def detect_format(rows: list[list]) -> str:
    for row in rows[:5]:
        text = " ".join(_cell_str(v) for v in row).lower()
        if any(kw in text for kw in FORMAT_B_KEYWORDS):
            return "B"
    return "A"


def _fiscal_year_from_date(dt) -> Optional[int]:
    try:
        if isinstance(dt, datetime) and 1990 <= dt.year <= 2100:
            year_be = dt.year + 543
            return year_be + 1 if dt.month >= 10 else year_be
    except Exception:
        pass
    return None


# ── Sync parse (no DB calls — lookups pre-loaded) ─────────────────────────────
# Records include pre-matched IDs and raw text names (prefixed _) for async upsert.

def _parse_format_b_sync(rows: list[list], lookups: dict, warnings: list) -> list[dict]:
    acq_list    = lookups["acquisition_methods"]
    fund_list   = lookups["fund_types"]
    status_list = lookups["statuses"]

    records = []
    for row in rows[1:]:
        regno = _cell_at(row, B_COL_REGNO)
        if not regno:
            continue
        name = _cell_at(row, B_COL_NAME)
        if not name:
            continue

        acq_name    = _cell_at(row, B_COL_ACQ)
        fund_name   = _cell_at(row, B_COL_FUND)
        status_name = _cell_at(row, B_COL_STATUS)
        loc_name    = _cell_at(row, B_COL_LOC) or _cell_at(row, B_COL_DEPT)
        note        = _cell_at(row, B_COL_NOTE)

        unit_price  = parse_price(row[B_COL_PRICE] if B_COL_PRICE < len(row) else "")
        raw_date    = row[B_COL_DATE] if B_COL_DATE < len(row) else None
        fiscal_year = _fiscal_year_from_date(raw_date)

        records.append({
            "registration_no":       regno,
            "name":                  name,
            "description":           "",
            "brand":                 "",
            "model":                 "",
            "country_of_origin":     "",
            "quantity":              1,
            "unit":                  None,
            "unit_price":            unit_price,
            "fiscal_year":           fiscal_year,
            "acquisition_method_id": _lookup_id(acq_name, acq_list),
            "fund_type_id":          _lookup_id(fund_name, fund_list),
            "status_id":             _lookup_id(status_name, status_list),
            "current_location_id":   None,
            "_acq_name":             acq_name,
            "_fund_name":            fund_name,
            "_status_name":          status_name,
            "_location_name":        loc_name,
        })
    return records


def _parse_format_a_sync(rows: list[list], lookups: dict, warnings: list) -> list[dict]:
    acq_list    = lookups["acquisition_methods"]
    fund_list   = lookups["fund_types"]
    status_list = lookups["statuses"]

    header_idx = find_header_row(rows)
    if header_idx is None:
        header_idx = 4

    records = []
    current_fiscal_year: Optional[int] = None

    for row in rows[header_idx + 1:]:
        if is_empty_row(row):
            continue
        if is_year_header(row):
            y = extract_fiscal_year(row)
            if y:
                current_fiscal_year = y
            continue
        if is_summary_row(row):
            continue
        if not is_data_row(row):
            continue

        name            = _cell_at(row, COL_NAME)
        description     = _cell_at(row, COL_DESC)
        bmc             = _cell_at(row, COL_BMC)
        registration_no = _cell_at(row, COL_REGNO)
        quantity        = parse_quantity(
            row[COL_QTY] if COL_QTY < len(row) else "",
            warnings=warnings,
            context=registration_no,
        )
        unit            = _cell_at(row, COL_UNIT)
        unit_price      = parse_price(row[COL_PRICE]  if COL_PRICE  < len(row) else "")
        acq_name        = _cell_at(row, COL_ACQ)
        fund_name       = _cell_at(row, COL_FUND)
        loc_name        = _cell_at(row, COL_LOC)
        status_name     = _cell_at(row, COL_STATUS)

        if not registration_no or not name:
            continue

        brand, model, country = parse_brand_model_country(bmc)

        records.append({
            "registration_no":       registration_no,
            "name":                  name,
            "description":           description,
            "brand":                 brand,
            "model":                 model,
            "country_of_origin":     country,
            "quantity":              quantity,
            "unit":                  unit,
            "unit_price":            unit_price,
            "fiscal_year":           current_fiscal_year,
            "acquisition_method_id": _lookup_id(acq_name, acq_list),
            "fund_type_id":          _lookup_id(fund_name, fund_list),
            "status_id":             _lookup_id(status_name, status_list),
            "current_location_id":   None,
            "_acq_name":             acq_name,
            "_fund_name":            fund_name,
            "_status_name":          status_name,
            "_location_name":        loc_name,
        })
    return records


def parse_excel_sync(filepath: str, lookups: dict) -> tuple[list[dict], list[str]]:
    """Sync parse — call via run_in_threadpool. Returns (records, parse_warnings)."""
    rows = read_sheet(filepath)
    fmt = detect_format(rows)
    warnings: list[str] = []
    if fmt == "B":
        records = _parse_format_b_sync(rows, lookups, warnings)
    else:
        records = _parse_format_a_sync(rows, lookups, warnings)
    return records, warnings


# ── Preview helper (sync) ─────────────────────────────────────────────────────

def get_preview_rows(records: list[dict], max_rows: int = 10) -> list[dict]:
    """Convert raw parse records to human-readable preview dicts."""
    out = []
    for rec in records[:max_rows]:
        out.append({
            "เลขทะเบียน":  rec["registration_no"],
            "ชื่อครุภัณฑ์": rec["name"],
            "ยี่ห้อ":       rec.get("brand") or "",
            "รุ่น":         rec.get("model") or "",
            "จำนวน":       rec.get("quantity") or 1,
            "หน่วย":       rec.get("unit") or "",
            "ราคา/หน่วย":  rec.get("unit_price"),
            "ปีงบประมาณ":  rec.get("fiscal_year"),
            "วิธีได้มา":    rec.get("_acq_name") or "",
            "ประเภทเงิน":  rec.get("_fund_name") or "",
            "สถานะ":       rec.get("_status_name") or "",
            "สถานที่":     rec.get("_location_name") or "",
        })
    return out


# ── Async import ──────────────────────────────────────────────────────────────

_LOOKUP_NAME_FIELDS = [
    ("acquisition_method_id", "_acq_name", "acquisition_method"),
    ("fund_type_id",          "_fund_name", "fund_type"),
    ("status_id",             "_status_name", "status"),
]


async def import_records(
    db: AsyncSession,
    records: list[dict],
    parse_warnings: list[str] | None = None,
    user_id: int | None = None,
) -> dict:
    """
    Async: upsert lookups/locations once up-front, then insert each equipment
    row inside its own SAVEPOINT.

    The pre-pass keeps the upsert_cache consistent with the database: lookups
    are committed by the outer transaction even when an individual row's
    SAVEPOINT rolls back, so subsequent rows in the same file cannot end up
    referencing a lookup id that was rolled back out of existence.

    Uses ON CONFLICT DO NOTHING for duplicate registration_no — no exception.
    """
    imported = 0
    skipped = 0
    skipped_file = 0
    skipped_db = 0
    skipped_list: list[str] = []
    errors: list[str] = []
    upsert_cache: dict = {}
    seen_in_file: set[str] = set()

    # ── Pre-pass: collect every lookup/location name we'll need ──
    needed_lookups: dict[tuple[str, str], None] = {}
    needed_locations: dict[str, None] = {}
    for rec in records:
        for id_field, name_key, table in _LOOKUP_NAME_FIELDS:
            if rec.get(id_field) is None:
                raw = (rec.get(name_key) or "").strip()
                if raw:
                    needed_lookups[(table, raw)] = None
        loc = (rec.get("_location_name") or "").strip()
        if loc:
            needed_locations[loc] = None

    # Upsert them all up-front — no savepoint so they persist with the outer txn
    for (table, raw) in needed_lookups:
        logger.info("import: ensuring %s entry: %r", table, raw)
        upsert_cache[(table, raw)] = await db_queries.upsert_lookup(db, table, raw)
    for loc in needed_locations:
        logger.info("import: ensuring location entry: %r", loc)
        upsert_cache[("location", loc)] = await db_queries.upsert_location(db, loc)

    # ── Main pass: insert each record, with its own SAVEPOINT ──
    for rec in records:
        regno = rec.get("registration_no", "")
        try:
            if regno in seen_in_file:
                skipped += 1
                skipped_file += 1
                skipped_list.append(f"{regno} (ซ้ำในไฟล์)")
                continue

            seen_in_file.add(regno)

            # Resolve cached lookup ids (these now always exist in DB)
            for id_field, name_key, table in _LOOKUP_NAME_FIELDS:
                if rec.get(id_field) is None:
                    raw = (rec.get(name_key) or "").strip()
                    if raw:
                        rec[id_field] = upsert_cache[(table, raw)]

            loc = (rec.get("_location_name") or "").strip()
            if loc:
                rec["current_location_id"] = upsert_cache[("location", loc)]

            clean = {k: v for k, v in _sanitize_record(rec).items() if not k.startswith("_")}

            async with db.begin_nested():  # SAVEPOINT per equipment row only
                inserted = await db_queries.insert_equipment_if_new(db, clean)
                if inserted:
                    imported += 1
                    # Initial location history so the move-trail starts at import.
                    loc_id = clean.get("current_location_id")
                    if loc_id is not None:
                        from sqlalchemy import select
                        from web.database.models import equipment as _eq
                        eq_row = await db.execute(
                            select(_eq.c.id).where(_eq.c.registration_no == regno)
                        )
                        eq_id = eq_row.scalar_one()
                        await db_queries.add_location_history(
                            db, eq_id, loc_id, user_id=user_id, note="นำเข้าจาก Excel",
                        )
                else:
                    skipped += 1
                    skipped_db += 1
                    skipped_list.append(regno)

        except Exception as e:
            errors.append(f"{regno}: {e}")

    return {
        "imported":       imported,
        "skipped":        skipped,
        "skipped_file":   skipped_file,
        "skipped_db":     skipped_db,
        "skipped_list":   skipped_list,
        "errors":         errors,
        "parse_warnings": parse_warnings or [],
    }
