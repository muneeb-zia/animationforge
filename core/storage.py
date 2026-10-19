"""AnimationForge core — MinIO object storage helpers."""

from __future__ import annotations

import hashlib
import shutil
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO


from core.config import get_settings
from core.logging import get_logger
from core.security import safe_join

if TYPE_CHECKING:
    from minio import Minio

logger = get_logger(__name__)

_client: "Minio | None" = None


def get_storage_client() -> "Minio":
    """Return a (lazy-initialized) Minio client singleton."""
    global _client
    if _client is None:
        from minio import Minio

        s = get_settings()
        _client = Minio(
            endpoint=s.minio_endpoint,
            access_key=s.minio_access_key,
            secret_key=s.minio_secret_key,
            secure=s.minio_secure,
        )
        _ensure_bucket(s.minio_bucket)
    return _client


def _ensure_bucket(bucket: str) -> None:
    """Create the default bucket if it does not exist."""
    client = _client
    assert client is not None
    if not client.bucket_exists(bucket):
        client.make_bucket(bucket)
        logger.info("minio.bucket_created", bucket=bucket)


def upload_bytes(
    key: str,
    data: bytes,
    content_type: str = "application/octet-stream",
    bucket: str | None = None,
) -> str:
    """Upload raw bytes and return the object URI."""
    bucket = bucket or get_settings().minio_bucket
    client = get_storage_client()
    client.put_object(
        bucket_name=bucket,
        object_name=key,
        data=BytesIO(data),
        length=len(data),
        content_type=content_type,
    )
    uri = f"s3://{bucket}/{key}"
    logger.info("storage.uploaded", key=key, size=len(data), uri=uri)
    return uri


def upload_file(
    key: str,
    file: BinaryIO,
    length: int,
    content_type: str = "application/octet-stream",
    bucket: str | None = None,
) -> str:
    """Upload a file-like object and return the object URI."""
    bucket = bucket or get_settings().minio_bucket
    client = get_storage_client()
    client.put_object(
        bucket_name=bucket,
        object_name=key,
        data=file,
        length=length,
        content_type=content_type,
    )
    uri = f"s3://{bucket}/{key}"
    logger.info("storage.uploaded", key=key, size=length, uri=uri)
    return uri


def download_bytes(key: str, bucket: str | None = None) -> bytes:
    """Download an object and return its bytes."""
    bucket = bucket or get_settings().minio_bucket
    client = get_storage_client()
    response = client.get_object(bucket, key)
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


def storage_health() -> dict:
    """Quick health check for MinIO connectivity."""
    try:
        client = get_storage_client()
        client.list_buckets()
        return {"status": "healthy"}
    except Exception as exc:
        return {"status": "unhealthy", "error": str(exc)}


# ── Local artifact store (default backend) ───────────────


def project_dir(project_id: str) -> Path:
    """Return (and create) the sandboxed directory that holds a project's files."""
    d = get_settings().data_path / "projects" / str(project_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def resolve_project_file(project_id: str, relative: str) -> Path:
    """Resolve a project-relative path, refusing traversal outside the project."""
    return safe_join(project_dir(project_id), relative)


def relative_to_project(project_id: str, path: Path | str) -> str:
    return Path(path).resolve().relative_to(project_dir(project_id).resolve()).as_posix()


def sha256_file(path: Path | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def delete_project_files(project_id: str) -> None:
    shutil.rmtree(project_dir(project_id), ignore_errors=True)


def mirror_to_object_store(project_id: str, path: Path) -> str | None:
    """Mirror a finished artifact to MinIO when STORAGE_BACKEND=minio."""
    if get_settings().storage_backend != "minio":
        return None
    key = f"projects/{project_id}/{relative_to_project(project_id, path)}"
    try:
        with open(path, "rb") as f:
            return upload_file(key, f, path.stat().st_size)
    except Exception as exc:  # mirroring must never fail a render
        logger.warning("storage.mirror_failed", key=key, error=str(exc))
        return None
