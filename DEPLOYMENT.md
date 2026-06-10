# คู่มือติดตั้งระบบทะเบียนครุภัณฑ์ (Web) บน Server

คู่มือนี้ครอบคลุมการติดตั้งระบบบน Linux Server ภายในองค์กร รองรับผู้ใช้ประมาณ 5–20 คน

---

## ความต้องการของ Server

| รายการ | ขั้นต่ำ | แนะนำ |
|--------|---------|-------|
| OS | Ubuntu 22.04 / Debian 12 | Ubuntu 24.04 LTS |
| RAM | 1 GB | 2 GB |
| Disk | 10 GB | 20 GB |
| Network | เข้าถึงได้จากภายในองค์กร | — |

> ไม่ต้องการ Python, PostgreSQL, หรือ Node.js ติดตั้งแยก — ทุกอย่างรันใน Docker Container

---

## ขั้นตอนที่ 1 — ติดตั้ง Docker บน Server

SSH เข้า server แล้วรันคำสั่ง:

```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER
newgrp docker
```

ตรวจสอบว่าติดตั้งสำเร็จ:

```bash
docker --version
docker compose version
```

---

## ขั้นตอนที่ 2 — นำโค้ดขึ้น Server

### วิธีที่ 1 — git clone (แนะนำ — ง่ายต่อการอัปเดตในอนาคต)

```bash
git clone https://github.com/YosabhatS/equipment-registry-web.git
cd equipment-registry-web
```

### วิธีที่ 2 — copy ไฟล์ผ่าน SCP (กรณี server ไม่ต่อ internet)

รันบนเครื่อง Windows:

```powershell
scp -r "D:\path\to\project" user@192.168.x.x:/home/user/equipment-registry-web
```

จากนั้น SSH เข้า server:

```bash
cd equipment-registry-web
```

---

## ขั้นตอนที่ 3 — สร้าง Secret Key

รันบน server เพื่อสร้าง key แบบสุ่ม:

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

**คัดลอก output ไว้** — จะใช้ในขั้นตอนถัดไป

---

## ขั้นตอนที่ 4 — สร้างไฟล์ `.env`

```bash
nano .env
```

ใส่เนื้อหาขั้นต่ำต่อไปนี้ (แทนที่ `<SECRET_KEY>` กับ `<POSTGRES_PASSWORD>` ด้วยค่าที่ generate ได้):

```env
SECRET_KEY=<ใส่ key ที่ generate ได้จากขั้นตอนที่ 3>
ENVIRONMENT=production
SECURE_COOKIES=false
# แทนด้วย hostname/IP ของ server หน่วยงานจริง เช่น ["equipment.dept.local"] หรือ ["10.0.0.5"]
ALLOWED_HOSTS=["equipment.local"]
ALLOW_RESET_DB=false

# Postgres container credentials (REQUIRED — compose จะ refuse boot ถ้าไม่ตั้ง)
# Generate: python -c "import secrets; print(secrets.token_urlsafe(24))"
POSTGRES_USER=postgres
POSTGRES_PASSWORD=<ใส่ random password ยาว>
POSTGRES_DB=equipment_db
```

บันทึกด้วย `Ctrl+O` → `Enter` → `Ctrl+X`

> **หมายเหตุ:**
> - `SECURE_COOKIES=false` เหมาะกับการใช้งานผ่าน HTTP บน internal network. หากมี HTTPS ให้เปลี่ยนเป็น `SECURE_COOKIES=true`
> - `ALLOWED_HOSTS` **ห้ามใช้ `["*"]` ใน production** — เปิดให้ Host-header attack (cache poisoning, forged password-reset links). pin เป็น hostname/IP ของ server หน่วยงาน
> - `ALLOW_RESET_DB=false` ปิด endpoint รีเซ็ตฐานข้อมูลใน production — admin login มาก็กดรีเซ็ตไม่ได้ (จะได้ 503). เมื่อต้องการรีเซ็ตจริง ๆ ให้แก้เป็น `true` แล้ว `docker compose restart web` ทำงานเสร็จแล้วเปลี่ยนกลับเป็น `false`
> - `POSTGRES_PASSWORD` ถ้าไม่ตั้ง compose จะ refuse boot พร้อม error message — กันการ deploy ด้วย default credentials
> - หากอยู่หลัง nginx/reverse proxy ให้เพิ่ม `TRUSTED_PROXIES=["127.0.0.1"]` (หรือ IP ของ proxy) เพื่อให้ rate limit อ่าน `X-Forwarded-For` ของจริง
> - ตัวแปรเพิ่มเติม (DATABASE_URL ภายนอก, EXPORT_MAX_ROWS, STATEMENT_TIMEOUT_MS, RESET_DB_*, ฯลฯ) ดูได้ที่ [`.env.production.example`](.env.production.example)

---

## ขั้นตอนที่ 5 — Build และ Start ระบบ

```bash
docker compose build web
docker compose up -d
```

รอประมาณ 1–2 นาทีสำหรับการ build ครั้งแรก

ตรวจสอบว่าทุก service ทำงาน:

```bash
docker compose ps
```

ผลลัพธ์ที่ถูกต้องจะมี `running` หรือ `healthy` ทั้ง 2 service:

```
NAME            STATUS
...-db-1        Up (healthy)
...-web-1       Up
```

ดู log เพื่อยืนยันว่า start สำเร็จ:

```bash
docker compose logs web --tail=20
```

---

## ขั้นตอนที่ 6 — เปิด Port บน Firewall

```bash
sudo ufw allow 8000/tcp
sudo ufw enable
sudo ufw status
```

---

## ขั้นตอนที่ 7 — ทดสอบการเข้าใช้งาน + Lockdown admin/admin

> ⚠️ **สำคัญมาก** — ระบบ seed บัญชี admin/admin โดยอัตโนมัติ ใครที่เข้าถึง URL ก่อนคุณจะ login เป็น admin ได้ทันที **ขั้นตอนนี้ต้องทำเลยหลัง deploy เสร็จ**

เปิดเบราว์เซอร์บนเครื่องในองค์กรแล้วไปที่:

```
http://<ip-ของ-server>:8000
```

ข้อมูลเข้าสู่ระบบเริ่มต้น:

| Username | Password |
|----------|----------|
| `admin`  | `admin`  |

หลัง login ครั้งแรกระบบจะ **บังคับให้เปลี่ยนรหัสผ่านทันที** (force_change_pw flag) ไม่สามารถเข้าใช้ endpoint อื่นได้จนกว่าจะเปลี่ยนรหัส:

1. ตั้งรหัสผ่านใหม่ที่ **คาดเดายาก** (อย่างน้อย 12 ตัวอักษร, ผสมตัวเลข+ตัวอักษร)
2. ⚠️ **ห้ามใช้รหัส admin/admin อีกหลังจากขั้นตอนนี้**
3. แนะนำ (ขั้นสูง): สร้าง admin user ใหม่ผ่าน UI "จัดการผู้ใช้" → เปลี่ยน role เป็น admin → ลบ user `admin` เดิม (ลดความเสี่ยงจาก username ที่เดาได้)

หลังขั้นตอนนี้เสร็จระบบจะปลอดภัยพร้อมใช้งานสำหรับผู้ใช้ภายในหน่วยงาน

---

## การอัปเดตระบบ

เมื่อมีโค้ดใหม่จาก GitHub:

```bash
cd equipment-registry-web
# 1) backup ก่อนเสมอ (alembic migration ใหม่อาจมาพร้อม update)
docker compose exec db pg_dump -U postgres equipment_db > backup_$(date +%Y%m%d_%H%M%S).sql
# 2) pull + rebuild + restart
git pull
docker compose build web
docker compose up -d
```

ฐานข้อมูลและข้อมูลทั้งหมดยังคงอยู่ครบถ้วน — การ build ใหม่ไม่ลบข้อมูล. `docker-entrypoint.sh` รัน `alembic upgrade head` อัตโนมัติทุกครั้งที่ container start ทำให้ schema sync กับโค้ดใหม่

---

## การสำรองข้อมูล (Backup)

### Backup ฐานข้อมูล

```bash
docker compose exec db pg_dump -U postgres equipment_db > backup_$(date +%Y%m%d_%H%M%S).sql
```

ไฟล์ backup จะอยู่ในโฟลเดอร์ปัจจุบัน

### Restore จาก Backup

```bash
# หยุด web service ก่อน restore
docker compose stop web

# Restore
docker compose exec -T db psql -U postgres equipment_db < backup_YYYYMMDD_HHMMSS.sql

# Start web กลับมา
docker compose start web
```

### สำรอง snapshot จากการ Reset DB

เมื่อ admin ใช้ฟีเจอร์ **รีเซ็ตฐานข้อมูล**, ระบบจะสร้างไฟล์ snapshot อัตโนมัติใน `./backups/reset_db_<timestamp>_admin<id>.json.gz` (host bind-mount). ไฟล์เหล่านี้:

- เก็บข้อมูล equipment + ประวัติการย้ายทุกแถว ณ ขณะที่กดยืนยัน
- permissions `0600` (อ่านได้เฉพาะ owner)
- **ไม่ถูกลบอัตโนมัติ** — ดูแลขนาด disk เอง

แนะนำให้สำรอง `./backups/` ออกไป offsite เป็นระยะ (เช่น `rsync` ไปยัง backup server) — เพราะนี่คือหลักฐานเดียวที่ใช้กู้ข้อมูลกลับมาได้หาก reset ผิดพลาด:

```bash
# ดูไฟล์ snapshot ทั้งหมด
ls -lh backups/

# อ่านโครงสร้าง snapshot (ไม่ extract)
python3 -c "import gzip,json; d=json.load(gzip.open('backups/reset_db_xxx.json.gz')); print('equipment:', len(d['equipment']), 'history:', len(d['equipment_location_history']), 'dumped:', d['dumped_at'])"

# rotate ที่เก็บไว้นานกว่า 90 วัน
find backups/ -name "reset_db_*.json.gz" -mtime +90 -delete
```

### ตั้ง Backup อัตโนมัติทุกวัน (cron)

```bash
crontab -e
```

เพิ่มบรรทัดนี้ (backup ทุกวันตอนตี 2 เก็บไว้ 30 วัน):

```
0 2 * * * cd /home/user/equipment-registry-web && docker compose exec -T db pg_dump -U postgres equipment_db > /home/user/backups/backup_$(date +\%Y\%m\%d).sql && find /home/user/backups -name "backup_*.sql" -mtime +30 -delete
```

สร้างโฟลเดอร์เก็บ backup:

```bash
mkdir -p /home/user/backups
```

---

## คำสั่งที่ใช้ประจำ

```bash
# ดูสถานะ services
docker compose ps

# ดู log แบบ real-time
docker compose logs web -f

# หยุดระบบ
docker compose down

# Start ระบบ (โดยไม่ build ใหม่)
docker compose up -d

# Restart web service อย่างเดียว
docker compose restart web

# ดูการใช้งาน resource
docker stats
```

---

## การแก้ปัญหาเบื้องต้น

### ปัญหา: เข้าหน้าเว็บไม่ได้

```bash
# ตรวจสอบ service ทำงานอยู่หรือไม่
docker compose ps

# ดู error log
docker compose logs web --tail=50

# ตรวจสอบ port
sudo ss -tlnp | grep 8000
```

### ปัญหา: ฐานข้อมูลไม่ ready

```bash
# รอให้ db healthy แล้ว restart web
docker compose restart web
```

### ปัญหา: `docker compose up` error "POSTGRES_PASSWORD env required"

`docker-compose.yml` จงใจ refuse boot ถ้าไม่ตั้ง `POSTGRES_PASSWORD` ใน `.env` (กัน deploy ด้วย default credentials):

```bash
# ตรวจ .env มีตัวแปรหรือยัง
grep "^POSTGRES_PASSWORD=" .env

# ถ้าไม่มี → เพิ่มลงไป
echo "POSTGRES_USER=postgres" >> .env
echo "POSTGRES_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')" >> .env
echo "POSTGRES_DB=equipment_db" >> .env

# แล้ว up ใหม่
docker compose up -d
```

### ปัญหา: หลัง server reboot ระบบไม่ start

ตรวจสอบว่า Docker service ทำงานอัตโนมัติ:

```bash
sudo systemctl enable docker
sudo systemctl start docker
```

ระบบนี้ตั้งค่า `restart: unless-stopped` ไว้แล้ว — เมื่อ Docker daemon start, containers จะ start ตามโดยอัตโนมัติ

### ปัญหา: เนื้อที่ disk เต็ม

```bash
# ลบ Docker images เก่าที่ไม่ใช้
docker image prune -f

# ดูการใช้เนื้อที่
docker system df
```

---

## โครงสร้างไฟล์สำคัญบน Server

```
equipment-registry-web/
├── .env                       ← สร้างเอง (อย่า commit!)
├── .env.production.example    ← ตัวอย่าง + production checklist ทั้งหมด
├── docker-compose.yml         ← config หลัก (db + web)
├── docker-compose.test.yml    ← override สำหรับ Playwright test image (ใช้บน dev เท่านั้น)
├── Dockerfile                 ← production image (python:3.12-slim)
├── Dockerfile.test            ← test image (มี Chromium, ไม่ใช้ใน production)
├── docker-entrypoint.sh       ← alembic upgrade → uvicorn
├── backups/                   ← snapshot จากการ Reset DB (bind-mounted; permissions 0600)
├── main.py / config.py / ...  ← โค้ดแอป (root ของ repo)
└── /var/lib/docker/volumes/
    └── ..._pgdata/            ← ข้อมูล PostgreSQL (จัดการโดย Docker)
```

---

## ข้อควรระวัง

| รายการ | คำแนะนำ |
|--------|---------|
| ไฟล์ `.env` | **อย่า** commit ลง git — มี `.gitignore` ป้องกันแล้ว |
| `SECRET_KEY` | ถ้าเปลี่ยน key ผู้ใช้ทุกคนจะถูก logout ทันที |
| Default admin | password เริ่มต้นคือ `admin/admin` + `force_change_pw=true` — ⚠️ ใครเข้าถึง URL ก่อนคุณ login ได้ทันที ดูขั้นตอน [Lockdown](#ขั้นตอนที่-7--ทดสอบการเข้าใช้งาน--lockdown-adminadmin) ทำให้ครบหลัง deploy |
| POSTGRES_PASSWORD | **REQUIRED** ใน `.env` — compose จะ refuse boot ถ้าไม่มี (กัน deploy ด้วย default `postgres`) |
| Backup | ควร backup ก่อนทุกครั้งที่อัปเดตระบบ (alembic อาจรัน migration ใหม่) |
| Port 8000 | เปิดเฉพาะใน internal network — อย่าเปิด internet โดยตรง |
| Audit log retention | ตาราง `audit_log` โตขึ้นเรื่อย ๆ — admin ล้าง log เก่าได้ที่ **บันทึกกิจกรรม → ล้าง log เก่า** (ขั้นต่ำ 30 วัน + พิมพ์ "ยืนยัน") |
| TRUSTED_PROXIES | ถ้าตั้งผิด (e.g. ใส่ IP ทั่วไป) จะเปิดช่องให้ spoof rate-limit — ใส่เฉพาะ IP ของ proxy จริง |
| ALLOW_RESET_DB | ใน production ตั้ง `false` เป็น default. เปลี่ยนเป็น `true` เฉพาะตอนต้องการลบจริง ๆ แล้วเปลี่ยนกลับทันที |
| snapshot ใน `backups/` | ไฟล์มีข้อมูลครุภัณฑ์ทั้งหมด — ตั้ง permissions ของ host dir เป็น 0700 และอย่าให้ web server serve โฟลเดอร์นี้ออกไปภายนอก |
