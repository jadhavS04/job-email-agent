"""Per-user Gmail OAuth management, safe test-send, and explicit-approval sending."""
from __future__ import annotations

import base64
import json
import os
import uuid
from datetime import timedelta
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from . import ai_router, billing, config, db, security, storage

GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.send"]


def _default_redirect_uri() -> str:
    explicit = os.getenv("GOOGLE_OAUTH_REDIRECT_URI", "").strip()
    if explicit:
        return explicit
    base = os.getenv("APP_BASE_URL", "").strip().rstrip("/")
    if base:
        return f"{base}/oauth2callback"
    return "http://127.0.0.1:8000/oauth2callback"


def _oauth_flow(state: str | None = None):
    from google_auth_oauthlib.flow import Flow

    client_file = config.ROOT / os.getenv("GOOGLE_OAUTH_CLIENT_FILE", "credentials.json")
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    redirect_uri = _default_redirect_uri()

    if client_file.exists():
        flow = Flow.from_client_secrets_file(str(client_file), scopes=GMAIL_SCOPES, state=state)
    elif client_id and client_secret:
        client_config = {
            "web": {
                "client_id": client_id,
                "client_secret": client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        }
        flow = Flow.from_client_config(client_config, scopes=GMAIL_SCOPES, state=state)
    else:
        raise HTTPException(
            400,
            "Configure Google OAuth by placing credentials.json in the project root or setting GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET.",
        )
    flow.redirect_uri = redirect_uri
    return flow


def start_gmail_connect(user_id: str) -> str:
    flow = _oauth_flow()
    authorization_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    now_iso = db.iso_now()
    expires_iso = (db.utcnow() + timedelta(minutes=15)).isoformat()
    with db.connect() as con:
        con.execute("DELETE FROM oauth_states WHERE expires_at<=?", (now_iso,))
        con.execute(
            "INSERT INTO oauth_states(state, user_id, code_verifier, expires_at, created_at) VALUES(?,?,?,?,?)",
            (state, user_id, flow.code_verifier or "", expires_iso, now_iso),
        )
    return authorization_url


def handle_oauth_callback(state: str, code: str) -> str:
    now_iso = db.iso_now()
    with db.connect() as con:
        row = con.execute("SELECT * FROM oauth_states WHERE state=?", (state,)).fetchone()
        if not row or row["expires_at"] <= now_iso:
            raise HTTPException(400, "OAuth state validation failed or expired. Try connecting Gmail again.")
        user_id = row["user_id"]
        verifier = row["code_verifier"]
        con.execute("DELETE FROM oauth_states WHERE state=?", (state,))

    if not verifier:
        raise HTTPException(400, "OAuth PKCE verifier missing. Restart Gmail authorization.")

    flow = _oauth_flow(state=state)
    flow.code_verifier = verifier
    flow.fetch_token(code=code)

    creds_json = flow.credentials.to_json()
    expiry = flow.credentials.expiry.isoformat() if getattr(flow.credentials, "expiry", None) else ""
    encrypted = security.encrypt_secret(creds_json)

    with db.connect() as con:
        user_row = con.execute("SELECT email FROM users WHERE id=?", (user_id,)).fetchone()
        fallback_email = user_row["email"] if user_row else ""
        con.execute(
            """
            INSERT INTO user_gmail_connections(
                id, user_id, google_email, encrypted_token, scopes, connection_status, token_expiry, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?)
            ON CONFLICT(user_id) DO UPDATE SET
                encrypted_token=excluded.encrypted_token,
                scopes=excluded.scopes,
                connection_status='connected',
                token_expiry=excluded.token_expiry,
                updated_at=excluded.updated_at
            """,
            (
                str(uuid.uuid4()),
                user_id,
                fallback_email,
                encrypted,
                " ".join(GMAIL_SCOPES),
                "connected",
                expiry,
                now_iso,
                now_iso,
            ),
        )
    return user_id


def _load_user_credentials(user_id: str):
    from google.auth.transport.requests import Request as GoogleRequest
    from google.oauth2.credentials import Credentials

    with db.connect() as con:
        row = con.execute("SELECT * FROM user_gmail_connections WHERE user_id=?", (user_id,)).fetchone()
    if not row or row["connection_status"] != "connected":
        raise RuntimeError("Gmail is not connected for your account. Click Connect Gmail first.")

    token_data = json.loads(security.decrypt_secret(row["encrypted_token"]))
    creds = Credentials.from_authorized_user_info(token_data, GMAIL_SCOPES)
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(GoogleRequest())
            expiry = creds.expiry.isoformat() if getattr(creds, "expiry", None) else ""
            encrypted = security.encrypt_secret(creds.to_json())
            with db.connect() as con:
                con.execute(
                    "UPDATE user_gmail_connections SET encrypted_token=?, token_expiry=?, updated_at=? WHERE user_id=?",
                    (encrypted, expiry, db.iso_now(), user_id),
                )
        else:
            raise RuntimeError("Gmail authorization expired. Reconnect Gmail.")
    return creds, dict(row)


def build_gmail_service_for_user(user_id: str):
    from googleapiclient.discovery import build

    creds, _ = _load_user_credentials(user_id)
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def get_gmail_status(user_id: str) -> dict[str, Any]:
    with db.connect() as con:
        row = con.execute("SELECT * FROM user_gmail_connections WHERE user_id=?", (user_id,)).fetchone()
    connected = bool(row and row["connection_status"] == "connected")
    status = row["connection_status"] if row else "disconnected"
    if connected:
        try:
            _, refreshed = _load_user_credentials(user_id)
            row = refreshed
        except Exception:
            status = "expired"
            connected = False
    return {
        "connected": connected,
        "connection_status": status,
        "google_email": (row["google_email"] if row else ""),
        "token_expiry": (row["token_expiry"] if row else ""),
        "dry_run": config.is_dry_run(),
        "autopilot_enabled": config.is_autopilot_enabled(),
        "approval_required": True,
        "scope": "https://www.googleapis.com/auth/gmail.send",
    }


def disconnect_gmail(user_id: str) -> dict[str, Any]:
    with db.connect() as con:
        con.execute("DELETE FROM user_gmail_connections WHERE user_id=?", (user_id,))
    return {"connected": False, "connection_status": "disconnected"}


def _record_delivery(
    user_id: str,
    application_id: str,
    recipient_email: str,
    status: str,
    gmail_message_id: str = "",
    error_message: str = "",
    is_test: bool = False,
) -> None:
    with db.connect() as con:
        attempt = con.execute(
            "SELECT COALESCE(MAX(attempt_number), 0) + 1 AS next_attempt FROM email_deliveries WHERE application_id=? AND is_test=?",
            (application_id, 1 if is_test else 0),
        ).fetchone()["next_attempt"]
        now_iso = db.iso_now()
        con.execute(
            """
            INSERT INTO email_deliveries(
                id, user_id, application_id, recipient_email, gmail_message_id,
                delivery_status, error_message, attempt_number, is_test, sent_at, created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                str(uuid.uuid4()),
                user_id,
                application_id,
                recipient_email,
                gmail_message_id,
                status,
                error_message[:500],
                int(attempt),
                1 if is_test else 0,
                now_iso if status in {"SENT", "TEST_SENT"} else None,
                now_iso,
            ),
        )


def test_send_job(user_id: str, job_id: str, approved: bool) -> dict[str, Any]:
    if not approved:
        raise HTTPException(400, "Explicit test approval is required.")
    test_recipient = os.getenv("TEST_EMAIL_ADDRESS", "").strip().lower()
    if not ai_router.EMAIL_RE.match(test_recipient):
        raise HTTPException(400, "Configure a valid TEST_EMAIL_ADDRESS in your .env file.")

    with db.connect() as con:
        row = con.execute(
            """
            SELECT a.id AS app_id, a.status, a.email_subject, a.email_body, j.recruiter_email, j.company, j.role
            FROM applications a
            JOIN jobs j ON j.id = a.job_id
            WHERE j.id=? AND a.user_id=?
            """,
            (job_id, user_id),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Application not found.")
    if row["status"] not in {"READY_FOR_REVIEW", "FAILED", "RETRY_REQUIRED"}:
        raise HTTPException(409, "Only a reviewed or retryable draft can be test-sent.")
    if not row["email_subject"].strip() or not row["email_body"].strip():
        raise HTTPException(400, "Draft subject and body are required before test-send.")

    try:
        service = build_gmail_service_for_user(user_id)
        msg = EmailMessage()
        msg["To"] = test_recipient
        msg["Subject"] = "[JOB AGENT TEST] " + row["email_subject"]
        msg.set_content(
            "This is a test email from your Job Email Agent.\n\n"
            "It was sent ONLY to your configured TEST_EMAIL_ADDRESS, NOT to the recruiter.\n\n"
            f"Intended recruiter: {row['recruiter_email'] or 'Not available'}\n"
            f"Company / Role: {row['company'] or 'Unknown'} / {row['role'] or 'Unknown'}\n"
            f"Draft subject: {row['email_subject']}\n\n"
            f"{row['email_body']}\n\n"
            "No resume attachment was included."
        )
        encoded = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
        result = service.users().messages().send(userId="me", body={"raw": encoded}).execute()
        msg_id = str(result.get("id", ""))
    except Exception as exc:
        _record_delivery(user_id, row["app_id"], test_recipient, "FAILED", error_message=str(exc), is_test=True)
        raise HTTPException(502, f"Gmail test send failed: {str(exc)[:300]}") from exc

    _record_delivery(user_id, row["app_id"], test_recipient, "TEST_SENT", gmail_message_id=msg_id, is_test=True)
    with db.connect() as con:
        con.execute(
            "INSERT INTO usage_records(user_id, job_id, operation_type, ai_model, created_at) VALUES(?,?,?,?,?)",
            (user_id, job_id, "test_send", "", db.iso_now()),
        )
    return {
        "status": "TEST_SENT",
        "sent_to": test_recipient,
        "gmail_message_id": msg_id,
        "recruiter_email_sent": False,
        "attachment_included": False,
        "dry_run_unchanged": True,
    }


def send_approved_job(
    user_id: str,
    job_id: str,
    approved: bool,
    confirm_duplicate: bool = False,
) -> dict[str, Any]:
    if not approved:
        raise HTTPException(400, "Explicit human approval is required before sending.")
    if config.is_dry_run():
        raise HTTPException(
            403,
            "DRY_RUN=true is active. Live recruiter sending is disabled. Use Test Send while developing.",
        )

    billing.enforce_email_quota(user_id)

    with db.connect() as con:
        row = con.execute(
            """
            SELECT a.id AS app_id, a.status, a.email_subject, a.email_body, a.resume_id,
                   j.recruiter_email, j.role, j.company
            FROM applications a
            JOIN jobs j ON j.id = a.job_id
            WHERE j.id=? AND a.user_id=?
            """,
            (job_id, user_id),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Application not found.")
        if row["status"] == "DELIVERY_UNCERTAIN":
            raise HTTPException(
                409,
                "Previous send attempt had uncertain delivery. Check your Gmail Sent folder before retrying or confirming.",
            )
        if row["status"] not in {"READY_FOR_REVIEW", "FAILED", "RETRY_REQUIRED"}:
            raise HTTPException(409, "Only a reviewed or retryable draft can be sent.")

        recipient = (row["recruiter_email"] or "").strip().lower()
        if not ai_router.EMAIL_RE.match(recipient):
            raise HTTPException(400, "Valid recruiter email is required.")
        if not (row["email_subject"] or "").strip() or not (row["email_body"] or "").strip():
            raise HTTPException(400, "Email subject and body are required.")

        cutoff = (db.utcnow() - timedelta(days=30)).isoformat()
        dup = con.execute(
            """
            SELECT j.id FROM applications a
            JOIN jobs j ON j.id = a.job_id
            WHERE a.user_id=? AND j.id<>? AND lower(j.recruiter_email)=? AND lower(j.role)=lower(?)
              AND a.status='SENT' AND a.sent_at>=?
            """,
            (user_id, job_id, recipient, row["role"], cutoff),
        ).fetchone()
        if dup and not confirm_duplicate:
            raise HTTPException(
                409,
                "A similar application to this recruiter and role was already sent in the last 30 days. "
                "Confirm duplicate send explicitly if you still want to proceed.",
            )

        # Atomic lock to SENDING prevents double clicks / concurrent duplicate sends
        cur = con.execute(
            "UPDATE applications SET status='SENDING', approved_at=?, updated_at=? WHERE id=? AND status IN ('READY_FOR_REVIEW','FAILED','RETRY_REQUIRED')",
            (db.iso_now(), db.iso_now(), row["app_id"]),
        )
        if cur.rowcount != 1:
            raise HTTPException(409, "Application is already being sent or has already been sent.")

        resume_row = None
        if row["resume_id"]:
            resume_row = con.execute(
                "SELECT filename, storage_path FROM resumes WHERE id=? AND user_id=?",
                (row["resume_id"], user_id),
            ).fetchone()

    try:
        service = build_gmail_service_for_user(user_id)
        msg = EmailMessage()
        msg["To"] = recipient
        msg["Subject"] = row["email_subject"]
        msg.set_content(row["email_body"])
        attached_filename = None
        if resume_row:
            try:
                pdf_bytes = storage.read_bytes(resume_row["storage_path"])
                msg.add_attachment(
                    pdf_bytes,
                    maintype="application",
                    subtype="pdf",
                    filename=resume_row["filename"],
                )
                attached_filename = resume_row["filename"]
            except FileNotFoundError:
                pass
        encoded = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
        result = service.users().messages().send(userId="me", body={"raw": encoded}).execute()
        msg_id = str(result.get("id", ""))
    except TimeoutError as exc:
        now_iso = db.iso_now()
        with db.connect() as con:
            con.execute(
                "UPDATE applications SET status='DELIVERY_UNCERTAIN', error=?, updated_at=? WHERE id=?",
                (f"Timeout during send; check Gmail Sent folder before retrying: {exc}"[:500], now_iso, row["app_id"]),
            )
            con.execute(
                "UPDATE jobs SET status='DELIVERY_UNCERTAIN', error=?, updated_at=? WHERE id=?",
                (f"Timeout during send: {exc}"[:500], now_iso, job_id),
            )
        _record_delivery(user_id, row["app_id"], recipient, "DELIVERY_UNCERTAIN", error_message=str(exc))
        raise HTTPException(504, "Gmail send timed out; delivery is uncertain. Check your Sent folder before retrying.") from exc
    except Exception as exc:
        now_iso = db.iso_now()
        err_msg = str(exc)[:500]
        with db.connect() as con:
            con.execute(
                "UPDATE applications SET status='FAILED', error=?, updated_at=? WHERE id=?",
                (f"Gmail send failed: {err_msg}", now_iso, row["app_id"]),
            )
            con.execute(
                "UPDATE jobs SET status='FAILED', error=?, updated_at=? WHERE id=?",
                (f"Gmail send failed: {err_msg}", now_iso, job_id),
            )
        _record_delivery(user_id, row["app_id"], recipient, "FAILED", error_message=err_msg)
        raise HTTPException(502, f"Gmail send failed: {err_msg[:300]}") from exc

    now_iso = db.iso_now()
    with db.connect() as con:
        con.execute(
            "UPDATE applications SET status='SENT', error='', sent_at=?, updated_at=? WHERE id=?",
            (now_iso, now_iso, row["app_id"]),
        )
        con.execute(
            "UPDATE jobs SET status='SENT', error='', sent_at=?, updated_at=? WHERE id=?",
            (now_iso, now_iso, job_id),
        )
        con.execute(
            "INSERT INTO usage_records(user_id, job_id, operation_type, ai_model, created_at) VALUES(?,?,?,?,?)",
            (user_id, job_id, "email_send", "", now_iso),
        )
    _record_delivery(user_id, row["app_id"], recipient, "SENT", gmail_message_id=msg_id)
    return {"status": "SENT", "gmail_message_id": msg_id, "attachment": attached_filename}
