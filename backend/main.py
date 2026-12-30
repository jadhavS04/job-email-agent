"""FastAPI application entrypoint for the multi-user Job Email Agent SaaS."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import mimetypes
import os
import secrets
import time
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ai_router, billing, config, db, gmail_service, mailer, security, storage

logger = logging.getLogger("job_email_agent")
if not logger.handlers:
    logging.basicConfig(level=logging.INFO, format="%(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="Apliora AI — Agentic Data Labs", version="2.1.0", lifespan=lifespan)


@app.middleware("http")
async def observability_and_security_headers(request: Request, call_next):
    request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex[:12]
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.exception(json.dumps({"event": "request_error", "request_id": request_id, "method": request.method, "path": request.url.path, "duration_ms": duration_ms}))
        response = JSONResponse(status_code=500, content={"detail": "Internal server error."})
    duration_ms = round((time.perf_counter() - start) * 1000, 2)
    response.headers["X-Request-Id"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if not request.url.path.startswith("/assets"):
        logger.info(json.dumps({"event": "http_request", "request_id": request_id, "method": request.method, "path": request.url.path, "status": response.status_code, "duration_ms": duration_ms}))
    return response


# Register CORSMiddleware last so it is outermost and attaches CORS headers even on error responses.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.get_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


# ---------- Pydantic schemas ----------

class RegisterPayload(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class LoginPayload(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class PasswordResetRequestPayload(BaseModel):
    email: str = Field(min_length=5, max_length=254)


class PasswordResetConfirmPayload(BaseModel):
    token: str = Field(min_length=10, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class ProfilePayload(BaseModel):
    profile: str = Field(max_length=20000)


class JobDetailsUpdate(BaseModel):
    company: str = Field(default="", max_length=200)
    role: str = Field(default="", max_length=200)
    location: str = Field(default="", max_length=200)
    recruiter_name: str = Field(default="", max_length=120)
    recruiter_email: str = Field(default="", max_length=254)
    description: str = Field(default="", max_length=12000)
    resume_id: str | None = Field(default=None, max_length=64)
    email_tone: str | None = Field(default=None, max_length=32)


class DraftUpdate(BaseModel):
    recruiter_email: str = Field(max_length=254)
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=12000)
    resume_id: str | None = Field(default=None, max_length=64)
    company: str | None = Field(default=None, max_length=200)
    role: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)


class RedraftPayload(BaseModel):
    resume_id: str | None = Field(default=None, max_length=64)
    tone: str | None = Field(default=None, max_length=32)


class ResolveUncertainPayload(BaseModel):
    outcome: str = Field(pattern="^(sent|retry)$")


# ---------- Helpers ----------

def _client_ip(request: Request) -> str:
    xff = request.headers.get("X-Forwarded-For", "").strip()
    if xff:
        return xff.split(",")[0].strip() or "unknown"
    return (request.client.host if request.client else "unknown") or "unknown"


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=security.SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=(config.get_app_env() == "production"),
        max_age=security.SESSION_TTL_DAYS * 86400,
        path="/",
    )


def _safe_json_list(raw: str | None) -> list[str]:
    try:
        val = json.loads(raw or "[]")
        return val if isinstance(val, list) else []
    except json.JSONDecodeError:
        return []


def _serialize_job(row: Any, deliveries: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    item = dict(row)
    item.pop("image_path", None)
    item["required_skills"] = _safe_json_list(item.get("required_skills"))
    item["matching_skills"] = _safe_json_list(item.get("matching_skills"))
    item["missing_skills"] = _safe_json_list(item.get("missing_skills"))
    item["image_url"] = f"/api/jobs/{item['id']}/screenshot"
    if deliveries is not None:
        item["deliveries"] = deliveries
    return item


def _load_user_job(user_id: str, job_id: str) -> dict[str, Any]:
    with db.connect() as con:
        row = con.execute(
            """
            SELECT j.id, j.user_id, j.filename, j.image_path, j.sha256, j.company, j.role,
                   j.recruiter_name, j.recruiter_email, j.location, j.description,
                   j.required_skills, j.application_method, j.source, j.extraction_status,
                   a.id AS application_id, a.resume_id, a.match_score, a.matching_skills,
                   a.missing_skills, a.email_tone, a.email_subject AS subject,
                   a.email_body AS body, a.status, a.error, a.approved_at, a.sent_at,
                   j.created_at, a.updated_at, r.filename AS resume_filename
            FROM jobs j
            JOIN applications a ON a.job_id = j.id
            LEFT JOIN resumes r ON r.id = a.resume_id
            WHERE j.id=? AND j.user_id=?
            """,
            (job_id, user_id),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Application not found.")
        deliveries = [
            dict(d)
            for d in con.execute(
                "SELECT id, recipient_email, gmail_message_id, delivery_status, error_message, attempt_number, is_test, sent_at, created_at "
                "FROM email_deliveries WHERE application_id=? AND user_id=? ORDER BY created_at DESC LIMIT 10",
                (row["application_id"], user_id),
            ).fetchall()
        ]
    return _serialize_job(row, deliveries=deliveries)


# ---------- Health & Public Metadata ----------

@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "apliora",
        "brand": "Apliora",
        "parent_company": "Agentic Data Labs",
        "version": "2.1.0",
        "dry_run": config.is_dry_run(),
        "autopilot_enabled": config.is_autopilot_enabled(),
    }


@app.get("/api/ready")
def readiness() -> dict[str, Any]:
    try:
        db_status = db.ping()
    except Exception as exc:
        raise HTTPException(503, f"Database unavailable: {str(exc)[:120]}") from exc
    return {
        "status": "ready",
        "database": db_status["database"],
        "dialect": db_status["dialect"],
        "storage": config.get_storage_backend(),
        "storage_configured": storage.is_configured(),
        "env": config.get_app_env(),
        "dry_run": config.is_dry_run(),
        "autopilot_enabled": config.is_autopilot_enabled(),
        "gemini_configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
    }


@app.get("/api/automation")
def automation() -> dict[str, Any]:
    return {
        "enabled": config.is_autopilot_enabled(),
        "dry_run": config.is_dry_run(),
        "approval_required": True,
        "note": "Human approval is mandatory for every email. Unattended sending is permanently disabled.",
    }


@app.get("/api/plans")
def get_plans(request: Request) -> dict[str, Any]:
    current_plan = "free"
    token = security.resolve_token_from_request(
        request.headers.get("authorization"),
        request.cookies.get(security.SESSION_COOKIE_NAME),
    )
    if token:
        try:
            user = security.get_current_user(request, authorization=f"Bearer {token}", jea_session=None)
            current_plan = billing.get_user_plan_id(user["id"])
        except HTTPException:
            pass
    return {"current_plan": current_plan, "plans": config.serialize_plans()}


# ---------- Auth Routes ----------

@app.post("/api/auth/register")
def register(payload: RegisterPayload, request: Request, response: Response) -> dict[str, Any]:
    security.rate_limiter.check(f"register:{_client_ip(request)}", limit=10, window_seconds=300)
    email = payload.email.strip().lower()
    if not ai_router.EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email address.")
    name = payload.name.strip()
    if len(name) < 2:
        raise HTTPException(400, "Enter your full name.")

    user_id = str(uuid.uuid4())
    now_iso = db.iso_now()
    pw_hash = security.hash_password(payload.password)

    with db.connect() as con:
        existing = con.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
        if existing:
            raise HTTPException(409, "An account with this email already exists.")
        con.execute(
            "INSERT INTO users(id, name, email, password_hash, account_status, profile_text, created_at, updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (user_id, name, email, pw_hash, "active", "", now_iso, now_iso),
        )

    token, expires_at = security.create_session(user_id)
    _set_session_cookie(response, token)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires_at,
        "user": {"id": user_id, "name": name, "email": email, "account_status": "active"},
    }


@app.post("/api/auth/login")
def login(payload: LoginPayload, request: Request, response: Response) -> dict[str, Any]:
    security.rate_limiter.check(f"login:{_client_ip(request)}", limit=20, window_seconds=300)
    email = payload.email.strip().lower()
    with db.connect() as con:
        row = con.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not row or not security.verify_password(payload.password, row["password_hash"]):
        raise HTTPException(401, "Invalid email or password.")
    if row["account_status"] != "active":
        raise HTTPException(403, "Account is disabled.")

    token, expires_at = security.create_session(row["id"])
    _set_session_cookie(response, token)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires_at,
        "user": {
            "id": row["id"],
            "name": row["name"],
            "email": row["email"],
            "account_status": row["account_status"],
        },
    }


@app.post("/api/auth/logout")
def logout(request: Request, response: Response) -> dict[str, bool]:
    token = security.resolve_token_from_request(
        request.headers.get("authorization"),
        request.cookies.get(security.SESSION_COOKIE_NAME),
    )
    security.revoke_session(token)
    response.delete_cookie(security.SESSION_COOKIE_NAME, path="/")
    return {"logged_out": True}


@app.get("/api/auth/me")
def me(user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, Any]:
    usage = billing.get_user_usage(user["id"])
    return {
        "user": {
            "id": user["id"],
            "name": user["name"],
            "email": user["email"],
            "account_status": user["account_status"],
            "created_at": user["created_at"],
        },
        "usage": usage,
    }


@app.post("/api/auth/password-reset/request")
def request_password_reset(payload: PasswordResetRequestPayload, request: Request) -> dict[str, Any]:
    security.rate_limiter.check(f"pwreset:{_client_ip(request)}", limit=10, window_seconds=300)
    email = payload.email.strip().lower()
    with db.connect() as con:
        user = con.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
        if not user:
            return {"requested": True, "message": "If an account exists, a reset token has been generated."}
        raw_token = secrets.token_urlsafe(24)
        expires = (db.utcnow() + timedelta(minutes=security.RESET_TTL_MINUTES)).isoformat()
        con.execute(
            "INSERT INTO password_resets(id, user_id, token_hash, expires_at, created_at) VALUES(?,?,?,?,?)",
            (str(uuid.uuid4()), user["id"], security.hash_token(raw_token), expires, db.iso_now()),
        )
    base_url = os.getenv("APP_BASE_URL", "http://127.0.0.1:8000").strip() or "http://127.0.0.1:8000"
    emailed = mailer.send_password_reset_email(email, raw_token, base_url)
    result: dict[str, Any] = {
        "requested": True,
        "email_sent": emailed,
        "message": "Password reset instructions sent." if emailed else "Password reset token generated.",
    }
    if config.get_app_env() != "production":
        result["dev_reset_token"] = raw_token
    return result


@app.post("/api/auth/password-reset/confirm")
def confirm_password_reset(payload: PasswordResetConfirmPayload) -> dict[str, bool]:
    now_iso = db.iso_now()
    token_hash = security.hash_token(payload.token.strip())
    with db.connect() as con:
        row = con.execute("SELECT * FROM password_resets WHERE token_hash=?", (token_hash,)).fetchone()
        if not row or row["used_at"] is not None or row["expires_at"] <= now_iso:
            raise HTTPException(400, "Reset token is invalid or expired.")
        new_hash = security.hash_password(payload.new_password)
        con.execute("UPDATE users SET password_hash=?, updated_at=? WHERE id=?", (new_hash, now_iso, row["user_id"]))
        con.execute("UPDATE password_resets SET used_at=? WHERE id=?", (now_iso, row["id"]))
        con.execute("UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now_iso, row["user_id"]))
    return {"password_updated": True}


# ---------- Profile & Resumes ----------

@app.get("/api/profile")
def get_profile(user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, str]:
    return {"profile": user.get("profile_text", "")}


@app.put("/api/profile")
def save_profile(payload: ProfilePayload, user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, bool]:
    text = payload.profile[:20000]
    with db.connect() as con:
        con.execute("UPDATE users SET profile_text=?, updated_at=? WHERE id=?", (text, db.iso_now(), user["id"]))
    return {"saved": True}


@app.get("/api/resumes")
def list_resumes(user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, Any]:
    with db.connect() as con:
        rows = con.execute(
            "SELECT id, filename, file_size, parsed_text, is_active, created_at FROM resumes WHERE user_id=? ORDER BY is_active DESC, created_at DESC",
            (user["id"],),
        ).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["preview_text"] = (d.pop("parsed_text", "") or "")[:600]
        d["is_active"] = bool(d["is_active"])
        d["preview_url"] = f"/api/resumes/{d['id']}/preview"
        items.append(d)
    plan = billing.get_user_plan(user["id"])
    return {"items": items, "resume_limit": plan.resume_limit}


@app.post("/api/resumes")
async def upload_resume(
    file: UploadFile = File(...),
    user: dict[str, Any] = Depends(security.get_current_user),
) -> dict[str, Any]:
    billing.enforce_resume_quota(user["id"])
    content = await file.read()
    try:
        parsed_text = security.validate_and_parse_pdf(content)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    resume_id = str(uuid.uuid4())
    safe_name = Path(file.filename or "resume.pdf").name
    if not safe_name.lower().endswith(".pdf"):
        safe_name = f"{safe_name}.pdf"
    try:
        storage_ref = storage.save_bytes("resumes", user["id"], f"{resume_id}.pdf", content, "application/pdf")
    except Exception as exc:
        logger.exception("Resume storage upload failed")
        raise HTTPException(503, f"File storage error: {str(exc)[:240]}") from exc

    now_iso = db.iso_now()
    with db.connect() as con:
        con.execute("UPDATE resumes SET is_active=0 WHERE user_id=?", (user["id"],))
        con.execute(
            "INSERT INTO resumes(id, user_id, filename, storage_path, file_size, parsed_text, is_active, created_at) "
            "VALUES(?,?,?,?,?,?,1,?)",
            (resume_id, user["id"], safe_name[:180], storage_ref, len(content), parsed_text, now_iso),
        )
    return {
        "id": resume_id,
        "filename": safe_name[:180],
        "file_size": len(content),
        "is_active": True,
        "preview_text": parsed_text[:600],
        "preview_url": f"/api/resumes/{resume_id}/preview",
    }


@app.post("/api/resumes/{resume_id}/activate")
def activate_resume(resume_id: str, user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, bool]:
    with db.connect() as con:
        row = con.execute("SELECT id FROM resumes WHERE id=? AND user_id=?", (resume_id, user["id"])).fetchone()
        if not row:
            raise HTTPException(404, "Resume not found.")
        con.execute("UPDATE resumes SET is_active=0 WHERE user_id=?", (user["id"],))
        con.execute("UPDATE resumes SET is_active=1 WHERE id=? AND user_id=?", (resume_id, user["id"]))
    return {"activated": True}


@app.get("/api/resumes/{resume_id}/preview")
def preview_resume(resume_id: str, user: dict[str, Any] = Depends(security.get_current_user)):
    with db.connect() as con:
        row = con.execute("SELECT filename, storage_path FROM resumes WHERE id=? AND user_id=?", (resume_id, user["id"])).fetchone()
    if not row:
        raise HTTPException(404, "Resume not found.")
    try:
        pdf_bytes = storage.read_bytes(row["storage_path"])
    except FileNotFoundError as exc:
        raise HTTPException(404, "Resume file missing from storage.") from exc
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{row["filename"]}"'},
    )


@app.delete("/api/resumes/{resume_id}")
def delete_resume(resume_id: str, user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, bool]:
    with db.connect() as con:
        row = con.execute("SELECT storage_path FROM resumes WHERE id=? AND user_id=?", (resume_id, user["id"])).fetchone()
        if not row:
            raise HTTPException(404, "Resume not found.")
        con.execute("DELETE FROM resumes WHERE id=? AND user_id=?", (resume_id, user["id"]))
    storage.delete_object(row["storage_path"])
    return {"deleted": True}


# ---------- Model, Usage, Analytics ----------

@app.get("/api/model")
def model_info(user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, Any]:
    plan_id = billing.get_user_plan_id(user["id"])
    tier, model = ai_router.model_for_plan(plan_id)
    return {
        "provider": "Google Gemini",
        "plan": plan_id,
        "tier": tier,
        "model": model,
        "gemini_configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
    }


@app.get("/api/usage")
def usage(user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, Any]:
    return billing.get_user_usage(user["id"])


@app.get("/api/analytics")
def analytics(user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, Any]:
    user_id = user["id"]
    with db.connect() as con:
        apps = con.execute(
            """
            SELECT a.status, a.match_score, j.company, j.role, a.created_at
            FROM applications a
            JOIN jobs j ON j.id = a.job_id
            WHERE a.user_id=?
            """,
            (user_id,),
        ).fetchall()
    status_counts: dict[str, int] = {}
    company_counts: dict[str, int] = {}
    role_counts: dict[str, int] = {}
    scores: list[int] = []
    for row in apps:
        st = row["status"]
        status_counts[st] = status_counts.get(st, 0) + 1
        if row["company"]:
            company_counts[row["company"]] = company_counts.get(row["company"], 0) + 1
        if row["role"]:
            role_counts[row["role"]] = role_counts.get(row["role"], 0) + 1
        if row["match_score"] is not None:
            scores.append(int(row["match_score"]))

    top_companies = [{"name": k, "count": v} for k, v in sorted(company_counts.items(), key=lambda x: -x[1])[:8]]
    top_roles = [{"name": k, "count": v} for k, v in sorted(role_counts.items(), key=lambda x: -x[1])[:8]]
    return {
        "total_jobs": len(apps),
        "sent": status_counts.get("SENT", 0),
        "failed": status_counts.get("FAILED", 0) + status_counts.get("DELIVERY_UNCERTAIN", 0),
        "ready": status_counts.get("READY_FOR_REVIEW", 0),
        "needs_review": status_counts.get("NEEDS_REVIEW", 0),
        "average_match_score": round(sum(scores) / len(scores), 1) if scores else None,
        "status_breakdown": status_counts,
        "top_companies": top_companies,
        "top_roles": top_roles,
        "usage": billing.get_user_usage(user_id),
    }


# ---------- Screenshot Intake, Jobs & Applications ----------

@app.post("/api/screenshots")
async def upload_screenshots(
    request: Request,
    background: BackgroundTasks,
    files: list[UploadFile] = File(...),
    resume_id: str | None = Form(default=None),
    tone: str = Form(default="formal"),
    user: dict[str, Any] = Depends(security.get_current_user),
) -> dict[str, Any]:
    security.rate_limiter.check(f"upload:{user['id']}", limit=30, window_seconds=300)
    plan = billing.enforce_processing_quota(user["id"])
    selected_tone = tone if tone in plan.allowed_tones else plan.allowed_tones[0]

    accepted, skipped = [], []

    for idx, file in enumerate(files):
        if idx >= plan.max_batch_upload:
            skipped.append({
                "filename": file.filename,
                "reason": f"Batch limit reached ({plan.max_batch_upload} files per upload on {plan.name}).",
            })
            continue
        content = await file.read()
        try:
            ext, mime = security.validate_image_upload(file.filename, content)
        except ValueError as exc:
            skipped.append({"filename": file.filename, "reason": str(exc)})
            continue

        digest = hashlib.sha256(content).hexdigest()
        with db.connect() as con:
            existing = con.execute(
                """
                SELECT j.id, a.status FROM jobs j
                JOIN applications a ON a.job_id = j.id
                WHERE j.user_id=? AND j.sha256=?
                ORDER BY j.created_at DESC LIMIT 1
                """,
                (user["id"], digest),
            ).fetchone()
        if existing and existing["status"] not in {"FAILED", "SKIPPED"}:
            skipped.append({
                "filename": file.filename,
                "reason": f"Duplicate screenshot already in tracker (status: {existing['status']}).",
                "existing_job_id": existing["id"],
            })
            continue

        target_job_id = existing["id"] if (existing and existing["status"] in {"FAILED", "SKIPPED"}) else str(uuid.uuid4())
        if existing and existing["status"] in {"FAILED", "SKIPPED"}:
            try:
                billing.reserve_ai_credit(user["id"], target_job_id, reason="extract")
            except HTTPException as exc:
                skipped.append({"filename": file.filename, "reason": exc.detail})
                continue
            # Reuse existing job record instead of creating a duplicate row on retry
            now_iso = db.iso_now()
            with db.connect() as con:
                con.execute("UPDATE jobs SET extraction_status='QUEUED', status='QUEUED', error='', updated_at=? WHERE id=?", (now_iso, target_job_id))
                con.execute("UPDATE applications SET status='QUEUED', error='', email_tone=?, updated_at=? WHERE job_id=? AND user_id=?", (selected_tone, now_iso, target_job_id, user["id"]))
            accepted.append({"id": target_job_id, "filename": file.filename, "status": "QUEUED", "retried": True})
            background.add_task(ai_router.process_job_pipeline, target_job_id, user["id"], resume_id, selected_tone)
            continue

        try:
            storage_ref = storage.save_bytes("uploads", user["id"], f"{target_job_id}{ext}", content, mime)
        except Exception as exc:
            logger.exception("Screenshot storage upload failed")
            raise HTTPException(503, f"File storage error: {str(exc)[:240]}") from exc

        try:
            billing.reserve_ai_credit(user["id"], target_job_id, reason="extract")
        except HTTPException as exc:
            storage.delete_object(storage_ref)
            skipped.append({"filename": file.filename, "reason": exc.detail})
            continue

        app_id = str(uuid.uuid4())
        now_iso = db.iso_now()

        with db.connect() as con:
            con.execute(
                """
                INSERT INTO jobs(id, user_id, filename, image_path, sha256, source, extraction_status, status, created_at, updated_at)
                VALUES(?,?,?,?,?,'screenshot','QUEUED','QUEUED',?,?)
                """,
                (target_job_id, user["id"], Path(file.filename or f"{target_job_id}{ext}").name[:180], storage_ref, digest, now_iso, now_iso),
            )
            con.execute(
                """
                INSERT INTO applications(id, user_id, job_id, resume_id, email_tone, status, created_at, updated_at)
                VALUES(?,?,?,?,?,'QUEUED',?,?)
                """,
                (app_id, user["id"], target_job_id, resume_id, selected_tone, now_iso, now_iso),
            )
        accepted.append({"id": target_job_id, "filename": file.filename, "status": "QUEUED"})
        background.add_task(ai_router.process_job_pipeline, target_job_id, user["id"], resume_id, selected_tone)

    if not accepted and not skipped:
        raise HTTPException(400, "No files received.")
    return {"uploaded": len(accepted), "items": accepted, "skipped": skipped}


@app.get("/api/jobs")
def list_jobs(
    status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    user: dict[str, Any] = Depends(security.get_current_user),
) -> dict[str, Any]:
    plan = billing.get_user_plan(user["id"])
    clauses = ["j.user_id=?"]
    params: list[Any] = [user["id"]]

    if status and status != "ALL":
        clauses.append("a.status=?")
        params.append(status)
    if search and search.strip():
        q = f"%{search.strip().lower()}%"
        clauses.append("(lower(j.company) LIKE ? OR lower(j.role) LIKE ? OR lower(j.recruiter_email) LIKE ? OR lower(j.filename) LIKE ?)")
        params.extend([q, q, q, q])
    if date_from:
        clauses.append("j.created_at>=?")
        params.append(date_from)
    if date_to:
        clauses.append("j.created_at<=?")
        params.append(date_to + "T23:59:59.999999+00:00" if len(date_to) == 10 else date_to)

    if plan.history_days is not None:
        cutoff = (db.utcnow() - timedelta(days=plan.history_days)).isoformat()
        clauses.append("j.created_at>=?")
        params.append(cutoff)

    limit = plan.history_limit if plan.history_limit is not None else 300
    where_sql = " AND ".join(clauses)

    with db.connect() as con:
        rows = con.execute(
            f"""
            SELECT j.id, j.user_id, j.filename, j.image_path, j.sha256, j.company, j.role,
                   j.recruiter_name, j.recruiter_email, j.location, j.description,
                   j.required_skills, j.application_method, j.source, j.extraction_status,
                   a.id AS application_id, a.resume_id, a.match_score, a.matching_skills,
                   a.missing_skills, a.email_tone, a.email_subject AS subject,
                   a.email_body AS body, a.status, a.error, a.approved_at, a.sent_at,
                   j.created_at, a.updated_at, r.filename AS resume_filename
            FROM jobs j
            JOIN applications a ON a.job_id = j.id
            LEFT JOIN resumes r ON r.id = a.resume_id
            WHERE {where_sql}
            ORDER BY j.created_at DESC
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()

    return {"items": [_serialize_job(r) for r in rows], "plan": plan.id, "history_limit": plan.history_limit}


@app.get("/api/jobs/export/csv")
def export_jobs_csv(user: dict[str, Any] = Depends(security.get_current_user)):
    plan = billing.get_user_plan(user["id"])
    if not plan.csv_export:
        raise HTTPException(403, "CSV export is available on the Pro Career Agent plan.")
    with db.connect() as con:
        rows = con.execute(
            """
            SELECT j.company, j.role, j.recruiter_name, j.recruiter_email, j.location,
                   a.match_score, a.status, a.email_subject, a.sent_at, j.created_at
            FROM jobs j
            JOIN applications a ON a.job_id = j.id
            WHERE j.user_id=?
            ORDER BY j.created_at DESC
            """,
            (user["id"],),
        ).fetchall()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Company", "Role", "Recruiter Name", "Recruiter Email", "Location", "Match Score", "Status", "Subject", "Sent At", "Created At"])
    for r in rows:
        writer.writerow([r["company"], r["role"], r["recruiter_name"], r["recruiter_email"], r["location"], r["match_score"], r["status"], r["email_subject"], r["sent_at"] or "", r["created_at"]])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="job_applications.csv"'},
    )


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str, user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, Any]:
    return _load_user_job(user["id"], job_id)


@app.get("/api/jobs/{job_id}/screenshot")
def get_job_screenshot(job_id: str, user: dict[str, Any] = Depends(security.get_current_user)):
    with db.connect() as con:
        row = con.execute("SELECT image_path, filename FROM jobs WHERE id=? AND user_id=?", (job_id, user["id"])).fetchone()
    if not row:
        raise HTTPException(404, "Screenshot not found.")
    try:
        img_bytes = storage.read_bytes(row["image_path"])
    except FileNotFoundError as exc:
        raise HTTPException(404, "Screenshot file missing from storage.") from exc
    media_type = mimetypes.guess_type(row["image_path"])[0] or "image/png"
    return Response(content=img_bytes, media_type=media_type)


@app.put("/api/jobs/{job_id}/details")
def update_job_details(
    job_id: str,
    payload: JobDetailsUpdate,
    user: dict[str, Any] = Depends(security.get_current_user),
) -> dict[str, Any]:
    email = payload.recruiter_email.strip().lower()
    if email and not ai_router.EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid recruiter email address or leave blank.")
    with db.connect() as con:
        row = con.execute(
            "SELECT a.status, j.required_skills FROM applications a JOIN jobs j ON j.id=a.job_id WHERE j.id=? AND a.user_id=?",
            (job_id, user["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Application not found.")
        if row["status"] == "SENT":
            raise HTTPException(409, "A sent application cannot be edited.")

        resume_id = payload.resume_id
        if resume_id:
            r_ok = con.execute("SELECT id FROM resumes WHERE id=? AND user_id=?", (resume_id, user["id"])).fetchone()
            if not r_ok:
                raise HTTPException(404, "Selected resume not found.")

        _, candidate_ctx = ai_router.load_candidate_context(user["id"], resume_id)
        score, matched, missing = ai_router.compute_skill_match(
            _safe_json_list(row["required_skills"]),
            payload.description,
            candidate_ctx,
        )
        now_iso = db.iso_now()
        con.execute(
            """
            UPDATE jobs SET company=?, role=?, location=?, recruiter_name=?, recruiter_email=?,
                description=?, match_score=?, missing_skills=?, updated_at=?
            WHERE id=? AND user_id=?
            """,
            (
                payload.company.strip(),
                payload.role.strip(),
                payload.location.strip(),
                payload.recruiter_name.strip(),
                email,
                payload.description.strip(),
                score,
                json.dumps(missing),
                now_iso,
                job_id,
                user["id"],
            ),
        )
        con.execute(
            """
            UPDATE applications SET resume_id=COALESCE(?, resume_id), email_tone=COALESCE(?, email_tone),
                match_score=?, matching_skills=?, missing_skills=?, updated_at=?
            WHERE job_id=? AND user_id=?
            """,
            (
                resume_id,
                payload.email_tone,
                score,
                json.dumps(matched),
                json.dumps(missing),
                now_iso,
                job_id,
                user["id"],
            ),
        )
    return _load_user_job(user["id"], job_id)


@app.put("/api/jobs/{job_id}/draft")
def update_draft(
    job_id: str,
    payload: DraftUpdate,
    user: dict[str, Any] = Depends(security.get_current_user),
) -> dict[str, Any]:
    email = payload.recruiter_email.strip().lower()
    if not ai_router.EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid recruiter email address.")
    with db.connect() as con:
        row = con.execute("SELECT status FROM applications WHERE job_id=? AND user_id=?", (job_id, user["id"])).fetchone()
        if not row:
            raise HTTPException(404, "Application not found.")
        if row["status"] == "SENT":
            raise HTTPException(409, "A sent email cannot be edited.")
        if payload.resume_id:
            r_ok = con.execute("SELECT id FROM resumes WHERE id=? AND user_id=?", (payload.resume_id, user["id"])).fetchone()
            if not r_ok:
                raise HTTPException(404, "Selected resume not found.")
        now_iso = db.iso_now()
        con.execute(
            """
            UPDATE jobs SET recruiter_email=?, subject=?, body=?, status='READY_FOR_REVIEW', error='',
                company=COALESCE(?, company), role=COALESCE(?, role), location=COALESCE(?, location), updated_at=?
            WHERE id=? AND user_id=?
            """,
            (
                email,
                payload.subject.strip(),
                payload.body.strip(),
                payload.company.strip() if payload.company is not None else None,
                payload.role.strip() if payload.role is not None else None,
                payload.location.strip() if payload.location is not None else None,
                now_iso,
                job_id,
                user["id"],
            ),
        )
        con.execute(
            """
            UPDATE applications SET resume_id=COALESCE(?, resume_id), email_subject=?, email_body=?,
                status='READY_FOR_REVIEW', error='', updated_at=?
            WHERE job_id=? AND user_id=?
            """,
            (payload.resume_id, payload.subject.strip(), payload.body.strip(), now_iso, job_id, user["id"]),
        )
    return {"status": "READY_FOR_REVIEW", "job": _load_user_job(user["id"], job_id)}


@app.post("/api/jobs/{job_id}/redraft")
def redraft_job(
    job_id: str,
    payload: RedraftPayload,
    user: dict[str, Any] = Depends(security.get_current_user),
) -> dict[str, Any]:
    plan = billing.reserve_ai_credit(user["id"], job_id, reason="redraft")
    with db.connect() as con:
        row = con.execute(
            """
            SELECT j.*, a.status AS app_status, a.resume_id, a.email_tone
            FROM jobs j JOIN applications a ON a.job_id=j.id
            WHERE j.id=? AND j.user_id=?
            """,
            (job_id, user["id"]),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Application not found.")
    if row["app_status"] == "SENT":
        raise HTTPException(409, "Cannot redraft an already sent application.")

    resume_id = payload.resume_id or row["resume_id"]
    tone = payload.tone or row["email_tone"] or "formal"
    if tone not in plan.allowed_tones:
        raise HTTPException(403, f"Email tone '{tone}' requires an upgraded plan.")

    selected_resume_id, candidate_ctx = ai_router.load_candidate_context(user["id"], resume_id)
    if not candidate_ctx.strip():
        raise HTTPException(400, "Upload a resume or complete your Candidate Profile first.")

    job_payload = {
        "company": row["company"],
        "role": row["role"],
        "recruiter_name": row["recruiter_name"],
        "recruiter_email": row["recruiter_email"],
        "location": row["location"],
        "description": row["description"],
        "required_skills": _safe_json_list(row["required_skills"]),
    }
    try:
        draft = ai_router.draft_email(user["id"], job_id, plan.id, job_payload, candidate_ctx, tone=tone)
    except Exception as exc:
        raise HTTPException(502, f"Draft generation failed: {str(exc)[:300]}") from exc

    new_status = "READY_FOR_REVIEW" if ai_router.EMAIL_RE.match((row["recruiter_email"] or "").strip()) else "NEEDS_REVIEW"
    err = "" if new_status == "READY_FOR_REVIEW" else "Draft generated, but recruiter email is missing. Enter recruiter email to send."
    now_iso = db.iso_now()
    with db.connect() as con:
        con.execute(
            "UPDATE jobs SET match_score=?, missing_skills=?, subject=?, body=?, status=?, error=?, updated_at=? WHERE id=? AND user_id=?",
            (draft["match_score"], json.dumps(draft["missing_skills"]), draft["subject"], draft["body"], new_status, err, now_iso, job_id, user["id"]),
        )
        con.execute(
            """
            UPDATE applications SET resume_id=?, match_score=?, matching_skills=?, missing_skills=?,
                email_tone=?, email_subject=?, email_body=?, status=?, error=?, updated_at=?
            WHERE job_id=? AND user_id=?
            """,
            (
                selected_resume_id,
                draft["match_score"],
                json.dumps(draft["matching_skills"]),
                json.dumps(draft["missing_skills"]),
                draft["tone"],
                draft["subject"],
                draft["body"],
                new_status,
                err,
                now_iso,
                job_id,
                user["id"],
            ),
        )
    return {"status": new_status, "job": _load_user_job(user["id"], job_id)}


@app.post("/api/jobs/{job_id}/retry")
def retry_job(
    job_id: str,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(security.get_current_user),
) -> dict[str, str]:
    with db.connect() as con:
        row = con.execute(
            "SELECT a.status, a.resume_id, a.email_tone FROM applications a WHERE a.job_id=? AND a.user_id=?",
            (job_id, user["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Application not found.")
        if row["status"] in {"SENT", "SENDING", "DELIVERY_UNCERTAIN"}:
            raise HTTPException(409, f"Cannot re-process an application in {row['status']} state.")
    billing.reserve_ai_credit(user["id"], job_id, reason="retry")
    with db.connect() as con:
        now_iso = db.iso_now()
        con.execute("UPDATE jobs SET extraction_status='QUEUED', status='QUEUED', error='', updated_at=? WHERE id=?", (now_iso, job_id))
        con.execute("UPDATE applications SET status='QUEUED', error='', updated_at=? WHERE job_id=? AND user_id=?", (now_iso, job_id, user["id"]))
    background.add_task(ai_router.process_job_pipeline, job_id, user["id"], row["resume_id"], row["email_tone"] or "formal")
    return {"status": "QUEUED"}


@app.post("/api/jobs/{job_id}/resolve-uncertain")
def resolve_uncertain_delivery(
    job_id: str,
    payload: ResolveUncertainPayload,
    user: dict[str, Any] = Depends(security.get_current_user),
) -> dict[str, Any]:
    with db.connect() as con:
        row = con.execute("SELECT id, status FROM applications WHERE job_id=? AND user_id=?", (job_id, user["id"])).fetchone()
        if not row:
            raise HTTPException(404, "Application not found.")
        if row["status"] != "DELIVERY_UNCERTAIN":
            raise HTTPException(409, "Application is not in DELIVERY_UNCERTAIN state.")
        now_iso = db.iso_now()
        if payload.outcome == "sent":
            con.execute("UPDATE applications SET status='SENT', error='', sent_at=?, updated_at=? WHERE id=?", (now_iso, now_iso, row["id"]))
            con.execute("UPDATE jobs SET status='SENT', error='', sent_at=?, updated_at=? WHERE id=?", (now_iso, now_iso, job_id))
        else:
            con.execute("UPDATE applications SET status='RETRY_REQUIRED', error='Marked not sent by user; ready for retry.', updated_at=? WHERE id=?", (now_iso, row["id"]))
            con.execute("UPDATE jobs SET status='RETRY_REQUIRED', error='Marked not sent by user; ready for retry.', updated_at=? WHERE id=?", (now_iso, job_id))
    return _load_user_job(user["id"], job_id)


@app.post("/api/jobs/{job_id}/test-send")
def test_send(
    job_id: str,
    approved: bool = Form(...),
    user: dict[str, Any] = Depends(security.get_current_user),
) -> dict[str, Any]:
    return gmail_service.test_send_job(user["id"], job_id, approved)


@app.post("/api/jobs/{job_id}/send")
def send_email(
    job_id: str,
    approved: bool = Form(...),
    confirm_duplicate: bool = Form(default=False),
    user: dict[str, Any] = Depends(security.get_current_user),
) -> dict[str, Any]:
    return gmail_service.send_approved_job(user["id"], job_id, approved, confirm_duplicate=confirm_duplicate)


# ---------- Gmail OAuth ----------

@app.get("/api/gmail/status")
def gmail_status(user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, Any]:
    return gmail_service.get_gmail_status(user["id"])


@app.get("/api/gmail/connect")
def gmail_connect(
    request: Request,
    mode: str = Query(default="redirect"),
    user: dict[str, Any] = Depends(security.get_current_user),
):
    auth_url = gmail_service.start_gmail_connect(user["id"])
    if mode == "json" or "application/json" in request.headers.get("accept", ""):
        return {"authorization_url": auth_url}
    return RedirectResponse(auth_url)


@app.get("/oauth2callback")
def oauth_callback(state: str, code: str):
    gmail_service.handle_oauth_callback(state, code)
    frontend_base = os.getenv("APP_BASE_URL", "").strip().rstrip("/")
    target = f"{frontend_base}/?gmail=connected" if frontend_base else "/?gmail=connected"
    return RedirectResponse(target)


@app.post("/api/gmail/disconnect")
def gmail_disconnect(user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, Any]:
    return gmail_service.disconnect_gmail(user["id"])


# ---------- Billing & Razorpay ----------

@app.get("/api/billing/history")
def billing_history(user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, Any]:
    return billing.get_billing_history(user["id"])


@app.get("/api/billing/reward")
def billing_reward(user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, Any]:
    return billing.get_promo_reward(user["id"])


@app.post("/api/billing/razorpay/order")
async def create_razorpay_order(
    request: Request,
    user: dict[str, Any] = Depends(security.get_current_user),
) -> dict[str, Any]:
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        body = await request.json()
        plan = str(body.get("plan", "")).strip()
        promo_code = str(body.get("promo_code", "")).strip()
    else:
        form = await request.form()
        plan = str(form.get("plan", "")).strip()
        promo_code = str(form.get("promo_code", "")).strip()
    return billing.create_razorpay_order(user["id"], plan, promo_code)


@app.post("/api/billing/razorpay/verify")
async def verify_razorpay_payment(
    request: Request,
    user: dict[str, Any] = Depends(security.get_current_user),
) -> dict[str, Any]:
    data = await request.json()
    return billing.verify_razorpay_payment(
        user["id"],
        str(data.get("razorpay_order_id", "")),
        str(data.get("razorpay_payment_id", "")),
        str(data.get("razorpay_signature", "")),
    )


@app.post("/api/billing/razorpay/webhook")
async def razorpay_webhook(request: Request) -> dict[str, Any]:
    raw_body = await request.body()
    signature = request.headers.get("X-Razorpay-Signature", "")
    event_id = request.headers.get("X-Razorpay-Event-Id", "")
    return billing.process_razorpay_webhook(raw_body, signature, header_event_id=event_id)


@app.post("/api/billing/cancel")
def cancel_subscription(user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, Any]:
    return billing.cancel_subscription(user["id"])


@app.post("/api/billing/reconcile")
def reconcile_orders(user: dict[str, Any] = Depends(security.get_current_user)) -> dict[str, Any]:
    return billing.reconcile_pending_orders(user["id"])


# ---------- Legal Pages (Required for OAuth & Payment Onboarding) ----------

@app.get("/privacy", response_class=HTMLResponse)
def privacy_policy() -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Privacy Policy — Apliora AI | Agentic Data Labs</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:760px;margin:40px auto;padding:0 20px;line-height:1.6;background:#070b14;color:#e2e8f0}a{color:#60a5fa}code{background:#1e293b;padding:2px 6px;border-radius:4px}</style></head><body>"
        "<h1>Privacy Policy — Apliora AI (Agentic Data Labs)</h1>"
        "<p>Apliora AI, a product by Agentic Data Labs (<code>apliora.agenticdatalabs.in</code>), collects only the account details, PDF resumes, job screenshots, and application drafts you explicitly upload.</p>"
        "<h2>Google Gmail API & Limited Use</h2>"
        "<p>When you connect Gmail, we request only the <code>https://www.googleapis.com/auth/gmail.send</code> permission to send application emails that you explicitly review and approve. "
        "We do not read your inbox, sell user data, or send unattended emails. Stored OAuth tokens are encrypted at rest and can be disconnected at any time.</p>"
        "<h2>AI Processing & Payments</h2>"
        "<p>Job screenshots and resume text are processed via Google Gemini solely to extract job details, match skills, and draft your application email. "
        "Payments are processed securely via Razorpay; we never store card or bank credentials.</p>"
        "<p><a href='/'>Back to Apliora AI</a></p></body></html>"
    )


@app.get("/terms", response_class=HTMLResponse)
def terms_of_service() -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Terms of Service — Apliora AI | Agentic Data Labs</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:760px;margin:40px auto;padding:0 20px;line-height:1.6;background:#070b14;color:#e2e8f0}a{color:#60a5fa}</style></head><body>"
        "<h1>Terms of Service — Apliora AI (Agentic Data Labs)</h1>"
        "<p>Apliora AI, a product by Agentic Data Labs, is an AI-assisted career application workspace. You are responsible for reviewing every recipient address, subject line, message body, and attached resume before approving delivery through your connected Gmail account.</p>"
        "<p>Subscription quotas (daily AI credits, email sends, and pass durations) are enforced per plan. Paid subscriptions may be cancelled at any time from Subscription & Billing.</p>"
        "<p><a href='/'>Back to Apliora AI</a></p></body></html>"
    )


# ---------- Frontend SPA Serving ----------

DIST_DIR = config.ROOT / "frontend" / "dist"
if (DIST_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(DIST_DIR / "assets")), name="assets")


def _serve_public_asset(filename: str, media_type: str) -> Response:
    for candidate in (DIST_DIR / filename, config.ROOT / "frontend" / "public" / filename):
        if candidate.exists():
            return Response(content=candidate.read_bytes(), media_type=media_type)
    raise HTTPException(404, f"{filename} not found.")


@app.get("/favicon.svg")
def favicon_svg():
    return _serve_public_asset("favicon.svg", "image/svg+xml")


@app.get("/favicon.ico")
def favicon_ico():
    return _serve_public_asset("favicon.ico", "image/x-icon")


@app.get("/favicon-48x48.png")
def favicon_48():
    return _serve_public_asset("favicon-48x48.png", "image/png")


@app.get("/apple-touch-icon.png")
def apple_touch_icon():
    return _serve_public_asset("apple-touch-icon.png", "image/png")


@app.get("/icon-192.png")
def icon_192():
    return _serve_public_asset("icon-192.png", "image/png")


@app.get("/icon-512.png")
def icon_512():
    return _serve_public_asset("icon-512.png", "image/png")


@app.get("/og-image.png")
def og_image():
    return _serve_public_asset("og-image.png", "image/png")


@app.get("/site.webmanifest")
def site_webmanifest():
    return _serve_public_asset("site.webmanifest", "application/manifest+json")


@app.get("/", response_class=HTMLResponse)
def home() -> HTMLResponse:
    dist_index = DIST_DIR / "index.html"
    if dist_index.exists():
        return HTMLResponse(dist_index.read_text(encoding="utf-8"))
    fallback = config.ROOT / "frontend" / "index.html"
    if fallback.exists():
        return HTMLResponse(fallback.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>Apliora AI</h1><p>Build the frontend with npm run build.</p>")
