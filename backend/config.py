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


def _resolve_data_dir() -> Path:
    raw = os.getenv("DATA_DIR", "").strip()
    if raw:
        p = Path(raw)
        return p if p.is_absolute() else (ROOT / p)
    return ROOT / "data"


DATA_DIR = _resolve_data_dir()
UPLOADS_DIR = (DATA_DIR / "uploads") if os.getenv("DATA_DIR", "").strip() else (ROOT / "uploads")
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
    raw = os.getenv("DATABASE_URL", "").strip()
    if raw.startswith("postgres://"):
        return "postgresql://" + raw[len("postgres://") :]
    return raw


def is_postgres() -> bool:
    return get_database_url().startswith("postgresql://")


def get_db_path() -> Path:
    db_url = get_database_url()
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
        path = DATA_DIR / path.name if os.getenv("DATA_DIR", "").strip() else (ROOT / path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def get_cors_origins() -> list[str]:
    defaults = [
        "https://apliora.agenticdatalabs.in",
        "https://agenticdatalabs.in",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ]
    raw = os.getenv("CORS_ORIGINS", "").strip()
    origins = [o.strip().rstrip("/") for o in raw.split(",") if o.strip()] if raw else list(defaults)
    for required in ("https://agenticdatalabs.in", os.getenv("APP_BASE_URL", "").strip().rstrip("/")):
        if required and required not in origins:
            origins.append(required)
    return origins


def get_storage_backend() -> str:
    return (os.getenv("STORAGE_BACKEND", "local").strip().lower() or "local")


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


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, str(default))))
    except ValueError:
        return default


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
    daily_ai_limit: int
    monthly_ai_limit: int
    max_batch_upload: int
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
        total_email_limit=20,
        daily_ai_limit=_env_int("FREE_DAILY_AI_CREDITS", 5),
        monthly_ai_limit=_env_int("FREE_MONTHLY_AI_CREDITS", 20),
        max_batch_upload=5,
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
        total_email_limit=45,
        daily_ai_limit=15,
        monthly_ai_limit=45,
        max_batch_upload=15,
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
        daily_email_limit=20,
        total_email_limit=150,
        daily_ai_limit=20,
        monthly_ai_limit=150,
        max_batch_upload=20,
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
        daily_email_limit=40,
        total_email_limit=500,
        daily_ai_limit=40,
        monthly_ai_limit=500,
        max_batch_upload=25,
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
            "daily_ai_limit": p.daily_ai_limit,
            "monthly_ai_limit": p.monthly_ai_limit,
            "max_batch_upload": p.max_batch_upload,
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
