"""Subscription catalog, backend quota enforcement, and Razorpay lifecycle."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException

from . import config, db, security


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def get_active_subscription(user_id: str) -> dict[str, Any] | None:
    now_dt = db.utcnow()
    now_iso = now_dt.isoformat()
    with db.connect() as con:
        rows = con.execute(
            "SELECT * FROM subscriptions WHERE user_id=? AND status='active' ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
        for row in rows:
            exp = _parse_iso(row["expires_at"])
            if exp and exp <= now_dt:
                con.execute(
                    "UPDATE subscriptions SET status='expired', updated_at=? WHERE id=?",
                    (now_iso, row["id"]),
                )
                continue
            return dict(row)
    return None


def get_user_plan_id(user_id: str) -> str:
    sub = get_active_subscription(user_id)
    if sub and sub["plan_id"] in config.PLANS:
        return sub["plan_id"]
    return "free"


def get_user_plan(user_id: str) -> config.PlanConfig:
    return config.PLANS[get_user_plan_id(user_id)]


def _usage_window_counts(user_id: str, op_types: str | tuple[str, ...], pass_started_at: str | None = None) -> tuple[int, int]:
    if isinstance(op_types, str):
        op_types = (op_types,)
    now = db.utcnow()
    day_start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc).isoformat()
    month_start = datetime(now.year, now.month, 1, tzinfo=timezone.utc).isoformat()
    period_start = max(month_start, pass_started_at) if pass_started_at else month_start
    marks = ",".join("?" for _ in op_types)
    with db.connect() as con:
        daily = con.execute(
            f"SELECT COUNT(*) AS n FROM usage_records WHERE user_id=? AND operation_type IN ({marks}) AND created_at>=?",
            (user_id, *op_types, day_start),
        ).fetchone()["n"]
        period = con.execute(
            f"SELECT COUNT(*) AS n FROM usage_records WHERE user_id=? AND operation_type IN ({marks}) AND created_at>=?",
            (user_id, *op_types, period_start),
        ).fetchone()["n"]
    return int(daily), int(period)


def get_global_monthly_spend_usd() -> float:
    now = db.utcnow()
    month_start = datetime(now.year, now.month, 1, tzinfo=timezone.utc).isoformat()
    with db.connect() as con:
        row = con.execute(
            "SELECT COALESCE(SUM(estimated_cost_usd), 0.0) AS total FROM usage_records WHERE created_at>=?",
            (month_start,),
        ).fetchone()
    return float(row["total"] or 0.0)


def get_user_usage(user_id: str) -> dict[str, Any]:
    sub = get_active_subscription(user_id)
    plan_id = sub["plan_id"] if (sub and sub["plan_id"] in config.PLANS) else "free"
    plan = config.PLANS[plan_id]
    pass_start = sub["started_at"] if (sub and plan_id == "sprint") else None

    daily_sent, period_sent = _usage_window_counts(user_id, ("email_send",), pass_start)
    daily_ai, period_ai = _usage_window_counts(user_id, ("ai_credit",), pass_start)

    now = db.utcnow()
    month_start = datetime(now.year, now.month, 1, tzinfo=timezone.utc).isoformat()
    with db.connect() as con:
        resumes_count = con.execute(
            "SELECT COUNT(*) AS n FROM resumes WHERE user_id=?",
            (user_id,),
        ).fetchone()["n"]
        ai_cost = con.execute(
            "SELECT COALESCE(SUM(estimated_cost_usd), 0.0) AS cost, "
            "COALESCE(SUM(input_tokens + output_tokens), 0) AS tokens "
            "FROM usage_records WHERE user_id=? AND created_at>=?",
            (user_id, month_start),
        ).fetchone()

    return {
        "plan": plan.id,
        "plan_name": plan.name,
        "billing_label": plan.billing_label,
        "daily_used": daily_sent,
        "daily_limit": plan.daily_email_limit,
        "monthly_used": period_sent,
        "monthly_limit": plan.total_email_limit,
        "daily_ai_used": daily_ai,
        "daily_ai_limit": plan.daily_ai_limit,
        "monthly_ai_used": period_ai,
        "monthly_ai_limit": plan.monthly_ai_limit,
        "max_batch_upload": plan.max_batch_upload,
        "daily_processed": daily_ai,
        "monthly_processed": period_ai,
        "resumes_used": int(resumes_count),
        "resume_limit": plan.resume_limit,
        "allowed_tones": list(plan.allowed_tones),
        "csv_export": plan.csv_export,
        "scheduled_send": plan.scheduled_send,
        "branding_footer": plan.branding_footer,
        "ai_cost_usd": round(float(ai_cost["cost"] or 0.0), 6),
        "ai_tokens_month": int(ai_cost["tokens"] or 0),
        "global_spend_cap_usd": config.monthly_spend_cap_usd(),
        "subscription": sub,
    }


def reserve_ai_credit(user_id: str, job_id: str = "", reason: str = "extract") -> config.PlanConfig:
    """Atomically check and reserve 1 AI processing credit before queuing/calling Gemini."""
    cap = config.monthly_spend_cap_usd()
    if cap > 0 and get_global_monthly_spend_usd() >= cap:
        raise HTTPException(503, "Monthly AI spend protection cap reached. Contact support or raise AI_MONTHLY_SPEND_CAP_USD.")

    sub = get_active_subscription(user_id)
    plan_id = sub["plan_id"] if (sub and sub["plan_id"] in config.PLANS) else "free"
    plan = config.PLANS[plan_id]
    pass_start = sub["started_at"] if (sub and plan_id == "sprint") else None

    now = db.utcnow()
    day_start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc).isoformat()
    month_start = datetime(now.year, now.month, 1, tzinfo=timezone.utc).isoformat()
    period_start = max(month_start, pass_start) if pass_start else month_start

    with db.connect() as con:
        db.begin_immediate(con, user_id)
        daily = con.execute(
            "SELECT COUNT(*) AS n FROM usage_records WHERE user_id=? AND operation_type='ai_credit' AND created_at>=?",
            (user_id, day_start),
        ).fetchone()["n"]
        period = con.execute(
            "SELECT COUNT(*) AS n FROM usage_records WHERE user_id=? AND operation_type='ai_credit' AND created_at>=?",
            (user_id, period_start),
        ).fetchone()["n"]
        if int(daily) >= plan.daily_ai_limit or int(period) >= plan.monthly_ai_limit:
            raise HTTPException(
                429,
                f"{plan.name} AI credit limit reached (Daily: {plan.daily_ai_limit}, Period: {plan.monthly_ai_limit}). "
                "Failed sends never consume extra AI credits; upgrade your plan for more daily AI credits.",
            )
        con.execute(
            "INSERT INTO usage_records(user_id, job_id, operation_type, ai_model, created_at) VALUES(?,?,?,?,?)",
            (user_id, job_id, "ai_credit", reason, now.isoformat()),
        )
    return plan


def enforce_processing_quota(user_id: str) -> config.PlanConfig:
    """Check whether at least 1 AI credit remains without consuming it yet."""
    cap = config.monthly_spend_cap_usd()
    if cap > 0 and get_global_monthly_spend_usd() >= cap:
        raise HTTPException(503, "Monthly AI spend protection cap reached. Contact support or raise AI_MONTHLY_SPEND_CAP_USD.")
    sub = get_active_subscription(user_id)
    plan_id = sub["plan_id"] if (sub and sub["plan_id"] in config.PLANS) else "free"
    plan = config.PLANS[plan_id]
    pass_start = sub["started_at"] if (sub and plan_id == "sprint") else None
    daily, period = _usage_window_counts(user_id, ("ai_credit",), pass_start)
    if daily >= plan.daily_ai_limit or period >= plan.monthly_ai_limit:
        raise HTTPException(
            429,
            f"{plan.name} AI credit limit reached (Daily: {plan.daily_ai_limit}, Period: {plan.monthly_ai_limit}).",
        )
    return plan


def enforce_email_quota(user_id: str) -> config.PlanConfig:
    sub = get_active_subscription(user_id)
    plan_id = sub["plan_id"] if (sub and sub["plan_id"] in config.PLANS) else "free"
    plan = config.PLANS[plan_id]
    pass_start = sub["started_at"] if (sub and plan_id == "sprint") else None
    daily, period = _usage_window_counts(user_id, ("email_send",), pass_start)
    if daily >= plan.daily_email_limit or period >= plan.total_email_limit:
        raise HTTPException(
            429,
            f"{plan.name} email sending limit reached (Daily: {plan.daily_email_limit}, Period: {plan.total_email_limit}).",
        )
    return plan


def enforce_resume_quota(user_id: str) -> config.PlanConfig:
    plan = get_user_plan(user_id)
    if plan.resume_limit is None:
        return plan
    with db.connect() as con:
        count = con.execute("SELECT COUNT(*) AS n FROM resumes WHERE user_id=?", (user_id,)).fetchone()["n"]
    if int(count) >= plan.resume_limit:
        raise HTTPException(
            403,
            f"{plan.name} supports up to {plan.resume_limit} resume profile(s). Delete an existing resume or upgrade your plan.",
        )
    return plan


def activate_subscription(user_id: str, plan_id: str, order_id: str = "", payment_id: str = "") -> dict[str, Any]:
    if plan_id not in config.PLANS or plan_id == "free":
        raise HTTPException(400, "Invalid paid plan.")
    plan = config.PLANS[plan_id]
    now_dt = db.utcnow()
    now_iso = now_dt.isoformat()
    duration = plan.duration_days or 30
    expires_at = (now_dt + timedelta(days=duration)).isoformat()
    sub_id = str(uuid.uuid4())
    with db.connect() as con:
        # Cancel/supersede previous active paid subscriptions cleanly
        con.execute(
            "UPDATE subscriptions SET status='superseded', updated_at=? WHERE user_id=? AND status='active'",
            (now_iso, user_id),
        )
        con.execute(
            """
            INSERT INTO subscriptions(
                id, user_id, plan_id, provider, provider_order_id, provider_payment_id,
                status, started_at, renewal_date, expires_at, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                sub_id,
                user_id,
                plan_id,
                "razorpay",
                order_id,
                payment_id,
                "active",
                now_iso,
                expires_at,
                expires_at,
                now_iso,
                now_iso,
            ),
        )
        row = con.execute("SELECT * FROM subscriptions WHERE id=?", (sub_id,)).fetchone()
    return dict(row)


def cancel_subscription(user_id: str) -> dict[str, Any]:
    now_iso = db.iso_now()
    with db.connect() as con:
        cur = con.execute(
            "UPDATE subscriptions SET status='cancelled', updated_at=? WHERE user_id=? AND status='active'",
            (now_iso, user_id),
        )
    if cur.rowcount == 0:
        raise HTTPException(404, "No active paid subscription to cancel.")
    return {"cancelled": True, "plan": "free"}


def record_successful_processing(user_id: str, job_id: str) -> None:
    """Count each completed screenshot pipeline once and issue one 7-day account-bound reward."""
    now = db.utcnow()
    with db.connect() as con:
        con.execute(
            "INSERT INTO promo_successes(job_id, user_id, created_at) VALUES(?,?,?) ON CONFLICT(job_id) DO NOTHING",
            (job_id, user_id, now.isoformat()),
        )
        count = con.execute(
            "SELECT COUNT(*) AS n FROM promo_successes WHERE user_id=?",
            (user_id,),
        ).fetchone()["n"]
        existing = con.execute("SELECT id FROM promo_rewards WHERE user_id=?", (user_id,)).fetchone()
        if int(count) < 5 or existing:
            return
        user = con.execute("SELECT email FROM users WHERE id=?", (user_id,)).fetchone()
        if not user:
            return
        code = "JEA-" + secrets.token_urlsafe(9).replace("-", "").replace("_", "").upper()[:12]
        reward_id = str(uuid.uuid4())
        issued = now.isoformat()
        expires = (now + timedelta(days=7)).isoformat()
        con.execute(
            """
            INSERT INTO promo_rewards(
                id, user_id, email_snapshot, code_hash, encrypted_code, status, issued_at, expires_at
            ) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(user_id) DO NOTHING
            """,
            (
                reward_id,
                user_id,
                user["email"],
                security.hash_token(code),
                security.encrypt_secret(code),
                "issued",
                issued,
                expires,
            ),
        )


def get_promo_reward(user_id: str) -> dict[str, Any]:
    with db.connect() as con:
        count = con.execute("SELECT COUNT(*) AS n FROM promo_successes WHERE user_id=?", (user_id,)).fetchone()["n"]
        row = con.execute("SELECT * FROM promo_rewards WHERE user_id=?", (user_id,)).fetchone()
    reward = None
    if row:
        exp = _parse_iso(row["expires_at"])
        expired = row["status"] == "issued" and bool(exp and exp <= db.utcnow())
        if expired:
            with db.connect() as con:
                con.execute("UPDATE promo_rewards SET status='expired' WHERE id=? AND status='issued'", (row["id"],))
            status = "expired"
        else:
            status = row["status"]
        reward = {
            "code": security.decrypt_secret(row["encrypted_code"]) if status == "issued" else None,
            "status": status,
            "issued_at": row["issued_at"],
            "expires_at": row["expires_at"],
            "redeemed_plan_id": row["redeemed_plan_id"],
        }
    return {"successful_screenshots": int(count), "required": 5, "remaining": max(0, 5 - int(count)), "reward": reward}


def _get_valid_reward(user_id: str, code: str) -> dict[str, Any]:
    normalized = (code or "").strip().upper()
    if not normalized:
        raise HTTPException(400, "Enter your reward code or leave it blank.")
    with db.connect() as con:
        row = con.execute(
            "SELECT * FROM promo_rewards WHERE user_id=? AND code_hash=?",
            (user_id, security.hash_token(normalized)),
        ).fetchone()
    if not row:
        raise HTTPException(400, "This reward code is not valid for your account.")
    if row["status"] != "issued":
        raise HTTPException(400, "This reward code has already been used or expired.")
    if row["order_id"]:
        with db.connect() as con:
            payment = con.execute("SELECT status, created_at FROM payments WHERE id=?", (row["order_id"],)).fetchone()
        stale = False
        if row["order_id"] != "PENDING" and payment and payment["status"] in {"CREATED", "FAILED"}:
            created = _parse_iso(payment["created_at"])
            stale = payment["status"] == "FAILED" or bool(created and created <= db.utcnow() - timedelta(minutes=30))
        if stale:
            with db.connect() as con:
                con.execute("UPDATE promo_rewards SET order_id=NULL WHERE id=? AND status='issued'", (row["id"],))
        else:
            raise HTTPException(400, "This reward code is already reserved for checkout, used, or expired.")
    exp = _parse_iso(row["expires_at"])
    if exp and exp <= db.utcnow():
        with db.connect() as con:
            con.execute("UPDATE promo_rewards SET status='expired' WHERE id=? AND status='issued'", (row["id"],))
        raise HTTPException(400, "This reward code has expired.")
    return dict(row)


def create_razorpay_order(user_id: str, plan_id: str, promo_code: str = "") -> dict[str, Any]:
    if plan_id not in {"sprint", "job_seeker", "pro"}:
        raise HTTPException(400, "Unknown paid plan.")
    key_id = os.getenv("RAZORPAY_KEY_ID", "").strip()
    key_secret = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
    if not key_id or not key_secret:
        raise HTTPException(503, "Razorpay API keys are not configured on the server.")

    plan = config.PLANS[plan_id]
    reward = _get_valid_reward(user_id, promo_code) if promo_code.strip() else None
    amount_paise = plan.promo_amount_paise if reward else plan.amount_paise
    if reward and not plan.promo_amount_paise:
        raise HTTPException(400, "This plan is not eligible for reward pricing.")
    import razorpay

    client = razorpay.Client(auth=(key_id, key_secret))
    if reward:
        with db.connect() as con:
            reserved = con.execute(
                "UPDATE promo_rewards SET order_id='PENDING' WHERE id=? AND user_id=? AND status='issued' AND order_id IS NULL",
                (reward["id"], user_id),
            )
            if reserved.rowcount != 1:
                raise HTTPException(409, "This reward code is already being used for another checkout.")
    try:
        order = client.order.create(
            {
                "amount": amount_paise,
                "currency": "INR",
                "receipt": f"jea-{uuid.uuid4().hex[:12]}",
                "notes": {"plan": plan_id, "user_id": user_id, "promo_reward_id": reward["id"] if reward else ""},
            }
        )
    except Exception:
        if reward:
            with db.connect() as con:
                con.execute("UPDATE promo_rewards SET order_id=NULL WHERE id=? AND order_id='PENDING'", (reward["id"],))
        raise
    if reward:
        with db.connect() as con:
            con.execute("UPDATE promo_rewards SET order_id=? WHERE id=? AND order_id='PENDING'", (order["id"], reward["id"]))
    now_iso = db.iso_now()
    discount_paise = plan.amount_paise - amount_paise
    with db.connect() as con:
        con.execute(
            """
            INSERT INTO payments(id, user_id, plan, plan_id, amount, currency, provider, status, created_at, updated_at, promo_reward_id, discount_paise)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                order["id"],
                user_id,
                plan_id,
                plan_id,
                amount_paise,
                "INR",
                "razorpay",
                "CREATED",
                now_iso,
                now_iso,
                reward["id"] if reward else None,
                discount_paise,
            ),
        )
    return {
        "order": order,
        "key_id": key_id,
        "plan": plan_id,
        "amount_paise": amount_paise,
        "regular_amount_paise": plan.amount_paise,
        "discount_paise": discount_paise,
        "promo_applied": bool(reward),
    }


def verify_razorpay_payment(user_id: str, order_id: str, payment_id: str, signature: str) -> dict[str, Any]:
    secret = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
    if not all([order_id, payment_id, signature, secret]):
        raise HTTPException(400, "Missing payment verification fields or Razorpay secret.")

    expected = hmac.new(secret.encode("utf-8"), f"{order_id}|{payment_id}".encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(400, "Payment signature verification failed.")

    already_paid_plan = None
    with db.connect() as con:
        db.begin_immediate(con, f"pay:{order_id}")
        row = con.execute("SELECT * FROM payments WHERE id=? AND user_id=?", (order_id, user_id)).fetchone()
        if not row:
            raise HTTPException(404, "Order not found for this user.")
        if row["status"] == "PAID":
            already_paid_plan = row["plan_id"]
        else:
            plan_id = row["plan_id"] or row["plan"]
            if int(row["amount"]) <= 0:
                raise HTTPException(400, "Invalid payment amount.")
            reward_id = row["promo_reward_id"] if "promo_reward_id" in row.keys() else None
            if reward_id:
                reward = con.execute("SELECT * FROM promo_rewards WHERE id=? AND user_id=?", (reward_id, user_id)).fetchone()
                if not reward or reward["status"] != "issued" or reward["order_id"] != order_id:
                    raise HTTPException(400, "Reward is no longer valid. Create a new order without the reward code.")
            con.execute(
                "UPDATE payments SET status='PAID', payment_id=?, signature=?, updated_at=? WHERE id=?",
                (payment_id, signature, db.iso_now(), order_id),
            )
    if already_paid_plan is not None:
        sub = get_active_subscription(user_id)
        return {"verified": True, "already_processed": True, "plan": already_paid_plan, "subscription": sub}
    sub = activate_subscription(user_id, plan_id, order_id=order_id, payment_id=payment_id)
    if reward_id:
        with db.connect() as con:
            con.execute(
                "UPDATE promo_rewards SET status='redeemed', redeemed_at=?, redeemed_plan_id=?, order_id=? WHERE id=? AND user_id=? AND status='issued'",
                (db.iso_now(), plan_id, order_id, reward_id, user_id),
            )
    return {"verified": True, "already_processed": False, "plan": plan_id, "subscription": sub}


def process_razorpay_webhook(raw_body: bytes, signature: str, header_event_id: str = "") -> dict[str, Any]:
    secret = os.getenv("RAZORPAY_WEBHOOK_SECRET", "").strip()
    if not secret:
        raise HTTPException(503, "RAZORPAY_WEBHOOK_SECRET is not configured.")
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    if not signature or not hmac.compare_digest(expected, signature):
        raise HTTPException(400, "Invalid Razorpay webhook signature.")

    try:
        event = json.loads(raw_body.decode("utf-8") or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(400, "Malformed webhook JSON.") from exc

    event_type = str(event.get("event", ""))
    payload_hash = hashlib.sha256(raw_body).hexdigest()
    event_id = (header_event_id or "").strip() or f"{event_type}:{payload_hash}"

    with db.connect() as con:
        existing = con.execute("SELECT event_id FROM webhook_events WHERE event_id=?", (event_id,)).fetchone()
        if existing:
            return {"received": True, "duplicate": True}

    payment_entity = event.get("payload", {}).get("payment", {}).get("entity", {})
    order_entity = event.get("payload", {}).get("order", {}).get("entity", {})
    order_id = payment_entity.get("order_id") or order_entity.get("id") or ""
    payment_id = payment_entity.get("id") or ""

    if event_type in {"payment.captured", "order.paid"} and order_id:
        with db.connect() as con:
            db.begin_immediate(con, f"pay:{order_id}")
            row = con.execute("SELECT * FROM payments WHERE id=?", (order_id,)).fetchone()
            if row and row["status"] != "PAID":
                plan_id = row["plan_id"] or row["plan"]
                amount_paid = payment_entity.get("amount")
                if amount_paid is not None and int(amount_paid) != int(row["amount"]):
                    raise HTTPException(400, "Webhook payment amount mismatch.")
                con.execute(
                    "UPDATE payments SET status='PAID', payment_id=?, updated_at=? WHERE id=?",
                    (payment_id, db.iso_now(), order_id),
                )
                target_user = row["user_id"]
                reward_id = row["promo_reward_id"] if "promo_reward_id" in row.keys() else None
            else:
                reward_id = None
                target_user = ""
                plan_id = ""
        if target_user and plan_id:
            activate_subscription(target_user, plan_id, order_id=order_id, payment_id=payment_id)
            if reward_id:
                with db.connect() as con:
                    con.execute(
                        "UPDATE promo_rewards SET status='redeemed', redeemed_at=?, redeemed_plan_id=?, order_id=? WHERE id=? AND user_id=? AND status='issued'",
                        (db.iso_now(), plan_id, order_id, reward_id, target_user),
                    )

    elif event_type == "payment.failed" and order_id:
        with db.connect() as con:
            con.execute(
                "UPDATE payments SET status='FAILED', payment_id=?, updated_at=? WHERE id=? AND status='CREATED'",
                (payment_id, db.iso_now(), order_id),
            )
            con.execute(
                "UPDATE promo_rewards SET order_id=NULL WHERE order_id=? AND status='issued'",
                (order_id,),
            )

    elif event_type in {"payment.refunded", "refund.processed"}:
        refund_entity = event.get("payload", {}).get("refund", {}).get("entity", {})
        refund_pay_id = payment_id or refund_entity.get("payment_id") or ""
        if refund_pay_id or order_id:
            now_iso = db.iso_now()
            with db.connect() as con:
                row = con.execute(
                    "SELECT id, user_id FROM payments WHERE payment_id=? OR id=?",
                    (refund_pay_id, order_id),
                ).fetchone()
                if row:
                    con.execute("UPDATE payments SET status='REFUNDED', updated_at=? WHERE id=?", (now_iso, row["id"]))
                    con.execute(
                        "UPDATE subscriptions SET status='refunded', updated_at=? WHERE user_id=? AND provider_order_id=? AND status='active'",
                        (now_iso, row["user_id"], row["id"]),
                    )

    with db.connect() as con:
        con.execute(
            "INSERT INTO webhook_events(event_id, provider, event_type, payload_hash, processed_at) "
            "VALUES(?,?,?,?,?) ON CONFLICT(event_id) DO NOTHING",
            (event_id, "razorpay", event_type, payload_hash, db.iso_now()),
        )
    return {"received": True, "duplicate": False, "event": event_type}


def reconcile_pending_orders(user_id: str) -> dict[str, Any]:
    """Reconcile CREATED Razorpay orders against Razorpay Payments API if checkout callback was interrupted."""
    key_id = os.getenv("RAZORPAY_KEY_ID", "").strip()
    key_secret = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
    if not key_id or not key_secret:
        raise HTTPException(503, "Razorpay keys are not configured.")

    with db.connect() as con:
        pending = [
            dict(r)
            for r in con.execute(
                "SELECT id, plan_id, amount, promo_reward_id FROM payments WHERE user_id=? AND status='CREATED' ORDER BY created_at DESC LIMIT 10",
                (user_id,),
            ).fetchall()
        ]
    if not pending:
        return {"reconciled": 0, "activated_plan": None}

    import razorpay

    client = razorpay.Client(auth=(key_id, key_secret))
    reconciled = 0
    activated_plan = None
    for row in pending:
        res = client.order.payments(row["id"])
        items = res.get("items", []) if isinstance(res, dict) else []
        captured = next((p for p in items if p.get("status") == "captured"), None)
        if not captured:
            continue
        if int(captured.get("amount", 0)) != int(row["amount"]):
            continue
        pay_id = str(captured.get("id", ""))
        now_iso = db.iso_now()
        with db.connect() as con:
            con.execute(
                "UPDATE payments SET status='PAID', payment_id=?, updated_at=? WHERE id=? AND status='CREATED'",
                (pay_id, now_iso, row["id"]),
            )
            if row.get("promo_reward_id"):
                con.execute(
                    "UPDATE promo_rewards SET status='redeemed', redeemed_at=?, redeemed_plan_id=?, order_id=? WHERE id=? AND user_id=? AND status='issued'",
                    (now_iso, row["plan_id"], row["id"], row["promo_reward_id"], user_id),
                )
        activate_subscription(user_id, row["plan_id"], order_id=row["id"], payment_id=pay_id)
        reconciled += 1
        activated_plan = row["plan_id"]
    return {"reconciled": reconciled, "activated_plan": activated_plan}


def get_billing_history(user_id: str) -> dict[str, Any]:
    with db.connect() as con:
        payments = [
            dict(r)
            for r in con.execute(
                "SELECT id, plan_id, amount, currency, provider, payment_id, status, created_at, updated_at "
                "FROM payments WHERE user_id=? ORDER BY created_at DESC LIMIT 50",
                (user_id,),
            ).fetchall()
        ]
        subs = [
            dict(r)
            for r in con.execute(
                "SELECT id, plan_id, provider, status, started_at, renewal_date, expires_at, created_at "
                "FROM subscriptions WHERE user_id=? ORDER BY created_at DESC LIMIT 20",
                (user_id,),
            ).fetchall()
        ]
    return {"payments": payments, "subscriptions": subs}
