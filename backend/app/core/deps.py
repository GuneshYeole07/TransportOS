import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
import jwt
from .db import get_db
from .security import decode_token
from app.models import User, UserSession

COOKIE = "tos_session"
CSRF_HEADER = "x-requested-with"


@dataclass
class Ctx:
    user: User
    company_id: uuid.UUID
    perms: set[str]
    role: str
    scope: str
    branch_id: uuid.UUID | None
    ip: str | None = None
    extra: dict = field(default_factory=dict)

    def can(self, perm: str) -> bool:
        return perm in self.perms


def _token_from_request(request: Request) -> tuple[str | None, bool]:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:], False
    return request.cookies.get(COOKIE), True


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token, via_cookie = _token_from_request(request)
    if not token:
        raise HTTPException(401, "Not authenticated")
    if via_cookie and request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get(CSRF_HEADER) != "TransportOS":
        raise HTTPException(403, "Missing CSRF header")
    try:
        payload = decode_token(token)
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired session")
    sess = db.get(UserSession, uuid.UUID(payload["sid"]))
    if not sess or sess.revoked_at or sess.expires_at < datetime.now(timezone.utc):
        raise HTTPException(401, "Session revoked or expired")
    user = db.get(User, uuid.UUID(payload["sub"]))
    if not user or not user.is_active or user.deleted_at:
        raise HTTPException(401, "User inactive")
    request.state.user = user
    return user


def get_ctx(request: Request, user: User = Depends(current_user)) -> Ctx:
    perms = {p.code for p in user.role.permissions}
    company_id = user.company_id
    if "platform.admin" in perms:
        hdr = request.headers.get("x-company-id")
        if hdr:
            company_id = uuid.UUID(hdr)
    if company_id is None:
        raise HTTPException(400, "Select a company (X-Company-Id) to continue")
    return Ctx(user=user, company_id=company_id, perms=perms, role=user.role.code, scope=user.role.scope,
               branch_id=user.branch_id if user.role.scope == "branch" else None,
               ip=request.client.host if request.client else None)


def require(*perms: str):
    """Authorisation is enforced server-side for every endpoint; the UI only mirrors it."""
    def dep(ctx: Ctx = Depends(get_ctx)) -> Ctx:
        missing = [p for p in perms if p not in ctx.perms]
        if missing:
            raise HTTPException(403, f"Missing permission: {', '.join(missing)}")
        return ctx
    return dep


def require_any(*perms: str):
    def dep(ctx: Ctx = Depends(get_ctx)) -> Ctx:
        if not any(p in ctx.perms for p in perms):
            raise HTTPException(403, f"Requires one of: {', '.join(perms)}")
        return ctx
    return dep


def tenant_get(db: Session, model, obj_id, ctx: Ctx):
    """Fetch an object only if it belongs to the caller's company (and branch, for branch-scoped roles)."""
    obj = db.get(model, obj_id)
    if obj is None or getattr(obj, "company_id", None) != ctx.company_id or getattr(obj, "deleted_at", None):
        raise HTTPException(404, f"{model.__name__} not found")
    if ctx.branch_id and hasattr(obj, "branch_id") and obj.branch_id and obj.branch_id != ctx.branch_id:
        raise HTTPException(404, f"{model.__name__} not found")
    return obj


def scoped(stmt, model, ctx: Ctx):
    stmt = stmt.where(model.company_id == ctx.company_id)
    if hasattr(model, "deleted_at"):
        stmt = stmt.where(model.deleted_at.is_(None))
    if ctx.branch_id and hasattr(model, "branch_id"):
        stmt = stmt.where((model.branch_id == ctx.branch_id) | (model.branch_id.is_(None)))
    return stmt
