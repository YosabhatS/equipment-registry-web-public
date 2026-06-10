"""
web/tools/generate_test_report.py — สร้าง PDF Test Report จาก pytest JSON output

รวมผลจากทุกไฟล์ tests/reports/*.json (ปกติ unit.json + frontend.json)
เพื่อให้รายงานเดียวครอบคลุมทั้ง backend และ Playwright frontend

รัน (ใน Docker):
    # backend
    docker compose run --rm --entrypoint "" web sh -c "
        cd /app/web &&
        python -m pytest tests/ -q --ignore=tests/frontend \
            --json-report --json-report-file=tests/reports/unit.json"

    # frontend (test image)
    docker compose -f docker-compose.yml -f docker-compose.test.yml run --rm --entrypoint "" web sh -c "
        cd /app/web &&
        python -m pytest tests/frontend/ -q \
            --json-report --json-report-file=tests/reports/frontend.json"

    # build PDF
    docker compose run --rm --entrypoint "" web sh -c "
        cd /app/web && python tools/generate_test_report.py"

PDF output ไปที่ tests/reports/TEST_REPORT.pdf
"""

import glob
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from fpdf import FPDF

# ─── Config ──────────────────────────────────────────────────────────────────

REPORTS_DIR = os.path.join("tests", "reports")
OUTPUT_PDF  = os.path.join(REPORTS_DIR, "TEST_REPORT.pdf")
PROJECT_NAME = "ระบบทะเบียนครุภัณฑ์ (Web)"

THAI_FONT_CANDIDATES = [
    # Linux — fonts-thai-tlwg package (installed in Docker)
    ("Garuda",     "/usr/share/fonts/truetype/tlwg/Garuda.ttf",
                   "/usr/share/fonts/truetype/tlwg/Garuda-Bold.ttf"),
    ("Norasi",     "/usr/share/fonts/truetype/tlwg/Norasi.ttf",
                   "/usr/share/fonts/truetype/tlwg/Norasi-Bold.ttf"),
    ("Loma",       "/usr/share/fonts/truetype/tlwg/Loma.ttf",
                   "/usr/share/fonts/truetype/tlwg/Loma-Bold.ttf"),
    # Windows fallback
    ("THSarabunNew", r"C:\Windows\Fonts\THSarabunNew.ttf",
                     r"C:\Windows\Fonts\THSarabunNew Bold.ttf"),
    ("Leelawadee",   r"C:\Windows\Fonts\leelawad.ttf",
                     r"C:\Windows\Fonts\leelawdb.ttf"),
    ("Tahoma",       r"C:\Windows\Fonts\tahoma.ttf",
                     r"C:\Windows\Fonts\tahomabd.ttf"),
]

# ─── Colours ─────────────────────────────────────────────────────────────────

C_PASS    = (39,  174,  96)
C_FAIL    = (192,  57,  43)
C_SKIP    = (127, 140, 141)
C_HEAD_BG = (31,   78, 121)
C_HEAD_TXT = (255, 255, 255)
C_ROW_ALT  = (235, 241, 251)
C_ROW_NORM = (255, 255, 255)
C_SECTION  = (52,  152, 219)
C_WARN_BG  = (255, 248, 220)
C_WARN_TXT = (133, 100,   4)


# ─── PDF class ───────────────────────────────────────────────────────────────

class TestReportPDF(FPDF):
    def __init__(self, font_name: str):
        super().__init__(orientation="L", unit="mm", format="A4")
        self.font_name = font_name
        self.set_auto_page_break(auto=True, margin=15)
        self.set_margins(12, 12, 12)
        self._page_title = ""

    def header(self):
        self.set_fill_color(*C_HEAD_BG)
        self.rect(0, 0, self.w, 14, "F")
        self.set_text_color(*C_HEAD_TXT)
        self.set_font(self.font_name, "B", 11)
        self.set_xy(12, 2)
        self.cell(0, 10, f"  Test Report — {PROJECT_NAME}", align="L")
        self.set_font(self.font_name, "", 9)
        self.set_xy(-80, 2)
        self.cell(70, 10, self._page_title, align="R")
        self.set_text_color(0, 0, 0)
        self.ln(14)

    def footer(self):
        self.set_y(-10)
        self.set_font(self.font_name, "", 8)
        self.set_text_color(150, 150, 150)
        self.cell(0, 6, f"หน้า {self.page_no()} / {{nb}}", align="C")
        self.set_text_color(0, 0, 0)

    def section_title(self, text: str, color=None):
        c = color or C_SECTION
        self.set_fill_color(*c)
        self.set_text_color(*C_HEAD_TXT)
        self.set_font(self.font_name, "B", 13)
        self.cell(0, 9, f"  {text}", fill=True, new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0, 0, 0)
        self.ln(2)

    def table_header(self, cols: list):
        self.set_fill_color(*C_HEAD_BG)
        self.set_text_color(*C_HEAD_TXT)
        self.set_font(self.font_name, "B", 9)
        for label, w in cols:
            self.cell(w, 7, f" {label}", fill=True, border=0)
        self.ln()
        self.set_text_color(0, 0, 0)

    def table_row(self, values: list, widths: list, alt: bool, status: str | None = None):
        self.set_font(self.font_name, "", 8.5)
        self.set_fill_color(*(C_ROW_ALT if alt else C_ROW_NORM))
        for i, (val, w) in enumerate(zip(values, widths)):
            if i == len(values) - 1 and status is not None:
                if status == "passed":
                    self.set_text_color(*C_PASS)
                elif status in ("failed", "error"):
                    self.set_text_color(*C_FAIL)
                else:
                    self.set_text_color(*C_SKIP)
            self.cell(w, 6, f" {val}", fill=True, border=0)
            self.set_text_color(0, 0, 0)
        self.ln()

    def note_box(self, text: str, bg=None, fg=None):
        self.set_fill_color(*(bg or C_WARN_BG))
        self.set_text_color(*(fg or C_WARN_TXT))
        self.set_font(self.font_name, "", 9)
        self.multi_cell(0, 6, text, fill=True, border=0)
        self.set_text_color(0, 0, 0)
        self.ln(2)


# ─── Helpers ─────────────────────────────────────────────────────────────────

def load_font(pdf: FPDF) -> str:
    for name, regular, bold in THAI_FONT_CANDIDATES:
        if os.path.isfile(regular):
            pdf.add_font(name, "", regular)
            pdf.add_font(name, "B", bold if os.path.isfile(bold) else regular)
            print(f"font: {name} ({regular})")
            return name
    raise RuntimeError("ไม่พบฟอนต์ภาษาไทย — ติดตั้ง fonts-thai-tlwg ใน Docker หรือรันบน Windows")


def status_label(s: str) -> str:
    return {"passed": "PASS", "failed": "FAIL", "skipped": "SKIP",
            "error": "ERR", "xfailed": "XFAIL", "xpassed": "XPASS"}.get(s, s.upper())


def shorten(text: str, max_len: int = 80) -> str:
    return text if len(text) <= max_len else text[:max_len - 1] + "…"


def fmt_dur(secs) -> str:
    if secs is None:
        return "—"
    if secs < 1:
        return f"{secs * 1000:.0f} ms"
    if secs < 60:
        return f"{secs:.2f} s"
    return f"{secs / 60:.1f} min"


def load_json(path: str) -> dict | None:
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_and_merge_reports() -> dict:
    """Merge every pytest-json-report file in REPORTS_DIR into one data dict.

    Combines the `tests` arrays and recomputes `summary` so the report covers
    both the backend suite (run in the production image) and the Playwright
    suite (run in the test image) — they have to run in separate processes
    because the uvicorn-in-thread fixture used by Playwright collides with
    pytest-asyncio's event loop when both suites share one pytest invocation.
    """
    json_files = sorted(glob.glob(os.path.join(REPORTS_DIR, "*.json")))
    if not json_files:
        return {}

    merged_tests: list[dict] = []
    summary = {"passed": 0, "failed": 0, "skipped": 0, "error": 0,
               "xfailed": 0, "xpassed": 0, "total": 0}
    pytest_versions: list[str] = []
    sources: list[str] = []

    for path in json_files:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        sources.append(os.path.basename(path))
        merged_tests.extend(data.get("tests", []))
        for k in summary:
            summary[k] += data.get("summary", {}).get(k, 0)
        v = data.get("pytest_version")
        if v and v not in pytest_versions:
            pytest_versions.append(v)

    # Recompute total from the merged tests list (sums may double-count if a
    # field is missing from one file; len() is the authoritative number).
    summary["total"] = len(merged_tests)

    return {
        "tests": merged_tests,
        "summary": summary,
        "pytest_version": " / ".join(pytest_versions) if pytest_versions else "?",
        "_sources": sources,
    }


# ─── Cover page ──────────────────────────────────────────────────────────────

def cover_page(pdf: TestReportPDF, data: dict):
    pdf._page_title = "สรุปผลทั้งหมด"
    pdf.add_page()

    now = datetime.now().strftime("%d/%m/%Y %H:%M")
    summary = data.get("summary", {})
    passed  = summary.get("passed",  0)
    failed  = summary.get("failed",  0)
    skipped = summary.get("skipped", 0)
    total   = summary.get("total",   passed + failed + skipped)
    rate    = f"{passed / total * 100:.1f}%" if total else "—"

    pdf.set_font(pdf.font_name, "B", 28)
    pdf.set_text_color(*C_HEAD_BG)
    pdf.ln(6)
    pdf.cell(0, 14, "Test Report", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(pdf.font_name, "", 16)
    pdf.cell(0, 9, PROJECT_NAME, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(pdf.font_name, "", 11)
    pdf.set_text_color(100, 100, 100)
    pdf.cell(0, 7,
        f"สร้างเมื่อ: {now}  |  Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        f"  |  pytest {data.get('pytest_version', '?')}",
        align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0, 0, 0)
    pdf.ln(6)

    boxes = [
        ("ทั้งหมด",   str(total),   C_HEAD_BG),
        ("ผ่าน",      str(passed),  C_PASS),
        ("ไม่ผ่าน",   str(failed),  C_FAIL),
        ("ข้าม",      str(skipped), C_SKIP),
        ("Pass Rate", rate,         (39, 128, 87)),
    ]
    box_w   = 50
    start_x = (pdf.w - box_w * len(boxes)) / 2
    y0      = pdf.get_y()

    for idx, (label, val, color) in enumerate(boxes):
        x = start_x + idx * box_w
        pdf.set_xy(x, y0)
        pdf.set_fill_color(*color)
        pdf.set_text_color(*C_HEAD_TXT)
        pdf.set_font(pdf.font_name, "B", 26)
        pdf.cell(box_w, 18, val, fill=True, align="C", border=0)
        pdf.set_xy(x, y0 + 18)
        pdf.set_fill_color(*tuple(max(c - 30, 0) for c in color))
        pdf.set_font(pdf.font_name, "B", 10)
        pdf.cell(box_w, 8, label, fill=True, align="C", border=0)

    pdf.set_text_color(0, 0, 0)
    pdf.ln(32)
    pdf.ln(4)

    # ── Module summary ────────────────────────────────────────────────────────
    pdf.section_title("สรุปผลแยกตาม Test Module")

    all_tests = data.get("tests", [])
    by_module: dict[str, dict] = {}
    for t in all_tests:
        mod = t["nodeid"].split("::")[0]
        if mod not in by_module:
            by_module[mod] = {"passed": 0, "failed": 0, "skipped": 0, "total": 0, "dur": 0.0}
        outcome = t.get("outcome", "?")
        by_module[mod]["total"] += 1
        by_module[mod][outcome] = by_module[mod].get(outcome, 0) + 1
        by_module[mod]["dur"] += t.get("duration", 0) or 0

    cols = [("Module / File", 130), ("ทั้งหมด", 22), ("PASS", 20), ("FAIL", 20), ("SKIP", 20), ("เวลา", 30)]
    pdf.table_header(cols)

    for i, (mod, s) in enumerate(sorted(by_module.items())):
        overall = "passed" if s.get("failed", 0) == 0 else "failed"
        fail_val = str(s.get("failed", 0))
        pdf.set_font(pdf.font_name, "", 8.5)
        pdf.set_fill_color(*(C_ROW_ALT if i % 2 == 1 else C_ROW_NORM))
        widths = [w for _, w in cols]
        vals   = [shorten(mod, 60), str(s["total"]),
                  str(s.get("passed", 0)), fail_val,
                  str(s.get("skipped", 0)), fmt_dur(s["dur"])]
        for j, (val, w) in enumerate(zip(vals, widths)):
            if j == 3 and s.get("failed", 0) > 0:
                pdf.set_text_color(*C_FAIL)
            elif j == len(vals) - 1:
                color = C_PASS if overall == "passed" else C_FAIL
                pdf.set_text_color(*color)
            pdf.cell(w, 6, f" {val}", fill=True, border=0)
            pdf.set_text_color(0, 0, 0)
        pdf.ln()


# ─── Detail pages ─────────────────────────────────────────────────────────────

def detail_pages(pdf: TestReportPDF, data: dict):
    tests = data.get("tests", [])
    by_module: dict[str, list] = {}
    for t in tests:
        mod = t["nodeid"].split("::")[0]
        by_module.setdefault(mod, []).append(t)

    cols = [("Test Case", 160), ("ผลลัพธ์", 22), ("เวลา", 22)]

    for mod, mod_tests in sorted(by_module.items()):
        pdf._page_title = shorten(mod.split("/")[-1], 30)
        pdf.add_page()

        passed  = sum(1 for t in mod_tests if t.get("outcome") == "passed")
        failed  = sum(1 for t in mod_tests if t.get("outcome") == "failed")
        skipped = sum(1 for t in mod_tests if t.get("outcome") == "skipped")
        dur     = sum(t.get("duration", 0) or 0 for t in mod_tests)

        pdf.section_title(f"  {mod}")
        pdf.set_font(pdf.font_name, "", 10)
        pdf.set_text_color(80, 80, 80)
        pdf.cell(0, 6,
            f"รวม {len(mod_tests)} tests  |  PASS {passed}  FAIL {failed}  SKIP {skipped}  |  เวลา {fmt_dur(dur)}",
            new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)
        pdf.ln(2)

        pdf.table_header(cols)
        for i, t in enumerate(mod_tests):
            parts     = t["nodeid"].split("::")
            test_name = parts[-1]
            outcome   = t.get("outcome", "?")
            dur_call  = (t.get("call") or {}).get("duration")

            pdf.table_row(
                [shorten(test_name, 80), status_label(outcome), fmt_dur(dur_call)],
                [w for _, w in cols], i % 2 == 1, outcome,
            )

            if outcome in ("failed", "error"):
                call = t.get("call", {}) or {}
                msg  = call.get("longrepr", "") or ""
                if msg:
                    last_line = shorten(msg.strip().split("\n")[-1], 110)
                    pdf.set_font(pdf.font_name, "", 7.5)
                    pdf.set_text_color(*C_FAIL)
                    pdf.set_fill_color(255, 235, 235)
                    pdf.cell(0, 5, f"    ✕  {last_line}", fill=True,
                             new_x="LMARGIN", new_y="NEXT")
                    pdf.set_text_color(0, 0, 0)


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    os.makedirs(REPORTS_DIR, exist_ok=True)

    data = load_and_merge_reports()
    if not data:
        print(f"ไม่พบไฟล์ JSON ใน {REPORTS_DIR}/")
        print("รัน pytest ด้วย --json-report ก่อน — เช่น:")
        print("  python -m pytest tests/ -q --ignore=tests/frontend "
              "--json-report --json-report-file=tests/reports/unit.json")
        sys.exit(1)

    sources = data.get("_sources", [])
    total = data["summary"]["total"]
    print(f"รวม {total} tests จาก {len(sources)} ไฟล์: {', '.join(sources)}")

    pdf = TestReportPDF.__new__(TestReportPDF)
    FPDF.__init__(pdf, orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_margins(12, 12, 12)
    pdf._page_title = ""

    font_name = load_font(pdf)
    pdf.font_name = font_name
    pdf.alias_nb_pages()

    cover_page(pdf, data)
    detail_pages(pdf, data)

    pdf.output(OUTPUT_PDF)
    size_kb = os.path.getsize(OUTPUT_PDF) // 1024
    print(f"สร้าง PDF สำเร็จ: {OUTPUT_PDF}  ({size_kb:,} KB)")


if __name__ == "__main__":
    main()
