"""Password hashing, session auth, token encryption, file validation, and rate limiting."""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Cookie, Header, HTTPException, Request
from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader

from . import config, db

SESSION_COOKIE_NAME = "jea_session"
SESSION_TTL_DAYS = 14
RESET_TTL_MINUTES = 30
IMAGE_MIME_MAP = {
    "PNG": (".png", "image/png"),
    "JPEG": (".jpg", "image/jpeg"),
    "WEBP": (".webp", "image/webp"),
}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 260_000)
    return f"pbkdf2_sha256$260000${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters_s, salt_b64, dk_b64 = stored.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64.encode())
        expected = base64.b64decode(dk_b64.encode())
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iters_s))
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _fernet() -> Fernet:
    digest = hashlib.sha256(config.get_secret_key().encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("Stored credentials cannot be decrypted with the current SECRET_KEY.") from exc


def create_session(user_id: str) -> tuple[str, str]:
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_token(raw_token)
    expires = (db.utcnow() + timedelta(days=SESSION_TTL_DAYS)).isoformat()
    with db.connect() as con:
        con.execute(
            "INSERT INTO sessions(id, user_id, expires_at, created_at) VALUES(?,?,?,?)",
            (token_hash, user_id, expires, db.iso_now()),
        )
    return raw_token, expires


def revoke_session(raw_token: str) -> None:
    if not raw_token:
        return
    with db.connect() as con:
        con.execute(
            "UPDATE sessions SET revoked_at=? WHERE id=?",
            (db.iso_now(), hash_token(raw_token)),
        )


def _extract_bearer(authorization: str | None) -> str:
    if not authorization:
        return ""
    parts = authorization.strip().split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return ""


def resolve_token_from_request(
    authorization: str | None = None,
    cookie_token: str | None = None,
) -> str:
    return _extract_bearer(authorization) or (cookie_token or "").strip()


def get_current_user(
    request: Request,
    authorization: str | None = Header(default=None),
    jea_session: str | None = Cookie(default=None),
) -> dict[str, Any]:
    token = resolve_token_from_request(authorization, jea_session)
    if not token:
        raise HTTPException(401, "Authentication required.")
    token_hash = hash_token(token)
    now_iso = db.iso_now()
    with db.connect() as con:
        row = con.execute(
            """
            SELECT u.id, u.name, u.email, u.account_status, u.profile_text, u.created_at,
                   s.expires_at, s.revoked_at
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.id = ?
            """,
            (token_hash,),
        ).fetchone()
    if not row or row["revoked_at"] is not None:
        raise HTTPException(401, "Session is invalid or revoked.")
    if row["expires_at"] <= now_iso:
        raise HTTPException(401, "Session expired. Please log in again.")
    if row["account_status"] != "active":
        raise HTTPException(403, "Account is not active.")
    user = dict(row)
    user.pop("expires_at", None)
    user.pop("revoked_at", None)
    return user


def validate_image_upload(filename: str | None, content: bytes) -> tuple[str, str]:
    """Validate screenshot bytes via PIL decoding rather than trusting file extension."""
    if not content or len(content) > config.max_upload_bytes():
        raise ValueError(f"File is empty or exceeds {config.max_upload_bytes() // (1024 * 1024)} MB.")
    try:
        with Image.open(io.BytesIO(content)) as img:
            fmt = (img.format or "").upper()
            img.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError("Uploaded file is not a valid PNG, JPG, or WEBP image.") from exc
    if fmt not in IMAGE_MIME_MAP:
        raise ValueError("Only PNG, JPG, and WEBP screenshots are supported.")
    ext, mime = IMAGE_MIME_MAP[fmt]
    _ = Path(filename or f"screenshot{ext}").name
    return ext, mime


def validate_and_parse_pdf(content: bytes) -> str:
    """Validate PDF magic bytes and extract text using pypdf."""
    if not content or len(content) > config.max_resume_bytes():
        raise ValueError(f"Resume PDF is empty or exceeds {config.max_resume_bytes() // (1024 * 1024)} MB.")
    if not content.lstrip().startswith(b"%PDF-"):
        raise ValueError("Uploaded resume must be a valid PDF file.")
    try:
        reader = PdfReader(io.BytesIO(content))
        chunks = []
        for page in reader.pages[:20]:
            text = page.extract_text() or ""
            if text.strip():
                chunks.append(text.strip())
        return "\n\n".join(chunks)[:24000]
    except Exception as exc:
        raise ValueError("Could not parse PDF resume. Upload a standard text-selectable PDF.") from exc


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= limit:
                raise HTTPException(429, "Too many requests. Please wait a moment and try again.")
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = SlidingWindowLimiter()
