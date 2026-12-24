"""One-time migration from local SQLite/files to Supabase PostgreSQL/Storage."""
from __future__ import annotations
import os, sqlite3, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend import config, db, storage

TABLES = [
    "users", "sessions", "password_resets", "user_gmail_connections", "oauth_states",
    "resumes", "jobs", "applications", "email_deliveries", "subscriptions", "payments",
    "webhook_events", "usage_records", "settings", "usage_events", "promo_successes", "promo_rewards",
]

def migrate_object(value: str, kind: str, user_id: str, record_id: str) -> str:
    if not value or value.startswith("supabase://"):
        return value
    source = Path(value)
    if not source.is_file():
        raise FileNotFoundError(f"Cannot migrate missing local object: {source}")
    key = f"{kind}/{user_id}/{record_id}{source.suffix.lower()}"
    return storage.store_file(key, source.read_bytes(), storage.guess_content_type(str(source)))

def main() -> None:
    source = Path(os.getenv("SQLITE_SOURCE_PATH", "data/job_agent.sqlite3"))
    if not source.is_absolute():
        source = ROOT / source
    if not source.is_file():
        raise SystemExit(f"SQLite database not found: {source}")
    if config.get_db_backend() != "postgres" or storage.backend() != "supabase":
        raise SystemExit("Set DATABASE_URL to PostgreSQL and STORAGE_BACKEND=supabase.")
    db.init_db()
    src = sqlite3.connect(source)
    src.row_factory = sqlite3.Row
    try:
        with db.connect() as dst:
            for table in TABLES:
                exists = src.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
                ).fetchone()
                if not exists:
                    continue
                dest_cols = [r["name"] for r in dst.execute(
                    "SELECT column_name AS name FROM information_schema.columns "
                    "WHERE table_schema=current_schema() AND table_name=? ORDER BY ordinal_position",
                    (table,),
                ).fetchall()]
                source_cols = [r["name"] for r in src.execute(f'PRAGMA table_info("{table}")').fetchall()]
                cols = [name for name in source_cols if name in dest_cols]
                if not cols:
                    continue
                quoted = ",".join('"' + name + '"' for name in cols)
                marks = ",".join(["%s"] * len(cols))
                count = 0
                for source_row in src.execute(f'SELECT * FROM "{table}"'):
                    record = dict(source_row)
                    if table == "resumes" and record.get("storage_path"):
                        record["storage_path"] = migrate_object(record["storage_path"], "resumes", record["user_id"], record["id"])
                    if table == "jobs" and record.get("image_path"):
                        record["image_path"] = migrate_object(record["image_path"], "screenshots", record["user_id"], record["id"])
                    values = [record[name] for name in cols]
                    dst.execute(
                        f'INSERT INTO "{table}" ({quoted}) VALUES ({marks}) ON CONFLICT DO NOTHING',
                        values,
                    )
                    count += 1
                print(f"{table}: processed {count} rows")
            for table in ("usage_records", "usage_events"):
                dst.execute(
                    "SELECT setval(pg_get_serial_sequence(?, 'id'), "
                    "GREATEST(COALESCE((SELECT MAX(id) FROM " + table + "), 1), 1), true)",
                    (table,),
                )
    finally:
        src.close()
    print("Migration complete. Validate the deployed app before removing local backups.")

if __name__ == "__main__":
    main()
