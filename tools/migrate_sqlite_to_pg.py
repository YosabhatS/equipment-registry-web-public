"""
migrate_sqlite_to_pg.py — ย้ายข้อมูลจาก SQLite → PostgreSQL (one-time)

วิธีใช้:
    python web/tools/migrate_sqlite_to_pg.py \
        --sqlite path/to/equipment.db \
        --pg "postgresql://user:password@localhost:5432/equipment_db"

ต้องรัน alembic upgrade head ก่อนเรียกสคริปต์นี้
"""
import argparse
import sqlite3
import sys

import psycopg2
import psycopg2.extras


def migrate(sqlite_path: str, pg_dsn: str) -> None:
    print(f"SQLite: {sqlite_path}")
    print(f"PG:     {pg_dsn}\n")

    sq = sqlite3.connect(sqlite_path)
    sq.row_factory = sqlite3.Row
    pg = psycopg2.connect(pg_dsn)
    pg.autocommit = False
    cur = pg.cursor()

    try:
        # ── acquisition_method ────────────────────────────────────────────
        rows = sq.execute("SELECT id, name FROM acquisition_method ORDER BY id").fetchall()
        _bulk_insert(cur, "acquisition_method", ["id", "name"], rows, "acquisition_method")

        # ── fund_type ─────────────────────────────────────────────────────
        rows = sq.execute("SELECT id, name FROM fund_type ORDER BY id").fetchall()
        _bulk_insert(cur, "fund_type", ["id", "name"], rows, "fund_type")

        # ── status ────────────────────────────────────────────────────────
        rows = sq.execute("SELECT id, name FROM status ORDER BY id").fetchall()
        _bulk_insert(cur, "status", ["id", "name"], rows, "status")

        # ── location ──────────────────────────────────────────────────────
        rows = sq.execute("SELECT id, building, description FROM location ORDER BY id").fetchall()
        _bulk_insert(cur, "location", ["id", "building", "description"], rows, "location")

        # ── users ─────────────────────────────────────────────────────────
        # แปลง force_change_pw (int) → bool; เพิ่ม default สำหรับ columns ใหม่
        users = sq.execute("SELECT id, username, password, force_change_pw FROM users ORDER BY id").fetchall()
        pg_users = [
            (u["id"], u["username"], u["password"], bool(u["force_change_pw"]),
             True, "admin" if u["username"] == "admin" else "user", None)
            for u in users
        ]
        _bulk_insert(cur, "users",
                     ["id", "username", "password", "force_change_pw", "is_active", "role", "display_name"],
                     pg_users, "users")

        # ── equipment ─────────────────────────────────────────────────────
        eq_rows = sq.execute("""
            SELECT id, registration_no, name, description, brand, model,
                   country_of_origin, quantity, unit, unit_price, fiscal_year,
                   acquisition_method_id, fund_type_id, status_id, current_location_id,
                   created_at, updated_at
            FROM equipment ORDER BY id
        """).fetchall()

        pg_eq = []
        for r in eq_rows:
            fy = r["fiscal_year"]
            # แปลง YEAR_UNSET sentinel (2490) → NULL
            if fy == 2490:
                fy = None
            pg_eq.append((
                r["id"], r["registration_no"], r["name"], r["description"],
                r["brand"], r["model"], r["country_of_origin"],
                r["quantity"] or 1, r["unit"], r["unit_price"], fy,
                r["acquisition_method_id"], r["fund_type_id"],
                r["status_id"], r["current_location_id"],
                r["created_at"], r["updated_at"],
            ))

        _bulk_insert(cur, "equipment",
                     ["id", "registration_no", "name", "description", "brand", "model",
                      "country_of_origin", "quantity", "unit", "unit_price", "fiscal_year",
                      "acquisition_method_id", "fund_type_id", "status_id", "current_location_id",
                      "created_at", "updated_at"],
                     pg_eq, "equipment")

        # ── equipment_location_history ────────────────────────────────────
        hist = sq.execute("""
            SELECT id, equipment_id, location_id, moved_at, note, created_at
            FROM equipment_location_history ORDER BY id
        """).fetchall()
        _bulk_insert(cur, "equipment_location_history",
                     ["id", "equipment_id", "location_id", "moved_at", "note", "created_at"],
                     [tuple(r) for r in hist], "equipment_location_history")

        # ── reset sequences ───────────────────────────────────────────────
        _reset_seq(cur, "acquisition_method")
        _reset_seq(cur, "fund_type")
        _reset_seq(cur, "status")
        _reset_seq(cur, "location")
        _reset_seq(cur, "users")
        _reset_seq(cur, "equipment")
        _reset_seq(cur, "equipment_location_history")

        pg.commit()
        print("\nMigration completed successfully!")

    except Exception as e:
        pg.rollback()
        print(f"\nERROR — rolled back: {e}", file=sys.stderr)
        raise
    finally:
        sq.close()
        cur.close()
        pg.close()


def _bulk_insert(cur, table: str, columns: list[str], rows, display_name: str) -> None:
    if not rows:
        print(f"  {display_name}: 0 rows (skipped)")
        return
    placeholders = ",".join(["%s"] * len(columns))
    col_str = ",".join(columns)
    sql = f"INSERT INTO {table} ({col_str}) VALUES ({placeholders}) ON CONFLICT DO NOTHING"
    psycopg2.extras.execute_batch(cur, sql, [tuple(r) for r in rows], page_size=500)
    print(f"  {display_name}: {len(rows)} rows")


def _reset_seq(cur, table: str) -> None:
    cur.execute(f"SELECT setval('{table}_id_seq', COALESCE((SELECT MAX(id) FROM {table}), 0) + 1, false)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Migrate equipment.db → PostgreSQL")
    parser.add_argument("--sqlite", required=True, help="path to equipment.db")
    parser.add_argument("--pg", required=True, help="PostgreSQL DSN e.g. postgresql://user:pw@host/db")
    args = parser.parse_args()
    migrate(args.sqlite, args.pg)
