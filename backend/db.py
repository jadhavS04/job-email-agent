"""SQLite persistence with clean connection closing and multi-user SaaS migrations."""
from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from . import config


class PostgresConnection:
    """Compatibility adapter for existing qmark-parameterized application SQL."""
    def __init__(self, raw):
        self.raw = raw

    def execute(self, query: str, params=()):
        ignore_conflict = "INSERT OR IGNORE INTO" in query.upper()
        query = query.replace("INSERT OR IGNORE INTO", "INSERT INTO").replace("insert or ignore into", "INSERT INTO")
        query = query.replace("?", "%s")
        if ignore_conflict:
            query = query.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
        return self.raw.execute(query, params or ())

    def executescript(self, script: str):
        for statement in script.split(";"):
            if statement.strip():
                self.execute(statement)

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()


SCHEMA = """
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
CREATE INDEX IF NOT EXISTS idx_jobs_user_created ON jobs(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_user_sha ON jobs(user_id, sha256);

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
    updated_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_payments_user ON payments(user_id, created_at DESC);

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


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utcnow().isoformat()


def _existing_columns(con, table: str) -> set[str]:
    if isinstance(con, PostgresConnection):
        rows = con.execute(
            "SELECT column_name AS name FROM information_schema.columns "
            "WHERE table_schema=current_schema() AND table_name=?",
            (table,),
        ).fetchall()
        return {row["name"] for row in rows}
    return {row["name"] for row in con.execute(f"PRAGMA table_info({table})").fetchall()}


def _ensure_column(con: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    if column not in _existing_columns(con, table):
        con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


@contextmanager
def connect(db_path: Path | None = None):
    # An explicit path always selects SQLite (tests and migration source only).
    if db_path is None and config.get_db_backend() == "postgres":
        import psycopg
        from psycopg.rows import dict_row
        raw = psycopg.connect(config.get_database_url(), row_factory=dict_row, connect_timeout=15)
        con = PostgresConnection(raw)
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
        return

    path = db_path or config.get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=30.0, check_same_thread=False)) as con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA journal_mode=WAL")
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise


def init_db(db_path: Path | None = None) -> None:
    with connect(db_path) as con:
        schema = SCHEMA.replace('INTEGER PRIMARY KEY AUTOINCREMENT', 'BIGSERIAL PRIMARY KEY') if isinstance(con, PostgresConnection) else SCHEMA
        con.executescript(schema)
        # Non-destructive column upgrades for pre-existing local SQLite databases
        _ensure_column(con, "jobs", "user_id", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(con, "jobs", "required_skills", "TEXT NOT NULL DEFAULT '[]'")
        _ensure_column(con, "jobs", "application_method", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(con, "jobs", "source", "TEXT NOT NULL DEFAULT 'screenshot'")
        _ensure_column(con, "jobs", "extraction_status", "TEXT NOT NULL DEFAULT 'QUEUED'")

        _ensure_column(con, "payments", "user_id", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(con, "payments", "plan_id", "TEXT NOT NULL DEFAULT 'free'")
        _ensure_column(con, "payments", "currency", "TEXT NOT NULL DEFAULT 'INR'")
        _ensure_column(con, "payments", "provider", "TEXT NOT NULL DEFAULT 'razorpay'")
        _ensure_column(con, "payments", "payment_id", "TEXT DEFAULT ''")
        _ensure_column(con, "payments", "signature", "TEXT DEFAULT ''")
        _ensure_column(con, "payments", "updated_at", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(con, "payments", "promo_reward_id", "TEXT")
        _ensure_column(con, "payments", "discount_paise", "INTEGER NOT NULL DEFAULT 0")

        con.execute(
            "UPDATE applications SET status='DELIVERY_UNCERTAIN', "
            "error='Server restarted during Gmail send. Verify Sent folder before retrying.', "
            "updated_at=? WHERE status='SENDING'",
            (iso_now(),),
        )
