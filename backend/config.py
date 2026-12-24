"""Centralized application configuration and configurable subscription plans."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
UPLOADS_DIR = ROOT / "uploads"
RESUMES_DIR = DATA_DIR / "resumes"
DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
RESUMES_DIR.mkdir(parents=True, exist_ok=True)

_EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(48)


def get_app_env() -> str:
    return os.getenv("APP_ENV", "development").strip().lower() or "development"


def get_secret_key() -> str:
    key = (os.getenv("SECRET_KEY") or os.getenv("APP_SECRET") or "").strip()
    if key and key != "replace-with-a-long-random-secret":
        return key
    if get_app_env() == "production":
        raise RuntimeError("SECRET_KEY must be configured in production.")
    return _EPHEMERAL_DEV_SECRET


def get_database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if not url.startswith(("postgres://", "postgresql://")):
        raise RuntimeError("DATABASE_URL must be a PostgreSQL connection string.")
    if "sslmode=" not in url:
        url += ("&" if "?" in url else "?") + "sslmode=require"
    return url


def get_db_backend() -> str:
    url = os.getenv("DATABASE_URL", "").strip().lower()
    return "postgres" if url.startswith(("postgres://", "postgresql://")) else "sqlite"


def get_db_path() -> Path:
    db_url = os.getenv("DATABASE_URL", "").strip()
    if db_url.startswith(("postgres://", "postgresql://")):
        raw_path = os.getenv("DATABASE_PATH", "data/job_agent.sqlite3").strip() or "data/job_agent.sqlite3"
        path = Path(raw_path)
        return path if path.is_absolute() else ROOT / path
    if db_url.startswith("sqlite:///"):
        raw = db_url[len("sqlite:///"):]
        path = Path(raw)
        if not path.is_absolute():
            path = ROOT / path
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    raw_path = os.getenv("DATABASE_PATH", "data/job_agent.sqlite3").strip() or "data/job_agent.sqlite3"
    path = Path(raw_path)
    if not path.is_absolute():
        path = ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def is_dry_run() -> bool:
    """Fail closed: DRY_RUN stays true unless explicitly configured as 'false'."""
    return os.getenv("DRY_RUN", "true").strip().lower() != "false"


def is_autopilot_enabled() -> bool:
    """Human approval is mandatory; unattended autopilot sending is disabled."""
    return False


def max_upload_bytes() -> int:
    try:
        mb = int(os.getenv("MAX_UPLOAD_MB", "12"))
    except ValueError:
        mb = 12
    return max(1, mb) * 1024 * 1024


def max_resume_bytes() -> int:
    try:
        mb = int(os.getenv("MAX_RESUME_MB", "5"))
    except ValueError:
        mb = 5
    return max(1, mb) * 1024 * 1024


def monthly_spend_cap_usd() -> float:
    try:
        return max(0.0, float(os.getenv("AI_MONTHLY_SPEND_CAP_USD", "20.0")))
    except ValueError:
        return 20.0


def free_model_id() -> str:
    return os.getenv("GEMINI_FREE_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"


def paid_model_id() -> str:
    return os.getenv("GEMINI_PAID_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash"


@dataclass(frozen=True)
class PlanConfig:
    id: str
    name: str
    price_inr: int
    amount_paise: int
    billing_label: str
    duration_days: int | None
    daily_email_limit: int
    total_email_limit: int
    resume_limit: int | None
    allowed_tones: tuple[str, ...]
    history_limit: int | None
    history_days: int | None
    csv_export: bool
    scheduled_send: bool
    branding_footer: bool
    model_tier: str
    match_detail: str
    promo_price_inr: int = 0
    promo_amount_paise: int = 0


PLANS: dict[str, PlanConfig] = {
    "free": PlanConfig(
        id="free",
        name="Free Starter",
        price_inr=0,
        amount_paise=0,
        billing_label="Free",
        duration_days=None,
        daily_email_limit=5,
        total_email_limit=150,
        resume_limit=1,
        allowed_tones=("formal",),
        history_limit=10,
        history_days=None,
        csv_export=False,
        scheduled_send=False,
        branding_footer=True,
        model_tier="free",
        match_detail="basic",
    ),
    "sprint": PlanConfig(
        id="sprint",
        name="Sprint Pass",
        price_inr=79,
        amount_paise=7900,
        billing_label="₹79 / 7 days",
        duration_days=7,
        daily_email_limit=15,
        total_email_limit=60,
        resume_limit=2,
        allowed_tones=("formal", "startup", "direct"),
        history_limit=None,
        history_days=7,
        csv_export=False,
        scheduled_send=False,
        branding_footer=False,
        model_tier="paid",
        match_detail="full",
        promo_price_inr=49,
        promo_amount_paise=4900,
    ),
    "job_seeker": PlanConfig(
        id="job_seeker",
        name="Job Seeker Pass",
        price_inr=149,
        amount_paise=14900,
        billing_label="₹149 / month",
        duration_days=30,
        daily_email_limit=30,
        total_email_limit=400,
        resume_limit=3,
        allowed_tones=("formal", "startup", "direct"),
        history_limit=None,
        history_days=None,
        csv_export=False,
        scheduled_send=False,
        branding_footer=False,
        model_tier="paid",
        match_detail="skills",
        promo_price_inr=99,
        promo_amount_paise=9900,
    ),
    "pro": PlanConfig(
        id="pro",
        name="Pro Career Agent",
        price_inr=349,
        amount_paise=34900,
        billing_label="₹349 / month",
        duration_days=30,
        daily_email_limit=100,
        total_email_limit=1200,
        resume_limit=None,
        allowed_tones=("formal", "startup", "direct", "custom"),
        history_limit=None,
        history_days=None,
        csv_export=True,
        scheduled_send=True,
        branding_footer=False,
        model_tier="paid",
        match_detail="keyword_gap",
        promo_price_inr=249,
        promo_amount_paise=24900,
    ),
}


def serialize_plans() -> dict[str, dict[str, Any]]:
    return {
        pid: {
            "id": p.id,
            "name": p.name,
            "price_inr": p.price_inr,
            "amount_paise": p.amount_paise,
            "billing_label": p.billing_label,
            "duration_days": p.duration_days,
            "daily": p.daily_email_limit,
            "monthly": p.total_email_limit,
            "resume_limit": p.resume_limit,
            "allowed_tones": list(p.allowed_tones),
            "history_limit": p.history_limit,
            "history_days": p.history_days,
            "csv_export": p.csv_export,
            "scheduled_send": p.scheduled_send,
            "branding_footer": p.branding_footer,
            "model_tier": p.model_tier,
            "match_detail": p.match_detail,
            "promo_price_inr": p.promo_price_inr,
            "promo_amount_paise": p.promo_amount_paise,
        }
        for pid, p in PLANS.items()
    }
