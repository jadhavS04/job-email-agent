"""Dual-backend database layer supporting SQLite (local/tests) and PostgreSQL (Render production)."""
from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from . import config

SCHEMA_SQLITE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    account_status TEXT NOT NULL DEFAULT 'active',
    profile_text TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    revoked_at TEXT,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS password_resets (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_gmail_connections (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL UNIQUE,
    google_email TEXT NOT NULL DEFAULT '',
    encrypted_token TEXT NOT NULL,
    scopes TEXT NOT NULL DEFAULT 'https://www.googleapis.com/auth/gmail.send',
    connection_status TEXT NOT NULL DEFAULT 'connected',
    token_expiry TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS oauth_states (
    state TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    code_verifier TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS resumes (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    file_size INTEGER NOT NULL DEFAULT 0,
    parsed_text TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_resumes_user ON resumes(user_id);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT '',
    filename TEXT NOT NULL,
    image_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    company TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT '',
    recruiter_name TEXT NOT NULL DEFAULT '',
    recruiter_email TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    required_skills TEXT NOT NULL DEFAULT '[]',
    application_method TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'screenshot',
    extraction_status TEXT NOT NULL DEFAULT 'QUEUED',
    match_score INTEGER,
    missing_skills TEXT NOT NULL DEFAULT '[]',
    subject TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'QUEUED',
    error TEXT NOT NULL DEFAULT '',
    sent_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS applications (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    job_id TEXT NOT NULL UNIQUE,
    resume_id TEXT,
    match_score INTEGER,
    matching_skills TEXT NOT NULL DEFAULT '[]',
    missing_skills TEXT NOT NULL DEFAULT '[]',
    email_tone TEXT NOT NULL DEFAULT 'formal',
    email_subject TEXT NOT NULL DEFAULT '',
    email_body TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'QUEUED',
    error TEXT NOT NULL DEFAULT '',
    approved_at TEXT,
    sent_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE CASCADE,
    FOREIGN KEY(resume_id) REFERENCES resumes(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_apps_user_status ON applications(user_id, status);

CREATE TABLE IF NOT EXISTS email_deliveries (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    application_id TEXT NOT NULL,
    recipient_email TEXT NOT NULL DEFAULT '',
    gmail_message_id TEXT NOT NULL DEFAULT '',
    delivery_status TEXT NOT NULL,
    error_message TEXT NOT NULL DEFAULT '',
    attempt_number INTEGER NOT NULL DEFAULT 1,
    is_test INTEGER NOT NULL DEFAULT 0,
    sent_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY(application_id) REFERENCES applications(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_deliveries_app ON email_deliveries(application_id, created_at DESC);

CREATE TABLE IF NOT EXISTS subscriptions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    plan_id TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'razorpay',
    provider_order_id TEXT DEFAULT '',
    provider_payment_id TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    started_at TEXT NOT NULL,
    renewal_date TEXT,
    expires_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_subs_user_status ON subscriptions(user_id, status);

CREATE TABLE IF NOT EXISTS payments (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT '',
    plan TEXT NOT NULL DEFAULT 'free',
    plan_id TEXT NOT NULL DEFAULT 'free',
    amount INTEGER NOT NULL,
    currency TEXT NOT NULL DEFAULT 'INR',
    provider TEXT NOT NULL DEFAULT 'razorpay',
    payment_id TEXT DEFAULT '',
    signature TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'CREATED',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT '',
    promo_reward_id TEXT,
    discount_paise INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS webhook_events (
    event_id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    processed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS usage_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    job_id TEXT DEFAULT '',
    operation_type TEXT NOT NULL,
    ai_model TEXT NOT NULL DEFAULT '',
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_cost_usd REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_usage_user_op_date ON usage_records(user_id, operation_type, created_at);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS usage_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS promo_successes (
    job_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_promo_successes_user ON promo_successes(user_id, created_at);

CREATE TABLE IF NOT EXISTS promo_rewards (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL UNIQUE,
    email_snapshot TEXT NOT NULL,
    code_hash TEXT NOT NULL UNIQUE,
    encrypted_code TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'issued',
    issued_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    redeemed_at TEXT,
    redeemed_plan_id TEXT,
    order_id TEXT,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
"""

POST_MIGRATION_INDEXES = """
CREATE INDEX IF NOT EXISTS idx_jobs_user_created ON jobs(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_user_sha ON jobs(user_id, sha256);
CREATE INDEX IF NOT EXISTS idx_payments_user ON payments(user_id, created_at DESC);
"""

SCHEMA_POSTGRES = (
    SCHEMA_SQLITE
    .replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
    .replace("REAL NOT NULL DEFAULT 0.0", "DOUBLE PRECISION NOT NULL DEFAULT 0.0")
    + "\n"
    + POST_MIGRATION_INDEXES
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utcnow().isoformat()


def _translate_sql(sql: str) -> str:
    """Translate SQLite '?' placeholders to PostgreSQL '%s' outside string literals."""
    out: list[str] = []
    in_single = False
    for ch in sql:
        if ch == "'":
            in_single = not in_single
            out.append(ch)
        elif ch == "?" and not in_single:
            out.append("%s")
        else:
            out.append(ch)
    return "".join(out)


class CompatConnection:
    """Thin wrapper normalizing SQLite and psycopg3 connection interfaces."""

    def __init__(self, raw_con: Any, dialect: str) -> None:
        self._con = raw_con
        self.dialect = dialect

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> Any:
        if self.dialect == "postgres":
            translated = _translate_sql(sql)
            return self._con.execute(translated, params)
        return self._con.execute(sql, params)

    def executescript(self, script: str) -> None:
        if self.dialect == "postgres":
            for stmt in script.split(";"):
                s = stmt.strip()
                if s:
                    self._con.execute(s)
        else:
            self._con.executescript(script)


def _existing_columns_sqlite(con: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in con.execute(f"PRAGMA table_info({table})").fetchall()}


def _ensure_column_sqlite(con: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    if column not in _existing_columns_sqlite(con, table):
        con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


@contextmanager
def connect(db_path: Path | None = None) -> Iterator[CompatConnection]:
    if db_path is None and config.is_postgres():
        import psycopg
        from psycopg.rows import dict_row

        url = config.get_database_url()
        with closing(psycopg.connect(url, row_factory=dict_row, connect_timeout=10)) as raw:
            try:
                yield CompatConnection(raw, "postgres")
                raw.commit()
            except Exception:
                raw.rollback()
                raise
        return

    path = db_path or config.get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=30.0, check_same_thread=False)) as raw:
        raw.row_factory = sqlite3.Row
        raw.execute("PRAGMA foreign_keys=ON")
        raw.execute("PRAGMA journal_mode=WAL")
        try:
            yield CompatConnection(raw, "sqlite")
            raw.commit()
        except Exception:
            raw.rollback()
            raise


def begin_immediate(con: CompatConnection, lock_key: str) -> None:
    if con.dialect == "postgres":
        con.execute("SELECT pg_advisory_xact_lock(hashtext(CAST(? AS TEXT)))", (lock_key,))
    else:
        con.execute("BEGIN IMMEDIATE")


def ping(db_path: Path | None = None) -> dict[str, str]:
    with connect(db_path) as con:
        con.execute("SELECT 1").fetchone()
        return {"database": "ok", "dialect": con.dialect}


def init_db(db_path: Path | None = None) -> None:
    with connect(db_path) as con:
        if con.dialect == "postgres":
            con.executescript(SCHEMA_POSTGRES)
            con.execute("ALTER TABLE payments ADD COLUMN IF NOT EXISTS promo_reward_id TEXT")
            con.execute("ALTER TABLE payments ADD COLUMN IF NOT EXISTS discount_paise INTEGER NOT NULL DEFAULT 0")
        else:
            con.executescript(SCHEMA_SQLITE)
            raw = con._con
            _ensure_column_sqlite(raw, "jobs", "user_id", "TEXT NOT NULL DEFAULT ''")
            _ensure_column_sqlite(raw, "jobs", "required_skills", "TEXT NOT NULL DEFAULT '[]'")
            _ensure_column_sqlite(raw, "jobs", "application_method", "TEXT NOT NULL DEFAULT ''")
            _ensure_column_sqlite(raw, "jobs", "source", "TEXT NOT NULL DEFAULT 'screenshot'")
            _ensure_column_sqlite(raw, "jobs", "extraction_status", "TEXT NOT NULL DEFAULT 'QUEUED'")

            _ensure_column_sqlite(raw, "payments", "user_id", "TEXT NOT NULL DEFAULT ''")
            _ensure_column_sqlite(raw, "payments", "plan_id", "TEXT NOT NULL DEFAULT 'free'")
            _ensure_column_sqlite(raw, "payments", "currency", "TEXT NOT NULL DEFAULT 'INR'")
            _ensure_column_sqlite(raw, "payments", "provider", "TEXT NOT NULL DEFAULT 'razorpay'")
            _ensure_column_sqlite(raw, "payments", "payment_id", "TEXT DEFAULT ''")
            _ensure_column_sqlite(raw, "payments", "signature", "TEXT DEFAULT ''")
            _ensure_column_sqlite(raw, "payments", "updated_at", "TEXT NOT NULL DEFAULT ''")
            _ensure_column_sqlite(raw, "payments", "promo_reward_id", "TEXT")
            _ensure_column_sqlite(raw, "payments", "discount_paise", "INTEGER NOT NULL DEFAULT 0")

            con.executescript(POST_MIGRATION_INDEXES)

        now_iso = iso_now()
        con.execute(
            "INSERT INTO schema_migrations(version, name, applied_at) VALUES(?,?,?) ON CONFLICT(version) DO NOTHING",
            (1, "initial_saas_schema", now_iso),
        )
        # Recover interrupted send or background extraction jobs cleanly on startup
        con.execute(
            "UPDATE applications SET status='DELIVERY_UNCERTAIN', "
            "error='Server restarted during Gmail send. Verify Sent folder before retrying.', "
            "updated_at=? WHERE status='SENDING'",
            (now_iso,),
        )
        con.execute(
            "UPDATE applications SET status='FAILED', "
            "error='Server restarted during background AI processing. Click Retry Processing.', "
            "updated_at=? WHERE status IN ('QUEUED', 'EXTRACTING', 'GENERATING')",
            (now_iso,),
        )
        con.execute(
            "UPDATE jobs SET extraction_status='FAILED', status='FAILED', "
            "error='Server restarted during background AI processing. Click Retry Processing.', "
            "updated_at=? WHERE status IN ('QUEUED', 'EXTRACTING', 'GENERATING')",
            (now_iso,),
        )
