import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone
import bcrypt
import jwt
from .config import get_settings

ALGO = "HS256"


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def create_access_token(user_id: str, session_id: str) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    payload = {"sub": user_id, "sid": session_id, "iat": now, "exp": now + timedelta(minutes=s.access_token_minutes)}
    return jwt.encode(payload, s.secret_key, algorithm=ALGO)


def decode_token(token: str) -> dict:
    return jwt.decode(token, get_settings().secret_key, algorithms=[ALGO])


def new_token(nbytes: int = 24) -> str:
    return secrets.token_urlsafe(nbytes)


def _sign(msg: str) -> str:
    return hmac.new(get_settings().secret_key.encode(), msg.encode(), hashlib.sha256).hexdigest()


def sign_path(key: str, ttl: int | None = None) -> tuple[int, str]:
    exp = int(time.time()) + (ttl or get_settings().signed_url_seconds)
    return exp, _sign(f"{key}:{exp}")


def verify_signed_path(key: str, exp: int, sig: str) -> bool:
    if exp < int(time.time()):
        return False
    return hmac.compare_digest(_sign(f"{key}:{exp}"), sig)


def verify_webhook_signature(secret: str, body: bytes, signature: str) -> bool:
    """Generic HMAC-SHA256 webhook verification (e.g. Meta WhatsApp `X-Hub-Signature-256`)."""
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")
