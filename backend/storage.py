"""Persistent file storage abstraction supporting local disk, S3/R2, and Supabase private Storage."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import config


def _s3_client():
    import boto3

    endpoint = os.getenv("S3_ENDPOINT_URL", "").strip() or None
    region = os.getenv("S3_REGION", "auto").strip() or "auto"
    return boto3.client(
        "s3",
        region_name=region,
        endpoint_url=endpoint,
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID", "").strip() or None,
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY", "").strip() or None,
    )


def _s3_bucket() -> str:
    bucket = os.getenv("S3_BUCKET", "").strip()
    if not bucket:
        raise RuntimeError("S3_BUCKET must be configured when STORAGE_BACKEND=s3.")
    return bucket


def _supabase_settings() -> tuple[str, str, str]:
    raw_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    bucket = (os.getenv("SUPABASE_STORAGE_BUCKET", "apliora-private").strip() or "apliora-private")
    if not raw_url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured when STORAGE_BACKEND=supabase.")
    parsed = urllib.parse.urlsplit(raw_url)
    url = f"{parsed.scheme}://{parsed.netloc}" if (parsed.scheme and parsed.netloc) else raw_url
    return url, key, bucket


def _supabase_request(method: str, url: str, key: str, body: bytes | None = None, headers: dict[str, str] | None = None) -> bytes:
    req_headers = {
        "Authorization": f"Bearer {key}",
        "apikey": key,
        **(headers or {}),
    }
    req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")[:240]
        if exc.code == 404 or "not_found" in detail.lower() or "object not found" in detail.lower():
            raise FileNotFoundError(f"Stored object not found ({detail}).") from exc
        raise RuntimeError(f"Supabase storage HTTP {exc.code}: {detail}") from exc


def is_configured() -> bool:
    backend = config.get_storage_backend()
    if backend == "s3":
        return all(
            os.getenv(k, "").strip()
            for k in ("S3_BUCKET", "S3_ENDPOINT_URL", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")
        )
    if backend == "supabase":
        return bool(os.getenv("SUPABASE_URL", "").strip() and os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip())
    return True


def _clean_key(category: str, user_id: str, filename: str) -> str:
    parts = [p for p in (category, user_id, filename) if p]
    if any(".." in Path(p).parts or "/" in p or "\\" in p for p in parts):
        raise ValueError("Invalid storage object path segment.")
    return "/".join(parts)


def save_bytes(category: str, user_id: str, filename: str, data: bytes, content_type: str = "application/octet-stream") -> str:
    backend = config.get_storage_backend()
    key = _clean_key(category, user_id, filename)
    if backend == "s3":
        bucket = _s3_bucket()
        _s3_client().put_object(Bucket=bucket, Key=key, Body=data, ContentType=content_type)
        return f"s3://{bucket}/{key}"

    if backend == "supabase":
        base_url, service_key, bucket = _supabase_settings()
        encoded_key = urllib.parse.quote(key, safe="/")
        _supabase_request(
            "POST",
            f"{base_url}/storage/v1/object/{urllib.parse.quote(bucket, safe='')}/{encoded_key}",
            service_key,
            body=data,
            headers={"Content-Type": content_type, "x-upsert": "true"},
        )
        return f"supabase://{bucket}/{key}"

    base_dir = config.UPLOADS_DIR if category == "uploads" else config.RESUMES_DIR
    user_dir = base_dir / user_id
    user_dir.mkdir(parents=True, exist_ok=True)
    dest = user_dir / filename
    dest.write_bytes(data)
    return str(dest)


def read_bytes(storage_ref: str) -> bytes:
    if storage_ref.startswith("s3://"):
        rest = storage_ref[5:]
        bucket, key = rest.split("/", 1)
        resp = _s3_client().get_object(Bucket=bucket, Key=key)
        return resp["Body"].read()

    if storage_ref.startswith("supabase://"):
        rest = storage_ref[len("supabase://"):]
        bucket, key = rest.split("/", 1)
        base_url, service_key, _ = _supabase_settings()
        encoded_key = urllib.parse.quote(key, safe="/")
        return _supabase_request(
            "GET",
            f"{base_url}/storage/v1/object/authenticated/{urllib.parse.quote(bucket, safe='')}/{encoded_key}",
            service_key,
        )

    path = Path(storage_ref)
    if not path.is_file():
        raise FileNotFoundError(f"Stored file not found: {storage_ref}")
    return path.read_bytes()


def delete_object(storage_ref: str) -> None:
    if not storage_ref:
        return
    if storage_ref.startswith("s3://"):
        rest = storage_ref[5:]
        bucket, key = rest.split("/", 1)
        _s3_client().delete_object(Bucket=bucket, Key=key)
        return

    if storage_ref.startswith("supabase://"):
        rest = storage_ref[len("supabase://"):]
        bucket, key = rest.split("/", 1)
        base_url, service_key, _ = _supabase_settings()
        _supabase_request(
            "DELETE",
            f"{base_url}/storage/v1/object/{urllib.parse.quote(bucket, safe='')}",
            service_key,
            body=json.dumps({"prefixes": [key]}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        return

    path = Path(storage_ref)
    if path.exists():
        path.unlink(missing_ok=True)
