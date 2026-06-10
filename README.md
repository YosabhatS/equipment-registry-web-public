# ระบบทะเบียนครุภัณฑ์ — Web Version

ระบบบริหารจัดการครุภัณฑ์สำหรับหน่วยงาน เวอร์ชันเว็บแอปพลิเคชัน พัฒนาด้วย FastAPI + PostgreSQL + Vue 3 รองรับการนำเข้า/ส่งออกข้อมูล Excel และจัดการผู้ใช้หลายคนพร้อมกัน

> ต้องการติดตั้งบน Server ขององค์กร? ดู **[คู่มือ Deploy](DEPLOYMENT.md)**

---

## ความต้องการของระบบ

| รายการ | เวอร์ชัน |
|--------|----------|
| Docker Desktop | 4.0 หรือใหม่กว่า |
| Docker Compose | v2 (รวมอยู่ใน Docker Desktop แล้ว) |

> ไม่ต้องติดตั้ง Python หรือ PostgreSQL แยกต่างหาก — ทุกอย่างรันใน Container

---

## การติดตั้งและเริ่มต้นใช้งาน

### 1. ดาวน์โหลดโปรเจค

```bash
git clone https://github.com/YosabhatS/equipment-registry-web.git
cd equipment-registry-web
```

### 2. ตั้งค่า `.env` (ต้องทำก่อน `up -d`)

`docker compose` จะ **refuse boot** ถ้าไม่มี `POSTGRES_PASSWORD` — กัน deploy ด้วย default credentials โดยไม่ตั้งใจ

สร้างไฟล์ `.env` ที่ root:

```env
POSTGRES_USER=postgres
POSTGRES_PASSWORD=postgres
POSTGRES_DB=equipment_db
```

> สำหรับ dev/lab ใช้ `postgres` ได้ — สำหรับ deploy จริงให้ generate ด้วย `python -c "import secrets; print(secrets.token_urlsafe(24))"` และดู [`.env.production.example`](.env.production.example) + [DEPLOYMENT.md](DEPLOYMENT.md)

### 3. เริ่มต้น Services

```bash
docker compose up -d
```

Docker จะ build image, รัน migration ฐานข้อมูล และเพิ่มข้อมูลเริ่มต้นให้อัตโนมัติ

### 4. เข้าใช้งาน

เปิดเบราว์เซอร์ไปที่ [http://localhost:8000](http://localhost:8000)

### ข้อมูลเข้าสู่ระบบเริ่มต้น

| Username | Password |
|----------|----------|
| `admin`  | `admin`  |

> ⚠️ ระบบจะบังคับให้เปลี่ยนรหัสผ่านทันทีหลังล็อกอินครั้งแรก (force_change_pw flag) — **ห้ามใช้รหัส admin/admin หลังขั้นตอนนี้** สำหรับ deploy ใน server หน่วยงานจริง ดูขั้นตอน lockdown ใน [DEPLOYMENT.md](DEPLOYMENT.md#ขั้นตอนที่-7--ทดสอบการเข้าใช้งาน--lockdown-adminadmin)

---

## คำสั่งที่ใช้บ่อย

```bash
# เริ่ม services
docker compose up -d

# หยุด services
docker compose down

# ดู logs แบบ real-time
docker compose logs web -f

# rebuild image หลังแก้โค้ด
docker compose build web
docker compose up -d
```

---

## ฟีเจอร์หลัก

- **ค้นหา** — ค้นหาและกรองครุภัณฑ์แบบ real-time (ชื่อ, เลขทะเบียน, ยี่ห้อ) พร้อม pagination 50 รายการ/หน้า, เรียงลำดับคอลัมน์ได้ ทุก wildcard ใน query (`%`, `_`) ถูก escape เป็นค่า literal
- **เพิ่มข้อมูล** — เพิ่มครุภัณฑ์ใหม่ทีละรายการ (ป้องกัน race ของ registration_no ซ้ำด้วย ON CONFLICT)
- **Import** — นำเข้าข้อมูลจากไฟล์ Excel (.xls / .xlsx) รองรับ 2 รูปแบบ พร้อม preview ก่อนนำเข้า (เฉพาะ admin)
- **Export** — ส่งออกเป็น .xlsx หรือ .csv กรองตามปีงบประมาณ / สถานะ / วิธีได้มา / ประเภทเงิน (cap ที่ `EXPORT_MAX_ROWS`)
- **รายละเอียด** — ดู แก้ไข และลบครุภัณฑ์แต่ละรายการ พร้อมประวัติการเคลื่อนย้ายสถานที่ (เก็บ `user_id` ผู้ย้ายและรองรับเหตุการณ์ "ลบที่อยู่")
- **จัดการผู้ใช้** — เพิ่ม / แก้ไข / ปิด-เปิดบัญชี / รีเซ็ตรหัสผ่าน (เฉพาะ admin)
- **บันทึกกิจกรรม (Audit Log)** — admin ดูประวัติทุก action: login / login_fail / logout / change_password / refresh_fail / create / update / delete / import / reset_password / reset_password_fail / reset_db_request / reset_db_execute / reset_db_blocked ฯลฯ พร้อม filter (action, user, date range), Export CSV ภาษาไทย (มี formula-injection escape) และ purge log เก่า (min 30 วัน + ยืนยัน)
- **ตั้งค่า** — เปลี่ยนรหัสผ่านตัวเอง / Reset ฐานข้อมูล (Reset เฉพาะ admin) — ดูส่วน "การ Reset ฐานข้อมูล" ด้านล่าง
- **ความปลอดภัย** — bcrypt (UTF-8 byte-length validator กัน Thai password truncation), JWT (`pw_version` invalidates old tokens เมื่อเปลี่ยนรหัส), CSRF mitigation ผ่าน `SameSite=Strict` cookies (ไม่ใช้ CSRF token), CSV/XLSX formula-injection escape, rate limit, statement timeout, trusted-proxy aware rate-limit key, step-up auth ตอน reset password ผู้อื่น, two-step destructive ops (reset-database) ตาม NIST SP 800-53

---

## รูปแบบ Excel ที่รองรับสำหรับ Import

### Format A — รายการงบประมาณ
ไฟล์ที่มีหัวตาราง "เลขทะเบียน" และ year-header เช่น "B 2568" ปีงบประมาณอ่านจาก header ของแต่ละกลุ่มแถว

### Format B — รายการตรวจครุภัณฑ์ (Asset List)
ไฟล์ที่มีแถว "Asset :" และ "Tag Number" ปีงบประมาณแยกจากเลขทะเบียน (เช่น `M-00558-24/56` → ปี 2556) หรือจากวันที่รับ

> ระบบ detect format อัตโนมัติ ไม่ต้องเลือกเอง lookup ที่ยังไม่มีในระบบ (วิธีได้มา, ประเภทเงิน, สถานที่) จะถูกสร้างให้อัตโนมัติ

---

## การ Reset ฐานข้อมูล (Defense-in-Depth 8 ชั้น)

การ Reset จะ**ลบถาวร**: ข้อมูลครุภัณฑ์ทั้งหมด + ประวัติการเคลื่อนย้าย + บันทึก audit ที่ `entity='equipment'` (กัน id ใหม่ inherit ประวัติของเก่า)
**ยังคงอยู่หลัง Reset**: บัญชีผู้ใช้ / สถานที่ / ตารางอ้างอิง / audit log ของ login·logout·change_password·user·reset_db ฯลฯ / ประวัติคำขอ reset (reset_db_requests)

### ขั้นตอน (UI 4 ขั้น)

1. **ตั้งค่า** → กดปุ่มสีแดง **"รีเซ็ตฐานข้อมูล…"** → modal คำเตือน
2. **กดดำเนินการต่อ** → form ขออนุมัติ ต้องกรอกครบ 3 ช่อง:
   - พิมพ์วลี **`ลบฐานข้อมูลครุภัณฑ์ทั้งหมด`** ให้ตรงพอดี
   - **เหตุผล** (ขั้นต่ำ 10 ตัวอักษร — บันทึกใน audit log)
   - **รหัสผ่านปัจจุบัน** (re-authentication)
3. **กด "ขออนุมัติลบ"** → ระบบสร้าง one-time token (TTL 5 นาที) แล้วแสดงหน้า cool-down 10 วินาที พร้อมจำนวนรายการที่จะลบ
4. **รอ countdown → กด "ลบทันที"** → ระบบ snapshot ข้อมูลทั้งหมดเป็น `.json.gz` ใน `./backups/` แล้วลบ

### กลไกป้องกัน 8 ชั้น

| ชั้น | กลไก |
|---|---|
| 1 | **Kill-switch** `ALLOW_RESET_DB=false` ปิด endpoint ทั้งหมด (production แนะนำให้ปิด) |
| 2 | **Role check** — admin เท่านั้น |
| 3 | **Rate limit** — request 3/hr, execute 2/hr |
| 4 | **Two-step token** — `/request` ออก token (hash sha256 เก็บใน DB), `/execute` ใช้ token |
| 5 | **Re-auth** + วลีตรงพอดี + expected_count match + IP/UA binding + admin_id match |
| 6 | **Cool-down 10 วินาที** + token expire 5 นาที |
| 7 | **Snapshot ก่อนลบ** — JSON gzip ใน `./backups/reset_db_<ts>_admin<id>.json.gz` (permissions 0600); ถ้า snapshot ล้มเหลว ระบบไม่ลบ |
| 8 | **Fail-loud audit** — ทุก request/execute/block commit audit row ก่อน raise; เก็บ IP, UA, reason, before_count, snapshot_path |

### กู้คืนจาก snapshot

ไฟล์ snapshot อยู่ใน `./backups/` (bind-mounted ใน `docker-compose.yml`) — อ่านโครงสร้างได้:

```bash
python -c "import gzip,json; print(list(json.load(gzip.open('backups/reset_db_xxx.json.gz')).keys()))"
# → ['dumped_at', 'equipment', 'equipment_location_history']
```

การ restore ต้องเขียน script เอง (ไม่มี UI กู้คืน) — ใช้ snapshot เป็นหลักฐาน + reference data

> Audit ของ login/logout/user/reset_db ไม่ถูกลบโดยการ Reset DB (เฉพาะ `entity='equipment'` เท่านั้นที่โดนล้าง) — ถ้าต้องการล้างทั้งหมดให้ไปที่ **บันทึกกิจกรรม → ล้าง log เก่า** (admin เท่านั้น, ขั้นต่ำ 30 วัน)

---

## โครงสร้างโปรเจค

โค้ดอยู่ที่ root ของ repo (ไม่มี `web/` directory ภายนอก) — Dockerfile ทำ `COPY . ./web/` ทำให้ `import web.config` ใช้งานได้ใน container ที่ `WORKDIR /app`

```
equipment-registry-web/
├── main.py                  # FastAPI app + security middleware + logging
├── config.py                # Settings (pydantic-settings) + startup validation
├── dependencies.py          # JWT decode, get_active_user, get_current_user, require_admin
├── limiter.py               # slowapi Limiter + trusted-proxy aware key_func
├── database/
│   ├── engine.py            # Async engine (pool + statement_timeout)
│   ├── models.py            # SQLAlchemy Core Table definitions
│   ├── queries.py           # Data access layer (async, includes audit helpers)
│   └── seed.py              # Seed lookup data + default admin user
├── alembic/versions/
│   ├── 0001_initial.py                              # Schema เริ่มต้น
│   ├── 0002_audit_log.py                            # audit_log table
│   ├── 0003_add_pw_version.py                       # users.pw_version (JWT revocation)
│   ├── 0004_history_user_and_nullable_location.py   # equipment_location_history.user_id + nullable location_id
│   └── 0005_reset_db_requests.py                    # reset_db_requests (two-step destructive flow + audit)
├── routers/
│   ├── auth.py              # login / logout / refresh / change-password / me
│   ├── equipment.py         # CRUD + search + location history
│   ├── users.py             # Admin user management + reset-database
│   ├── import_export.py     # /api/import/preview, /api/import, /api/export
│   ├── lookups.py           # /api/lookups
│   ├── locations.py         # /api/locations
│   └── audit.py             # /api/admin/audit-log (+ purge, export CSV)
├── services/
│   ├── auth_service.py      # change_password + authenticate (audits change_password)
│   ├── equipment_service.py # save / update / delete + auto location history
│   └── reset_db_service.py  # two-step destructive flow: request + execute + snapshot + fail-loud audit
├── schemas/
│   ├── auth.py              # LoginRequest, ChangePasswordRequest, UserInfo
│   ├── equipment.py         # EquipmentCreate, EquipmentUpdate, SearchResult, LocationHistoryItem
│   ├── users.py             # UserCreate, UserUpdate, UserOut
│   ├── lookup.py            # Lookup-table response models
│   └── audit.py             # AuditLogRow, AuditSearchResult, AuditPurgeRequest
├── lib/
│   ├── excel_importer.py    # Format A/B parser + sanitization + pre-pass upsert
│   └── excel_exporter.py    # xlsx buffer + csv BOM bytes
├── static/app.js            # Vue 3 SPA (single-file, CDN-loaded — no build toolchain)
├── templates/index.html     # SPA shell
├── tests/
│   ├── conftest.py                  # Auto test-DB routing + migrations + fixtures
│   ├── test_auth.py                 # auth + force_change_pw + token revocation
│   ├── test_equipment.py            # CRUD + search + ILIKE escape + location history
│   ├── test_users.py                # admin user management + pagination
│   ├── test_reset_db.py             # two-step reset-db: 15 tests covering all 8 layers + snapshot rollback
│   ├── test_import_export.py        # Excel import/export + admin-only + savepoint safety
│   ├── test_security.py             # headers, rate limits, CORS, statement_timeout, XFF
│   ├── test_audit_endpoint.py       # /api/admin/audit-log + hook gaps (logout, refresh_fail, change_password)
│   ├── test_audit_log.py            # audit content assertions ของทุก security-sensitive endpoint
│   ├── test_auth_service.py         # validate_password + pbkdf2 → bcrypt migration
│   ├── test_concurrency.py          # asyncio.gather race conditions
│   ├── test_migrations.py           # alembic upgrade / downgrade roundtrip
│   ├── test_conftest_guard.py       # DSN guard
│   ├── test_real_files.py           # End-to-end with real .xls / .xlsx files (skipped on prod DB)
│   └── frontend/                    # Playwright E2E (login, search, CRUD, audit log, reset-db)
├── tools/                   # ad-hoc maintenance scripts
├── Dockerfile               # Production image (python:3.12-slim)
├── Dockerfile.test          # Test image (mcr.microsoft.com/playwright/python — ships Chromium)
├── docker-compose.yml       # db + web services
├── docker-compose.test.yml  # Override that swaps Dockerfile.test in for frontend tests
├── docker-entrypoint.sh     # alembic upgrade → uvicorn
├── requirements.txt         # Runtime dependencies
├── requirements-test.txt    # Playwright + pytest-playwright (test only)
└── .env.production.example  # Production checklist + every supported env var
```

---

## การรัน Tests

Tests แบ่งเป็น 2 ชุด:

- **Backend (220+ tests)** — pytest + httpx ASGI client; ครอบคลุม auth, CRUD, import/export, security, audit, concurrency, migrations, reset-db two-step flow. จำนวน tests ล่าสุดดูได้ที่ `TEST_REPORT.pdf` หรือ pytest stdout
- **Frontend (13+ Playwright E2E)** — Chromium จริง driving SPA; ครอบคลุม login, search, CRUD, audit log, reset-db multi-step modal

`tests/conftest.py` จะ rewrite `DATABASE_URL` อัตโนมัติให้ลงท้ายด้วย `_test` แล้ว create DB + run alembic ก่อนรันจริง — ไม่ลงข้อมูล production ของท่าน

### Backend

```bash
docker compose build web
docker compose run --rm --entrypoint "" web \
  sh -c "cd /app/web && python -m pytest tests/ -q --ignore=tests/frontend"
```

### Frontend (Playwright)

ใช้ image แยก (Dockerfile.test มี Chromium):

```bash
docker compose -f docker-compose.yml -f docker-compose.test.yml build web
docker compose -f docker-compose.yml -f docker-compose.test.yml run --rm --entrypoint "" web \
  sh -c "cd /app/web && python -m pytest tests/frontend/ -q"
```

### Coverage report

```bash
docker compose run --rm --entrypoint "" web \
  sh -c "cd /app/web && python -m pytest tests/ --cov=. --cov-report=term-missing --ignore=tests/frontend"
```

### สร้าง PDF Test Report (รวม backend + frontend)

`tools/generate_test_report.py` ดูดทุกไฟล์ `tests/reports/*.json` แล้ว merge เป็นรายงานเดียว — ใช้แยกรันก็ได้เพราะ uvicorn-in-thread fixture ของ Playwright ขัดกับ pytest-asyncio ของ backend ถ้ารัน pytest invocation เดียวกัน

```bash
# 1) Backend (production image)
docker compose run --name web-report-be --entrypoint "" web \
  sh -c "cd /app/web && python -m pytest tests/ -q --ignore=tests/frontend --json-report --json-report-file=tests/reports/unit.json"
docker cp web-report-be:/app/web/tests/reports/unit.json tests/reports/unit.json
docker rm web-report-be

# 2) Frontend Playwright (test image)
docker compose -f docker-compose.yml -f docker-compose.test.yml run --name web-report-fe --entrypoint "" web \
  sh -c "cd /app/web && python -m pytest tests/frontend/ -q --json-report --json-report-file=tests/reports/frontend.json"
docker cp web-report-fe:/app/web/tests/reports/frontend.json tests/reports/frontend.json
docker rm web-report-fe

# 3) Build PDF (bind-mount host tests/reports เพื่อให้ generator เห็นทั้ง 2 JSON)
docker compose run --rm --entrypoint "" -v "$(pwd)/tests/reports:/app/web/tests/reports" web \
  sh -c "cd /app/web && python tools/generate_test_report.py"
```

> Windows PowerShell ใช้ `${PWD}` แทน `$(pwd)`; Git Bash ใช้ `/$(pwd -W)`

PDF ใช้ font Thai (Garuda) ที่ติดตั้งใน Docker image อยู่แล้ว — หน้าแรกเป็น summary + module breakdown, หน้าถัดไปแยกตาม test module พร้อมเวลาที่ใช้และ error message ของ test ที่ fail (ถ้ามี)

---

## Environment Variables

| ตัวแปร | ค่าเริ่มต้น (dev) | หมายเหตุ |
|--------|-----------------|----------|
| `DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@localhost:5432/equipment_db` | ต้องตั้งใน production |
| `POSTGRES_USER` | `postgres` | container Postgres user (compose derives `DATABASE_URL` จากตัวนี้ + ตัวล่าง) |
| `POSTGRES_PASSWORD` | _required_ | **compose จะ refuse boot ถ้าไม่ตั้ง** — กัน deploy ด้วย default password |
| `POSTGRES_DB` | `equipment_db` | container Postgres database name |
| `SECRET_KEY` | `dev-secret-key-change-in-production` | ห้ามใช้ default ใน production |
| `ENVIRONMENT` | `development` | ตั้งเป็น `production` เพื่อ enforce validation |
| `SECURE_COOKIES` | `false` | ตั้งเป็น `true` เมื่อมี HTTPS |
| `ALLOWED_ORIGINS` | `[]` | JSON list — domain ที่อนุญาต เช่น `["https://example.com"]` |
| `ALLOWED_HOSTS` | `["*"]` | JSON list — Host header ที่ TrustedHostMiddleware ยอมรับ. **production แนะนำ pin** เป็น hostname/IP จริง เช่น `["equipment.dept.local"]` (`["*"]` เปิดทาง Host-header attack) |
| `TRUSTED_PROXIES` | `[]` | JSON list — IP ของ reverse proxy ที่ได้รับอนุญาตให้ใช้ `X-Forwarded-For` (กันการ spoof rate-limit) |
| `STATEMENT_TIMEOUT_MS` | `30000` | PostgreSQL statement_timeout (ms) ตัด query ช้า |
| `EXPORT_MAX_ROWS` | `50000` | ขีดสูงสุดของแถวที่ export ทั้ง equipment + audit |
| `LOGIN_RATE_LIMIT` | `5/minute` | slowapi format |
| `CHANGE_PASSWORD_RATE_LIMIT` | `10/hour` | |
| `RESET_PASSWORD_RATE_LIMIT` | `5/hour` | admin reset user password |
| `IMPORT_RATE_LIMIT` | `10/hour` | bulk import (admin) |
| `IMPORT_PREVIEW_RATE_LIMIT` | `20/hour` | import preview (admin) |
| `EXPORT_RATE_LIMIT` | `30/hour` | export endpoint |
| `ALLOW_RESET_DB` | `true` | kill-switch ของ reset-database endpoint — **production แนะนำ `false`** |
| `RESET_DB_REQUEST_RATE_LIMIT` | `3/hour` | rate limit สำหรับ `/admin/reset-database/request` |
| `RESET_DB_EXECUTE_RATE_LIMIT` | `2/hour` | rate limit สำหรับ `/admin/reset-database/execute` |
| `RESET_DB_TOKEN_TTL_SECONDS` | `300` | อายุ token หลัง `/request` |
| `RESET_DB_COOLDOWN_SECONDS` | `10` | ต้องรอก่อน execute ได้หลัง request |
| `RESET_DB_BACKUP_DIR` | `/app/backups` | path ใน container ที่เก็บ snapshot (bind-mount จาก `./backups`) |
| `RESET_DB_REQUIRED_PHRASE` | `ลบฐานข้อมูลครุภัณฑ์ทั้งหมด` | วลีที่ผู้ใช้ต้องพิมพ์ให้ตรงพอดี |
| `RESET_DB_BIND_IP` | `true` | บังคับให้ execute มาจาก IP เดียวกับ request |
| `PYTEST_ALLOW_PROD_DB` | (ไม่ตั้ง) | dev override — ปลดล็อก DSN guard ใน tests (ใช้ในกรณีพิเศษเท่านั้น) |

สำหรับ production ดู [`.env.production.example`](.env.production.example) และ production checklist ที่ระบุไว้ในไฟล์นั้น

---

## Dependencies

**Runtime** (`requirements.txt`)

| Package | เวอร์ชัน | ใช้สำหรับ |
|---------|----------|-----------|
| fastapi | 0.115.6 | Web framework |
| uvicorn[standard] | 0.32.1 | ASGI server |
| sqlalchemy[asyncio] | 2.0.36 | ORM / async database access |
| asyncpg | 0.30.0 | PostgreSQL async driver |
| alembic | 1.14.0 | Database migrations |
| pydantic[email] | 2.10.3 | Data validation |
| pydantic-settings | 2.6.1 | Config / environment variables |
| python-multipart | 0.0.20 | Multipart form parsing (file upload) |
| PyJWT | ≥2.8.0 | JWT tokens (ย้ายมาจาก python-jose ที่มี CVE) |
| bcrypt | 4.3.0 | Password hashing |
| slowapi | 0.1.9 | Rate limiting |
| openpyxl | 3.1.5 | อ่าน/เขียน .xlsx |
| xlrd | 2.0.2 | อ่าน .xls (Excel 97–2003) |
| psycopg2-binary | 2.9.10 | Sync DB access (test fixtures + alembic) |
| python-dotenv | 1.0.1 | โหลด `.env` ผ่าน pydantic-settings |
| jinja2 | 3.1.4 | Template สำหรับ SPA shell |

**Testing + Tools** (`requirements.txt`)

| Package | เวอร์ชัน | ใช้สำหรับ |
|---------|----------|-----------|
| pytest | 8.3.4 | รัน tests |
| pytest-asyncio | 0.24.0 | Async test support |
| httpx | 0.28.1 | HTTP client สำหรับ integration tests |
| pytest-json-report | ≥1.5.0 | สร้าง JSON output สำหรับ PDF report |
| fpdf2 | ≥2.7.0 | สร้าง PDF test report (`tools/generate_test_report.py`) |

**Frontend E2E** (`requirements-test.txt` — install เฉพาะ Dockerfile.test)

| Package | เวอร์ชัน | ใช้สำหรับ |
|---------|----------|-----------|
| playwright | 1.48.0 | Browser E2E (ต้องการ Chromium ในระบบ) |
| pytest-playwright | 0.5.2 | pytest integration ของ Playwright |
