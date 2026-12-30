"""Persistent file storage abstraction supporting local/Render disk and S3-compatible object storage."""
from __future__ import annotations

import os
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


def is_configured() -> bool:
    if config.get_storage_backend() != "s3":
        return True
    return all(
        os.getenv(k, "").strip()
        for k in ("S3_BUCKET", "S3_ENDPOINT_URL", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")
    )


def save_bytes(category: str, user_id: str, filename: str, data: bytes, content_type: str = "application/octet-stream") -> str:
    backend = config.get_storage_backend()
    if backend == "s3":
        bucket = _s3_bucket()
        key = f"{category}/{user_id}/{filename}"
        _s3_client().put_object(Bucket=bucket, Key=key, Body=data, ContentType=content_type)
        return f"s3://{bucket}/{key}"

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

    path = Path(storage_ref)
    if not path.exists():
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

    path = Path(storage_ref)
    if path.exists():
        path.unlink(missing_ok=True)
