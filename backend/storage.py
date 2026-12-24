"""Private local/Supabase Storage abstraction."""
from __future__ import annotations
import mimetypes, os
from functools import lru_cache
from pathlib import Path
from . import config

def backend() -> str:
    return os.getenv("STORAGE_BACKEND", "local").strip().lower()

def validate_configuration() -> None:
    if backend() == "supabase":
        if not os.getenv("SUPABASE_URL", "").strip() or not os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip():
            raise RuntimeError("Supabase Storage requires SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.")
    elif backend() != "local":
        raise RuntimeError("STORAGE_BACKEND must be local or supabase.")
    if config.get_app_env() == "production" and backend() != "supabase":
        raise RuntimeError("Production requires STORAGE_BACKEND=supabase.")


def bucket_name() -> str:
    return os.getenv("SUPABASE_STORAGE_BUCKET", "job-email-private").strip()

@lru_cache(maxsize=1)
def _client():
    from supabase import create_client
    url = os.getenv("SUPABASE_URL", "").strip()
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required.")
    return create_client(url, key)

def store_file(relative_key: str, content: bytes, content_type: str) -> str:
    key = relative_key.lstrip("/")
    if not key or ".." in Path(key).parts:
        raise ValueError("Invalid storage object key.")
    if backend() == "supabase":
        _client().storage.from_(bucket_name()).upload(
            key, content, file_options={"content-type": content_type, "upsert": "true"}
        )
        return f"supabase://{bucket_name()}/{key}"
    if backend() != "local":
        raise RuntimeError("STORAGE_BACKEND must be local or supabase.")
    parts = Path(key).parts
    if parts and parts[0] == "resumes":
        target = config.RESUMES_DIR.joinpath(*parts[1:]).resolve()
    elif parts and parts[0] == "screenshots":
        target = config.UPLOADS_DIR.joinpath(*parts[1:]).resolve()
    else:
        target = (config.ROOT / key).resolve()
    allowed_roots = (config.RESUMES_DIR.resolve(), config.UPLOADS_DIR.resolve(), config.ROOT.resolve())
    if not any(root == target or root in target.parents for root in allowed_roots):
        raise ValueError("Invalid local storage path.")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return str(target)

def _parse(storage_path: str):
    if storage_path.startswith("supabase://"):
        bucket, _, key = storage_path[len("supabase://"):].partition("/")
        return bucket, key
    return None

def read_file(storage_path: str) -> bytes:
    parsed = _parse(storage_path)
    if parsed:
        try:
            return _client().storage.from_(parsed[0]).download(parsed[1])
        except Exception as exc:
            raise FileNotFoundError("Stored object unavailable.") from exc
    path = Path(storage_path)
    if not path.is_file():
        raise FileNotFoundError(storage_path)
    return path.read_bytes()

def delete_file(storage_path: str) -> None:
    parsed = _parse(storage_path)
    if parsed:
        _client().storage.from_(parsed[0]).remove([parsed[1]])
    else:
        Path(storage_path).unlink(missing_ok=True)

def guess_content_type(storage_path: str) -> str:
    return mimetypes.guess_type(storage_path)[0] or "application/octet-stream"
