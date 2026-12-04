"""Lightweight Supabase Storage REST client using stdlib urllib (zero extra dependencies)."""

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional
from app.config import settings
from app.logging_config import logger

_bucket_verified: set[str] = set()


def _headers(service_key: str, content_type: Optional[str] = "application/json") -> dict[str, str]:
    hdrs = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
    }
    if content_type:
        hdrs["Content-Type"] = content_type
    return hdrs


def _request_json(method: str, url: str, service_key: str, payload: Optional[dict] = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=_headers(service_key), method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read().decode("utf-8") or "{}"
            return resp.status, json.loads(body)
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw else {}
        except Exception:
            parsed = {"message": raw}
        return err.code, parsed


def ensure_bucket_exists(bucket: Optional[str] = None) -> None:
    base = settings.get_supabase_base_url()
    key = settings.get_supabase_service_key()
    if not base or not key:
        return
    bucket_name = bucket or settings.SUPABASE_STORAGE_BUCKET
    if bucket_name in _bucket_verified:
        return

    code, body = _request_json(
        "POST",
        f"{base}/storage/v1/bucket",
        key,
        {"id": bucket_name, "name": bucket_name, "public": False},
    )
    if code in (200, 201, 409) or "already exists" in str(body).lower():
        _bucket_verified.add(bucket_name)
    else:
        logger.warning(f"Supabase bucket check returned {code}: {body}")


def create_signed_upload_url(object_key: str, bucket: Optional[str] = None) -> str:
    base = settings.get_supabase_base_url()
    key = settings.get_supabase_service_key()
    if not base or not key:
        raise RuntimeError("Supabase Storage credentials are not configured.")

    bucket_name = bucket or settings.SUPABASE_STORAGE_BUCKET
    ensure_bucket_exists(bucket_name)

    encoded_key = urllib.parse.quote(object_key, safe="/")
    url = f"{base}/storage/v1/object/upload/sign/{bucket_name}/{encoded_key}"
    code, body = _request_json("POST", url, key, {"upsert": False})
    if code not in (200, 201) or "url" not in body:
        raise RuntimeError(f"Failed to create signed upload URL ({code}): {body}")

    signed_rel = str(body["url"])
    if signed_rel.startswith("http"):
        return signed_rel
    if signed_rel.startswith("/storage/v1"):
        return f"{base}{signed_rel}"
    if signed_rel.startswith("/"):
        return f"{base}/storage/v1{signed_rel}"
    return f"{base}/storage/v1/{signed_rel}"


def create_signed_download_url(object_key: str, bucket: Optional[str] = None, expires_in: int = 300) -> str:
    base = settings.get_supabase_base_url()
    key = settings.get_supabase_service_key()
    if not base or not key:
        raise RuntimeError("Supabase Storage credentials are not configured.")

    bucket_name = bucket or settings.SUPABASE_STORAGE_BUCKET
    encoded_key = urllib.parse.quote(object_key, safe="/")
    url = f"{base}/storage/v1/object/sign/{bucket_name}/{encoded_key}"
    code, body = _request_json("POST", url, key, {"expiresIn": expires_in})
    signed_rel = body.get("signedURL") or body.get("signedUrl") or body.get("url")
    if code not in (200, 201) or not signed_rel:
        raise RuntimeError(f"Failed to create signed download URL ({code}): {body}")

    signed_rel = str(signed_rel)
    if signed_rel.startswith("http"):
        return signed_rel
    if signed_rel.startswith("/storage/v1"):
        return f"{base}{signed_rel}"
    if signed_rel.startswith("/"):
        return f"{base}/storage/v1{signed_rel}"
    return f"{base}/storage/v1/{signed_rel}"


def download_object_to_path(object_key: str, dest_path: Path, bucket: Optional[str] = None) -> int:
    base = settings.get_supabase_base_url()
    key = settings.get_supabase_service_key()
    if not base or not key:
        raise RuntimeError("Supabase Storage credentials are not configured.")

    bucket_name = bucket or settings.SUPABASE_STORAGE_BUCKET
    encoded_key = urllib.parse.quote(object_key, safe="/")
    url = f"{base}/storage/v1/object/{bucket_name}/{encoded_key}"
    req = urllib.request.Request(url, headers=_headers(key, content_type=None), method="GET")
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest_path, "wb") as out:
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            total += len(chunk)
    return total


def delete_object(object_key: str, bucket: Optional[str] = None) -> None:
    base = settings.get_supabase_base_url()
    key = settings.get_supabase_service_key()
    if not base or not key:
        return
    bucket_name = bucket or settings.SUPABASE_STORAGE_BUCKET
    encoded_key = urllib.parse.quote(object_key, safe="/")
    url = f"{base}/storage/v1/object/{bucket_name}/{encoded_key}"
    try:
        _request_json("DELETE", url, key)
    except Exception as e:
        logger.warning(f"Failed to delete Supabase object {bucket_name}/{object_key}: {e}")


def parse_storage_ref(storage_identifier: str) -> Optional[tuple[str, str]]:
    """Parse 'sb://<bucket>/<object_key>' -> (bucket, object_key) or None."""
    if not storage_identifier.startswith("sb://"):
        return None
    rest = storage_identifier[5:]
    if "/" not in rest:
        return None
    bucket, obj_key = rest.split("/", 1)
    return bucket, obj_key
