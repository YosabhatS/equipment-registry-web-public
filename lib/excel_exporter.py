"""
web/lib/excel_exporter.py — buffer-based port of excel_exporter.py

เปลี่ยนจากการเขียนไฟล์เป็น BytesIO/bytes เพื่อใช้กับ FastAPI StreamingResponse

Public API:
  export_xlsx_to_buffer(rows) -> BytesIO
  export_csv_to_bytes(rows)   -> bytes (UTF-8 BOM)
"""

import csv
import io

# ── Column definition (identical to desktop) ──────────────────────────────────
COLUMNS = [
    ("registration_no",         "เลขทะเบียน"),
    ("name",                    "ชื่อครุภัณฑ์"),
    ("description",             "รายละเอียด"),
    ("brand",                   "ยี่ห้อ"),
    ("model",                   "รุ่น"),
    ("country_of_origin",       "ประเทศที่ผลิต"),
    ("quantity",                "จำนวน"),
    ("unit",                    "หน่วยนับ"),
    ("unit_price",              "ราคาต่อหน่วย"),
    ("fiscal_year",             "ปีงบประมาณ"),
    ("acquisition_method_name", "วิธีได้มา"),
    ("fund_type_name",          "ประเภทเงิน"),
    ("status_name",             "สถานะ"),
    ("building",                "อาคาร / หน่วยงาน"),
]

THAI_HEADERS = [col[1] for col in COLUMNS]
DB_KEYS      = [col[0] for col in COLUMNS]

_COL_WIDTHS = [18, 42, 35, 16, 16, 16, 8, 10, 14, 12, 22, 16, 14, 28]

# CSV/XLSX formula-injection defang: cells whose first char is one of these can
# execute as a formula when opened in Excel/LibreOffice. Prefixing with ' makes
# the spreadsheet treat the cell as literal text.
_FORMULA_PREFIX = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(v):
    """Return v with a leading ' if it would otherwise be parsed as a formula."""
    if isinstance(v, str) and v and v[0] in _FORMULA_PREFIX:
        return "'" + v
    return v


def _row_to_list(row: dict) -> list:
    """Convert equipment dict to ordered list. None → "" but 0/0.0 kept as-is."""
    result = []
    for k in DB_KEYS:
        v = row.get(k)
        result.append("" if v is None else safe_cell(v))
    return result


def export_xlsx_to_buffer(rows: list[dict]) -> io.BytesIO:
    """
    Build an xlsx workbook in memory and return it as BytesIO.
    Style identical to desktop export_xlsx: blue header, TH Sarabun New, freeze pane.
    This is a sync function — call via run_in_threadpool for large datasets.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    wb = Workbook()
    ws = wb.active
    ws.title = "ทะเบียนครุภัณฑ์"

    thin = Side(style="thin", color="AAAAAA")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    header_font  = Font(name="TH Sarabun New", bold=True, size=14, color="FFFFFF")
    header_fill  = PatternFill("solid", fgColor="1F4E79")
    header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    data_font    = Font(name="TH Sarabun New", size=13)
    data_align   = Alignment(vertical="center")

    ws.append(THAI_HEADERS)
    for cell in ws[1]:
        cell.font      = header_font
        cell.fill      = header_fill
        cell.alignment = header_align
        cell.border    = border
    ws.row_dimensions[1].height = 30

    for row in rows:
        ws.append(_row_to_list(row))

    for row_cells in ws.iter_rows(min_row=2):
        for cell in row_cells:
            cell.font      = data_font
            cell.border    = border
            cell.alignment = data_align

    for i, width in enumerate(_COL_WIDTHS, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = width

    ws.freeze_panes = "A2"

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def export_csv_to_bytes(rows: list[dict]) -> bytes:
    """
    Build a UTF-8 BOM CSV in memory and return it as bytes.
    BOM (utf-8-sig) required for Excel on Windows to open Thai text correctly.
    """
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(THAI_HEADERS)
    for row in rows:
        writer.writerow(_row_to_list(row))
    return buf.getvalue().encode("utf-8-sig")
