"""S3-compatible object storage abstraction. Local filesystem in development; S3/MinIO in production."""
import hashlib
import os
from pathlib import Path
from app.core.config import get_settings
from app.core.security import sign_path

ALLOWED = {
    "application/pdf": [b"%PDF"],
    "image/jpeg": [b"\xff\xd8\xff"],
    "image/png": [b"\x89PNG\r\n\x1a\n"],
    "image/webp": [b"RIFF"],
}


class UploadRejected(ValueError):
    pass


def sniff_content_type(data: bytes) -> str:
    """Trust file bytes, not the client's declared type or extension."""
    for ctype, magics in ALLOWED.items():
        if any(data.startswith(m) for m in magics):
            if ctype == "image/webp" and data[8:12] != b"WEBP":
                continue
            return ctype
    raise UploadRejected("Only PDF, JPEG, PNG and WebP files are accepted")


def validate_upload(data: bytes) -> str:
    s = get_settings()
    if not data:
        raise UploadRejected("Empty file")
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise UploadRejected(f"File exceeds {s.max_upload_mb} MB")
    return sniff_content_type(data)


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not str(p).startswith(str(self.root)):
            raise ValueError("invalid key")
        return p

    def put(self, key: str, data: bytes, content_type: str):
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def signed_url(self, key: str, filename: str) -> str:
        exp, sig = sign_path(key)
        return f"/api/v1/files/{key}?exp={exp}&sig={sig}"


class S3Storage:  # pragma: no cover - needs a bucket
    def __init__(self, bucket: str, endpoint: str | None):
        import boto3
        self.bucket = bucket
        self.s3 = boto3.client("s3", endpoint_url=endpoint or None)

    def put(self, key, data, content_type):
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type, ServerSideEncryption="AES256")

    def get(self, key):
        return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def signed_url(self, key, filename):
        return self.s3.generate_presigned_url("get_object", Params={
            "Bucket": self.bucket, "Key": key, "ResponseContentDisposition": f'inline; filename="{filename}"'},
            ExpiresIn=get_settings().signed_url_seconds)


_storage = None


def storage():
    global _storage
    if _storage is None:
        s = get_settings()
        _storage = S3Storage(s.s3_bucket, s.s3_endpoint_url) if s.storage_backend == "s3" else LocalStorage(s.storage_dir)
    return _storage


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
