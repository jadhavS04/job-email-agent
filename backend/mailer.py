"""Optional SMTP mailer for production password-reset delivery."""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage


def smtp_configured() -> bool:
    return bool(os.getenv("SMTP_HOST", "").strip() and os.getenv("SMTP_FROM", "").strip())


def send_password_reset_email(recipient: str, reset_token: str, base_url: str) -> bool:
    if not smtp_configured():
        return False

    host = os.getenv("SMTP_HOST", "").strip()
    port = int(os.getenv("SMTP_PORT", "587").strip() or "587")
    user = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASS", "").strip()
    sender = os.getenv("SMTP_FROM", "").strip()

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = "Job Email Agent — Password Reset"
    msg.set_content(
        "You requested a password reset for your Job Email Agent account.\n\n"
        f"Reset token: {reset_token}\n"
        f"Application URL: {base_url}\n\n"
        "This token expires in 30 minutes. If you did not request this, ignore this email."
    )

    with smtplib.SMTP(host, port, timeout=15) as server:
        server.starttls()
        if user and password:
            server.login(user, password)
        server.send_message(msg)
    return True
