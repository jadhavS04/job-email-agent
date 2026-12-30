"""Comprehensive offline SaaS test suite (Gemini, Gmail, and Razorpay calls are mocked)."""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import ai_router, billing, config, db, gmail_service, main, security


def make_png_bytes(color=(30, 80, 180)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (120, 80), color).save(buf, format="PNG")
    return buf.getvalue()


def make_pdf_bytes(text: str = "Python FastAPI SQL Docker") -> bytes:
    # Minimal valid single-page PDF containing extractable text
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode() + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())
    return bytes(out)


@pytest.fixture
def client(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    uploads_dir = tmp_path / "uploads"
    resumes_dir = data_dir / "resumes"
    db_path = data_dir / "test_agent.sqlite3"
    data_dir.mkdir(parents=True, exist_ok=True)
    uploads_dir.mkdir(parents=True, exist_ok=True)
    resumes_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(config, "UPLOADS_DIR", uploads_dir)
    monkeypatch.setattr(config, "RESUMES_DIR", resumes_dir)
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("SECRET_KEY", "unit-test-secret-key-at-least-32-chars")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DRY_RUN", "true")
    monkeypatch.setenv("AUTOPILOT_ENABLED", "false")
    monkeypatch.setenv("TEST_EMAIL_ADDRESS", "tester@example.com")
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_123")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "rzp_secret_123")
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "whsec_test_123")
    monkeypatch.setenv("GEMINI_FREE_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_PAID_MODEL", "gemini-3.8-flash")
    monkeypatch.setenv("AI_MONTHLY_SPEND_CAP_USD", "20.0")

    security.rate_limiter.reset()
    db.init_db(db_path)

    with TestClient(main.app) as c:
        yield c


def register_and_headers(client: TestClient, name: str, email: str, password: str = "StrongPass123!") -> dict[str, str]:
    r = client.post("/api/auth/register", json={"name": name, "email": email, "password": password})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_and_safety_defaults(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["dry_run"] is True
    assert data["autopilot_enabled"] is False

    # Fail-closed check even if DRY_RUN is missing from env
    assert config.is_dry_run() is True


def test_auth_lifecycle_and_password_reset(client):
    headers = register_and_headers(client, "Alice", "alice@example.com")
    assert client.get("/api/auth/me", headers=headers).status_code == 200

    # Logout revokes session
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401

    # Login creates fresh session
    r = client.post("/api/auth/login", json={"email": "alice@example.com", "password": "StrongPass123!"})
    assert r.status_code == 200
    old_headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    # Password reset revokes prior sessions
    req = client.post("/api/auth/password-reset/request", json={"email": "alice@example.com"})
    assert req.status_code == 200
    reset_token = req.json()["dev_reset_token"]

    conf = client.post("/api/auth/password-reset/confirm", json={"token": reset_token, "new_password": "NewPassword999!"})
    assert conf.status_code == 200
    assert client.get("/api/auth/me", headers=old_headers).status_code == 401

    r2 = client.post("/api/auth/login", json={"email": "alice@example.com", "password": "NewPassword999!"})
    assert r2.status_code == 200


def test_tenant_isolation_and_file_validation(client, monkeypatch):
    alice_h = register_and_headers(client, "Alice", "alice@example.com")
    bob_h = register_and_headers(client, "Bob", "bob@example.com")

    # Reject fake PNG and fake PDF
    bad_img = client.post("/api/screenshots", headers=alice_h, files=[("files", ("evil.png", b"not-a-png", "image/png"))])
    assert bad_img.status_code == 200
    assert bad_img.json()["uploaded"] == 0
    assert len(bad_img.json()["skipped"]) == 1

    bad_pdf = client.post("/api/resumes", headers=alice_h, files={"file": ("evil.pdf", b"not-a-pdf", "application/pdf")})
    assert bad_pdf.status_code == 400

    # Upload valid resume & screenshot for Alice (mock Gemini extraction/drafting)
    monkeypatch.setattr(ai_router, "analyze_image", lambda *a, **kw: {
        "company": "Acme AI",
        "role": "Backend Intern",
        "recruiter_name": "Priya",
        "recruiter_email": "",
        "location": "Remote",
        "description": "Send CV to careers@acme.example. Must know Python and FastAPI.",
        "application_method": "email",
        "required_skills": ["Python", "FastAPI", "Kubernetes"],
    })
    monkeypatch.setattr(ai_router, "draft_email", lambda *a, **kw: {
        "subject": "Application for Backend Intern",
        "body": "Hello Priya, I built FastAPI and Python services.",
        "match_score": 67,
        "matching_skills": ["Python", "FastAPI"],
        "missing_skills": ["Kubernetes"],
        "tone": "formal",
    })

    res_up = client.post("/api/resumes", headers=alice_h, files={"file": ("alice_cv.pdf", make_pdf_bytes(), "application/pdf")})
    assert res_up.status_code == 200
    resume_id = res_up.json()["id"]

    # Free plan allows 1 resume only
    res_up2 = client.post("/api/resumes", headers=alice_h, files={"file": ("alice_cv2.pdf", make_pdf_bytes(), "application/pdf")})
    assert res_up2.status_code == 403

    shot = client.post("/api/screenshots", headers=alice_h, files=[("files", ("job.png", make_png_bytes(), "image/png"))])
    assert shot.status_code == 200
    assert shot.json()["uploaded"] == 1
    job_id = shot.json()["items"][0]["id"]

    # Bob cannot access Alice's job, screenshot, or resume
    assert client.get("/api/jobs", headers=bob_h).json()["items"] == []
    assert client.get(f"/api/jobs/{job_id}", headers=bob_h).status_code == 404
    assert client.get(f"/api/jobs/{job_id}/screenshot", headers=bob_h).status_code == 404
    assert client.get(f"/api/resumes/{resume_id}/preview", headers=bob_h).status_code == 404

    # Alice sees extracted email fallback from description ("careers@acme.example")
    job = client.get(f"/api/jobs/{job_id}", headers=alice_h).json()
    assert job["company"] == "Acme AI"
    assert job["recruiter_email"] == "careers@acme.example"
    assert job["status"] == "READY_FOR_REVIEW"
    assert "Kubernetes" in job["missing_skills"]
    # Completed pipeline automatically counts once; re-uploading identical bytes is skipped.
    reward_progress = client.get("/api/billing/reward", headers=alice_h).json()
    assert reward_progress["successful_screenshots"] == 1
    duplicate = client.post("/api/screenshots", headers=alice_h, files=[("files", ("job-copy.png", make_png_bytes(), "image/png"))])
    assert duplicate.json()["uploaded"] == 0
    assert client.get("/api/billing/reward", headers=alice_h).json()["successful_screenshots"] == 1


def test_needs_review_edit_retry_and_test_send_and_live_send(client, monkeypatch):
    headers = register_and_headers(client, "Sam", "sam@example.com")
    client.put("/api/profile", headers=headers, json={"profile": "Python, FastAPI, SQL"})

    # First run fails extraction -> verify retry works and re-upload isn't blocked
    call_count = {"n": 0}

    def flaky_analyze(*args, **kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise RuntimeError("Transient Gemini error")
        return {
            "company": "Nova Labs",
            "role": "AI Engineer",
            "recruiter_email": "",
            "location": "Bengaluru",
            "description": "Python and SQL required.",
            "application_method": "email",
            "required_skills": ["Python", "SQL"],
        }

    monkeypatch.setattr(ai_router, "analyze_image", flaky_analyze)
    img_bytes = make_png_bytes((10, 20, 30))
    up = client.post("/api/screenshots", headers=headers, files=[("files", ("nova.png", img_bytes, "image/png"))])
    job_id = up.json()["items"][0]["id"]
    assert client.get(f"/api/jobs/{job_id}", headers=headers).json()["status"] == "FAILED"

    # Retry succeeds and lands in NEEDS_REVIEW because recruiter_email is missing
    assert client.post(f"/api/jobs/{job_id}/retry", headers=headers).status_code == 200
    job = client.get(f"/api/jobs/{job_id}", headers=headers).json()
    assert job["status"] == "NEEDS_REVIEW"
    assert job["match_score"] == 100
    assert client.get("/api/billing/reward", headers=headers).json()["successful_screenshots"] == 1

    # User provides recruiter email and saves draft -> READY_FOR_REVIEW
    draft_res = client.put(
        f"/api/jobs/{job_id}/draft",
        headers=headers,
        json={
            "recruiter_email": "hr@novalabs.example",
            "subject": "Application for AI Engineer",
            "body": "Hello Nova Labs team, attaching my profile for AI Engineer.",
        },
    )
    assert draft_res.status_code == 200
    assert draft_res.json()["status"] == "READY_FOR_REVIEW"

    # Mock Gmail service
    sent_payloads = []

    class FakeMessages:
        def send(self, userId, body):
            sent_payloads.append(body["raw"])
            return type("Exec", (), {"execute": lambda self: {"id": f"gmail-msg-{len(sent_payloads)}"}})()

    class FakeService:
        def users(self):
            return type("Users", (), {"messages": lambda self: FakeMessages()})()

    monkeypatch.setattr(gmail_service, "build_gmail_service_for_user", lambda uid: FakeService())

    # Test-send works even with DRY_RUN=true and never sends to recruiter
    ts = client.post(f"/api/jobs/{job_id}/test-send", headers=headers, data={"approved": "true"})
    assert ts.status_code == 200
    assert ts.json()["status"] == "TEST_SENT"
    assert ts.json()["sent_to"] == "tester@example.com"
    assert ts.json()["recruiter_email_sent"] is False
    assert ts.json()["attachment_included"] is False

    # Normal send is blocked while DRY_RUN=true
    blocked = client.post(f"/api/jobs/{job_id}/send", headers=headers, data={"approved": "true"})
    assert blocked.status_code == 403

    # With DRY_RUN=false, explicit approval sends once and blocks unapproved
    monkeypatch.setenv("DRY_RUN", "false")
    unapproved = client.post(f"/api/jobs/{job_id}/send", headers=headers, data={"approved": "false"})
    assert unapproved.status_code == 400

    live = client.post(f"/api/jobs/{job_id}/send", headers=headers, data={"approved": "true"})
    assert live.status_code == 200
    assert live.json()["status"] == "SENT"
    assert client.get(f"/api/jobs/{job_id}", headers=headers).json()["status"] == "SENT"


def test_razorpay_order_verify_webhook_idempotency_and_pro_features(client, monkeypatch):
    headers = register_and_headers(client, "Priya", "priya@example.com")

    # Free user cannot export CSV
    assert client.get("/api/jobs/export/csv", headers=headers).status_code == 403

    # Mock Razorpay client
    class FakeOrderAPI:
        def create(self, payload):
            return {"id": "order_test_999", "amount": payload["amount"], "currency": payload["currency"]}

    class FakeRzpClient:
        def __init__(self, auth):
            self.order = FakeOrderAPI()

    import razorpay
    monkeypatch.setattr(razorpay, "Client", FakeRzpClient)

    order_res = client.post("/api/billing/razorpay/order", headers=headers, json={"plan": "pro"})
    assert order_res.status_code == 200
    assert order_res.json()["order"]["id"] == "order_test_999"

    # Forged signature fails
    bad_sig = client.post(
        "/api/billing/razorpay/verify",
        headers=headers,
        json={"razorpay_order_id": "order_test_999", "razorpay_payment_id": "pay_1", "razorpay_signature": "bad"},
    )
    assert bad_sig.status_code == 400

    # Valid signature upgrades plan to pro
    valid_sig = hmac.new(b"rzp_secret_123", b"order_test_999|pay_1", hashlib.sha256).hexdigest()
    ok_sig = client.post(
        "/api/billing/razorpay/verify",
        headers=headers,
        json={"razorpay_order_id": "order_test_999", "razorpay_payment_id": "pay_1", "razorpay_signature": valid_sig},
    )
    assert ok_sig.status_code == 200
    assert ok_sig.json()["plan"] == "pro"

    # Model router switches to paid model, and CSV export is now unlocked
    assert client.get("/api/model", headers=headers).json()["model"] == "gemini-3.8-flash"
    assert client.get("/api/jobs/export/csv", headers=headers).status_code == 200

    # Webhook signature forgery rejected, valid webhook is idempotent
    wh_body = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": {"id": "pay_1", "order_id": "order_test_999", "amount": 34900}}}}).encode()
    assert client.post("/api/billing/razorpay/webhook", content=wh_body, headers={"X-Razorpay-Signature": "forged"}).status_code == 400

    wh_sig = hmac.new(b"whsec_test_123", wh_body, hashlib.sha256).hexdigest()
    wh1 = client.post("/api/billing/razorpay/webhook", content=wh_body, headers={"X-Razorpay-Signature": wh_sig, "X-Razorpay-Event-Id": "evt_1"})
    wh2 = client.post("/api/billing/razorpay/webhook", content=wh_body, headers={"X-Razorpay-Signature": wh_sig, "X-Razorpay-Event-Id": "evt_1"})
    assert wh1.json()["duplicate"] is False
    assert wh2.json()["duplicate"] is True

    # Token encryption roundtrip
    enc = security.encrypt_secret('{"token":"abc"}')
    assert security.decrypt_secret(enc) == '{"token":"abc"}'

    # Expired Sprint subscription falls back to free
    user_id = client.get("/api/auth/me", headers=headers).json()["user"]["id"]
    past = (db.utcnow() - timedelta(days=1)).isoformat()
    with db.connect() as con:
        con.execute("UPDATE subscriptions SET expires_at=? WHERE user_id=? AND status='active'", (past, user_id))
    assert client.get("/api/model", headers=headers).json()["plan"] == "free"


def test_account_bound_reward_issued_after_five_successes_and_redeemed_once(client, monkeypatch):
    alice_h = register_and_headers(client, "Alice", "reward-alice@example.com")
    bob_h = register_and_headers(client, "Bob", "reward-bob@example.com")
    alice_id = client.get("/api/auth/me", headers=alice_h).json()["user"]["id"]

    # Simulate five unique completed processing pipelines; duplicate job IDs count once.
    for idx in range(5):
        billing.record_successful_processing(alice_id, f"successful-job-{idx}")
        billing.record_successful_processing(alice_id, f"successful-job-{idx}")
    reward_response = client.get("/api/billing/reward", headers=alice_h)
    assert reward_response.status_code == 200
    reward = reward_response.json()["reward"]
    assert reward["status"] == "issued"
    code = reward["code"]
    assert reward_response.json()["successful_screenshots"] == 5

    # A different account cannot use the code.
    class FakeOrderAPI:
        def create(self, payload):
            return {"id": "order_reward_1", "amount": payload["amount"], "currency": payload["currency"]}

    class FakeRzpClient:
        def __init__(self, auth):
            self.order = FakeOrderAPI()

    import razorpay
    monkeypatch.setattr(razorpay, "Client", FakeRzpClient)

    wrong_account = client.post("/api/billing/razorpay/order", headers=bob_h, json={"plan": "pro", "promo_code": code})
    assert wrong_account.status_code == 400

    order = client.post("/api/billing/razorpay/order", headers=alice_h, json={"plan": "pro", "promo_code": code})
    assert order.status_code == 200
    assert order.json()["amount_paise"] == 24900
    assert order.json()["discount_paise"] == 10000

    # The code is reserved by this order and cannot create a second discounted order.
    reuse = client.post("/api/billing/razorpay/order", headers=alice_h, json={"plan": "pro", "promo_code": code})
    assert reuse.status_code == 400

    payment_id = "pay_reward_1"
    signature = hmac.new(b"rzp_secret_123", f"order_reward_1|{payment_id}".encode(), hashlib.sha256).hexdigest()
    verified = client.post(
        "/api/billing/razorpay/verify",
        headers=alice_h,
        json={"razorpay_order_id": "order_reward_1", "razorpay_payment_id": payment_id, "razorpay_signature": signature},
    )
    assert verified.status_code == 200
    assert verified.json()["plan"] == "pro"
    assert client.get("/api/billing/reward", headers=alice_h).json()["reward"]["status"] == "redeemed"


def test_quotas_uncertain_delivery_and_analytics(client, monkeypatch):
    headers = register_and_headers(client, "Dev", "dev@example.com")
    client.put("/api/profile", headers=headers, json={"profile": "Python, SQL, Docker"})

    monkeypatch.setattr(ai_router, "analyze_image", lambda *a, **kw: {
        "company": "CloudScale",
        "role": "Data Engineer",
        "recruiter_email": "jobs@cloudscale.example",
        "location": "Pune",
        "description": "Python and SQL required.",
        "application_method": "email",
        "required_skills": ["Python", "SQL"],
    })
    monkeypatch.setattr(ai_router, "draft_email", lambda *a, **kw: {
        "subject": "Application for Data Engineer",
        "body": "Hello, applying for Data Engineer.",
        "match_score": 100,
        "matching_skills": ["Python", "SQL"],
        "missing_skills": [],
        "tone": "formal",
    })

    shot = client.post("/api/screenshots", headers=headers, files=[("files", ("cs.png", make_png_bytes((5, 6, 7)), "image/png"))])
    job_id = shot.json()["items"][0]["id"]

    # Redraft works without re-analyzing screenshot
    red = client.post(f"/api/jobs/{job_id}/redraft", headers=headers, json={"tone": "formal"})
    assert red.status_code == 200

    # Timeout during send marks DELIVERY_UNCERTAIN and blocks accidental resend
    class TimeoutMessages:
        def send(self, userId, body):
            raise TimeoutError("Network timed out after transmit")

    class TimeoutService:
        def users(self):
            return type("Users", (), {"messages": lambda self: TimeoutMessages()})()

    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setattr(gmail_service, "build_gmail_service_for_user", lambda uid: TimeoutService())
    res = client.post(f"/api/jobs/{job_id}/send", headers=headers, data={"approved": "true"})
    assert res.status_code == 504
    assert client.get(f"/api/jobs/{job_id}", headers=headers).json()["status"] == "DELIVERY_UNCERTAIN"

    # Resolve uncertain -> retry -> enforce daily send quota
    assert client.post(f"/api/jobs/{job_id}/resolve-uncertain", headers=headers, json={"outcome": "retry"}).status_code == 200
    assert client.get(f"/api/jobs/{job_id}", headers=headers).json()["status"] == "RETRY_REQUIRED"

    # Pre-fill 5 daily email_send events for free tier (limit=5) -> 429
    user_id = client.get("/api/auth/me", headers=headers).json()["user"]["id"]
    with db.connect() as con:
        for _ in range(5):
            con.execute(
                "INSERT INTO usage_records(user_id, job_id, operation_type, ai_model, created_at) VALUES(?,?,?,?,?)",
                (user_id, job_id, "email_send", "", db.iso_now()),
            )
    quota_err = client.post(f"/api/jobs/{job_id}/send", headers=headers, data={"approved": "true"})
    assert quota_err.status_code == 429

    # Analytics endpoint returns expected structure
    an = client.get("/api/analytics", headers=headers)
    assert an.status_code == 200
    assert an.json()["total_jobs"] == 1
    assert an.json()["top_companies"][0]["name"] == "CloudScale"

    # Gmail disconnect clears status
    assert client.post("/api/gmail/disconnect", headers=headers).json()["connected"] is False


def test_spa_and_swagger_served(client):
    home = client.get("/")
    assert home.status_code == 200
    assert '<div id="root"></div>' in home.text
    assert "Apliora" in home.text
    assert "Agentic Data Labs" in home.text
    assert "apliora.agenticdatalabs.in" in home.text

    fav = client.get("/favicon.svg")
    assert fav.status_code == 200
    assert "image/svg+xml" in fav.headers["content-type"]

    for asset_path, expected_ctype in [
        ("/favicon.ico", "image/x-icon"),
        ("/favicon-48x48.png", "image/png"),
        ("/apple-touch-icon.png", "image/png"),
        ("/icon-192.png", "image/png"),
        ("/icon-512.png", "image/png"),
        ("/og-image.png", "image/png"),
        ("/site.webmanifest", "application/manifest+json"),
    ]:
        resp = client.get(asset_path)
        assert resp.status_code == 200, asset_path
        assert expected_ctype in resp.headers["content-type"]

    docs = client.get("/docs")
    assert docs.status_code == 200
    assert "Swagger UI" in docs.text


def test_legacy_v1_sqlite_migration_on_startup(tmp_path, monkeypatch):
    import sqlite3

    legacy_db = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(legacy_db) as con:
        con.executescript(
            """
            CREATE TABLE jobs (
                id TEXT PRIMARY KEY, filename TEXT NOT NULL, image_path TEXT NOT NULL,
                sha256 TEXT NOT NULL UNIQUE, company TEXT DEFAULT '', role TEXT DEFAULT '',
                recruiter_name TEXT DEFAULT '', recruiter_email TEXT DEFAULT '',
                location TEXT DEFAULT '', description TEXT DEFAULT '',
                match_score INTEGER, missing_skills TEXT DEFAULT '[]',
                subject TEXT DEFAULT '', body TEXT DEFAULT '', status TEXT NOT NULL,
                error TEXT DEFAULT '', sent_at TEXT, created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE usage_events (id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL, event_type TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE payments (id TEXT PRIMARY KEY, plan TEXT NOT NULL, amount INTEGER NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL);
            INSERT INTO jobs(id, filename, image_path, sha256, status, created_at, updated_at)
            VALUES('j1', 'shot.png', 'uploads/j1.png', 'abc123', 'SENT', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z');
            """
        )

    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("DATABASE_PATH", str(legacy_db))
    with TestClient(main.app) as c:
        assert c.get("/api/health").status_code == 200

    with db.connect(legacy_db) as con:
        row = con.execute("SELECT id, user_id, status FROM jobs WHERE id='j1'").fetchone()
        assert row["status"] == "SENT"
        assert row["user_id"] == ""


def test_50_image_batch_cannot_burn_ai_credits(client, monkeypatch):
    headers = register_and_headers(client, "Burst", "burst@example.com")
    client.put("/api/profile", headers=headers, json={"profile": "Python developer"})

    ai_calls = {"count": 0}

    def counting_analyze(*args, **kwargs):
        ai_calls["count"] += 1
        return {
            "company": "TestCo",
            "role": "Python Dev",
            "recruiter_email": "hr@testco.example",
            "location": "Remote",
            "description": "Python required.",
            "application_method": "email",
            "required_skills": ["Python"],
        }

    monkeypatch.setattr(ai_router, "analyze_image", counting_analyze)
    monkeypatch.setattr(ai_router, "draft_email", lambda *a, **kw: {
        "subject": "Application for Python Dev",
        "body": "Applying for Python Dev.",
        "match_score": 100,
        "matching_skills": ["Python"],
        "missing_skills": [],
        "tone": "formal",
    })

    # Upload 50 unique screenshots in a single batch on the Free plan (5 AI credits/day)
    files = [("files", (f"shot_{i}.png", make_png_bytes((i % 250, (i * 3) % 250, 40)), "image/png")) for i in range(50)]
    res = client.post("/api/screenshots", headers=headers, files=files)
    assert res.status_code == 200
    body = res.json()
    assert body["uploaded"] == 5
    assert len(body["skipped"]) == 45
    assert ai_calls["count"] == 5

    # Email send quota remains untouched at 0/5, while AI credits are 5/5
    usage = client.get("/api/usage", headers=headers).json()
    assert usage["daily_used"] == 0
    assert usage["daily_ai_used"] == 5
    assert usage["daily_ai_limit"] == 5

    # Attempting another upload or redraft is blocked with 429 and calls Gemini 0 more times
    job_id = body["items"][0]["id"]
    redraft_blocked = client.post(f"/api/jobs/{job_id}/redraft", headers=headers, json={"tone": "formal"})
    assert redraft_blocked.status_code == 429
    assert ai_calls["count"] == 5

    # Even if a Gmail send fails, retrying the send does NOT burn extra AI credits
    class FailingMessages:
        def send(self, userId, body):
            raise RuntimeError("SMTP/Gmail temporary 503")

    class FailingService:
        def users(self):
            return type("Users", (), {"messages": lambda self: FailingMessages()})()

    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setattr(gmail_service, "build_gmail_service_for_user", lambda uid: FailingService())
    fail_res = client.post(f"/api/jobs/{job_id}/send", headers=headers, data={"approved": "true"})
    assert fail_res.status_code == 502
    assert ai_calls["count"] == 5


def test_readiness_legal_pages_storage_s3_and_refund_reconcile(client, monkeypatch):
    # Readiness & security headers
    ready = client.get("/api/ready", headers={"X-Forwarded-For": "203.0.113.9, 10.0.0.1"})
    assert ready.status_code == 200
    assert ready.json()["database"] == "ok"
    assert ready.json()["dialect"] == "sqlite"
    assert ready.json()["storage_configured"] is True
    assert ready.headers["X-Content-Type-Options"] == "nosniff"
    assert "X-Request-Id" in ready.headers
    assert main._client_ip(type("Req", (), {"headers": {"X-Forwarded-For": "203.0.113.9, 10.0.0.1"}, "client": None})()) == "203.0.113.9"

    # Missing S3 keys must return 503 with CORS headers (not a CORS-stripped 500 -> 'Failed to fetch') and not consume AI credits
    err_headers = register_and_headers(client, "StorageUser", "storage-err@example.com")
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.delenv("S3_BUCKET", raising=False)
    s3_fail = client.post(
        "/api/screenshots",
        headers={**err_headers, "Origin": "https://apliora.agenticdatalabs.in"},
        files=[("files", ("fail.png", make_png_bytes((22, 33, 44)), "image/png"))],
    )
    assert s3_fail.status_code == 503
    assert s3_fail.headers.get("access-control-allow-origin") == "https://apliora.agenticdatalabs.in"
    assert client.get("/api/usage", headers=err_headers).json()["daily_ai_used"] == 0
    monkeypatch.setenv("STORAGE_BACKEND", "local")

    # Legal pages for Google OAuth / Razorpay onboarding
    assert client.get("/privacy").status_code == 200
    assert client.get("/terms").status_code == 200

    # PostgreSQL SQL translation sanity check
    assert db._translate_sql("SELECT * FROM users WHERE email=? AND note='why?'") == "SELECT * FROM users WHERE email=%s AND note='why?'"
    assert "SERIAL PRIMARY KEY" in db.SCHEMA_POSTGRES
    assert "promo_rewards" in db.SCHEMA_POSTGRES

    # S3 storage backend abstraction check with mocked boto3 client
    from backend import storage
    s3_store = {}

    class FakeBody:
        def __init__(self, data):
            self._data = data
        def read(self):
            return self._data

    class FakeS3:
        def put_object(self, Bucket, Key, Body, ContentType):
            s3_store[(Bucket, Key)] = Body
        def get_object(self, Bucket, Key):
            return {"Body": FakeBody(s3_store[(Bucket, Key)])}
        def delete_object(self, Bucket, Key):
            s3_store.pop((Bucket, Key), None)

    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.setenv("S3_BUCKET", "jea-test-bucket")
    monkeypatch.setattr(storage, "_s3_client", lambda: FakeS3())
    ref = storage.save_bytes("resumes", "u1", "cv.pdf", b"%PDF-1.4 test", "application/pdf")
    assert ref == "s3://jea-test-bucket/resumes/u1/cv.pdf"
    assert storage.read_bytes(ref) == b"%PDF-1.4 test"
    storage.delete_object(ref)
    assert s3_store == {}

    # Supabase private storage backend abstraction check with mocked HTTP helper
    sb_store = {}

    def fake_sb_req(method, url, key, body=None, headers=None):
        assert "/rest/v1" not in url
        if method == "POST":
            sb_store[url.split("/object/", 1)[1]] = body
            return b"{}"
        if method == "GET":
            path_part = url.split("/object/authenticated/", 1)[1]
            if path_part not in sb_store:
                raise FileNotFoundError("not found")
            return sb_store[path_part]
        if method == "DELETE":
            bucket = url.split("/object/", 1)[1]
            for prefix in json.loads(body.decode())["prefixes"]:
                sb_store.pop(f"{bucket}/{prefix}", None)
            return b"{}"
        return b""

    monkeypatch.setenv("STORAGE_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://demo-proj.supabase.co/rest/v1")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "sb-service-key")
    monkeypatch.setenv("SUPABASE_STORAGE_BUCKET", "apliora-private")
    assert storage.is_configured() is True
    monkeypatch.setattr(storage, "_supabase_request", fake_sb_req)
    sb_ref = storage.save_bytes("uploads", "u1", "shot.png", b"png-bytes", "image/png")
    assert sb_ref == "supabase://apliora-private/uploads/u1/shot.png"
    assert storage.read_bytes(sb_ref) == b"png-bytes"
    storage.delete_object(sb_ref)
    assert sb_store == {}

    monkeypatch.setenv("STORAGE_BACKEND", "local")

    # Refund webhook & reconcile endpoint check
    headers = register_and_headers(client, "PayUser", "pay@example.com")
    import razorpay

    class FakeOrderAPI:
        def create(self, payload):
            return {"id": "order_ref_1", "amount": payload["amount"], "currency": "INR"}
        def payments(self, order_id):
            return {"items": [{"id": "pay_rec_1", "status": "captured", "amount": 7900}]}

    class FakeRzpClient:
        def __init__(self, auth):
            self.order = FakeOrderAPI()

    monkeypatch.setattr(razorpay, "Client", FakeRzpClient)
    assert client.post("/api/billing/razorpay/order", headers=headers, json={"plan": "sprint"}).status_code == 200
    rec = client.post("/api/billing/reconcile", headers=headers)
    assert rec.status_code == 200
    assert rec.json()["reconciled"] == 1
    assert rec.json()["activated_plan"] == "sprint"

    refund_body = json.dumps({"event": "payment.refunded", "payload": {"payment": {"entity": {"id": "pay_rec_1", "order_id": "order_ref_1"}}}}).encode()
    refund_sig = hmac.new(b"whsec_test_123", refund_body, hashlib.sha256).hexdigest()
    rf = client.post("/api/billing/razorpay/webhook", content=refund_body, headers={"X-Razorpay-Signature": refund_sig, "X-Razorpay-Event-Id": "evt_refund_1"})
    assert rf.status_code == 200
    assert client.get("/api/model", headers=headers).json()["plan"] == "free"


def test_account_bound_reward_issued_after_five_successes_and_redeemed_once(client, monkeypatch):
    alice_h = register_and_headers(client, "Alice", "reward-alice@example.com")
    bob_h = register_and_headers(client, "Bob", "reward-bob@example.com")
    alice_id = client.get("/api/auth/me", headers=alice_h).json()["user"]["id"]

    # Simulate five unique completed processing pipelines; duplicate job IDs count once.
    for idx in range(5):
        billing.record_successful_processing(alice_id, f"successful-job-{idx}")
        billing.record_successful_processing(alice_id, f"successful-job-{idx}")
    reward_response = client.get("/api/billing/reward", headers=alice_h)
    assert reward_response.status_code == 200
    reward = reward_response.json()["reward"]
    assert reward["status"] == "issued"
    code = reward["code"]
    assert reward_response.json()["successful_screenshots"] == 5

    # A different account cannot use the code.
    class FakeOrderAPI:
        def create(self, payload):
            return {"id": "order_reward_1", "amount": payload["amount"], "currency": payload["currency"]}

    class FakeRzpClient:
        def __init__(self, auth):
            self.order = FakeOrderAPI()

    import razorpay
    monkeypatch.setattr(razorpay, "Client", FakeRzpClient)

    wrong_account = client.post("/api/billing/razorpay/order", headers=bob_h, json={"plan": "pro", "promo_code": code})
    assert wrong_account.status_code == 400

    order = client.post("/api/billing/razorpay/order", headers=alice_h, json={"plan": "pro", "promo_code": code})
    assert order.status_code == 200
    assert order.json()["amount_paise"] == 24900
    assert order.json()["discount_paise"] == 10000

    # The code is reserved by this order and cannot create a second discounted order.
    reuse = client.post("/api/billing/razorpay/order", headers=alice_h, json={"plan": "pro", "promo_code": code})
    assert reuse.status_code == 400

    payment_id = "pay_reward_1"
    signature = hmac.new(b"rzp_secret_123", f"order_reward_1|{payment_id}".encode(), hashlib.sha256).hexdigest()
    verified = client.post(
        "/api/billing/razorpay/verify",
        headers=alice_h,
        json={"razorpay_order_id": "order_reward_1", "razorpay_payment_id": payment_id, "razorpay_signature": signature},
    )
    assert verified.status_code == 200
    assert verified.json()["plan"] == "pro"
    assert client.get("/api/billing/reward", headers=alice_h).json()["reward"]["status"] == "redeemed"





