from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import current_user, get_ctx, Ctx, COOKIE
from app.core.security import verify_password, create_access_token
from app.core.audit import audit
from app.models import User, UserSession, Company, Branch, Driver, Customer

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower().strip(), User.deleted_at.is_(None)))
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    s = get_settings()
    sess = UserSession(user_id=user.id, expires_at=datetime.now(timezone.utc) + timedelta(minutes=s.access_token_minutes),
                       ip=request.client.host if request.client else None,
                       user_agent=(request.headers.get("user-agent") or "")[:300])
    db.add(sess)
    user.last_login_at = datetime.now(timezone.utc)
    db.flush()
    token = create_access_token(str(user.id), str(sess.id))
    response.set_cookie(COOKIE, token, httponly=True, secure=s.cookie_secure, samesite="lax",
                        max_age=s.access_token_minutes * 60, path="/")
    audit(db, None, "user", user.id, "login", company_id=user.company_id, actor=user.full_name)
    db.commit()
    return {"ok": True, "token": token}


@router.post("/logout")
def logout(request: Request, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from app.core.security import decode_token
    token = request.cookies.get(COOKIE) or request.headers.get("authorization", "")[7:]
    try:
        sid = decode_token(token)["sid"]
        sess = db.get(UserSession, __import__("uuid").UUID(sid))
        sess.revoked_at = datetime.now(timezone.utc)
        db.commit()
    except Exception:
        pass
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    u = ctx.user
    company = db.get(Company, ctx.company_id)
    companies = []
    if "platform.admin" in ctx.perms:
        companies = [{"id": str(c.id), "name": c.name} for c in db.scalars(select(Company).order_by(Company.name))]
    branch = db.get(Branch, u.branch_id) if u.branch_id else None
    return {
        "id": str(u.id), "full_name": u.full_name, "email": u.email, "role": ctx.role, "role_name": u.role.name,
        "scope": ctx.scope, "permissions": sorted(ctx.perms),
        "company": {"id": str(company.id), "name": company.name, "code": company.code},
        "branch": {"id": str(branch.id), "name": branch.name} if branch else None,
        "driver_id": str(u.driver_id) if u.driver_id else None,
        "customer_id": str(u.customer_id) if u.customer_id else None, "companies": companies,
    }
