import hmac
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, EmailStr
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.core.db import get_db
from app.core.deps import require, get_ctx, Ctx, tenant_get
from app.core.audit import audit, snapshot
from app.core.security import hash_password, verify_webhook_signature
from app.core.permissions import PERMISSIONS
from app.models import (Company, Branch, User, Role, Permission, Plan, PlanEntitlement, IntegrationConfig, Notification,
                        AuditLog, CommunicationLog)
from app.modules.common import row
from app.services.entitlements import entitlements
import os

router = APIRouter(tags=["administration"])


# ---------- company / branches ----------
class CompanyPatch(BaseModel):
    name: str | None = None
    gstin: str | None = None
    pan: str | None = None
    state_code: str | None = None
    address: str | None = None
    phone: str | None = None
    email: str | None = None
    bank_name: str | None = None
    bank_account: str | None = None
    bank_ifsc: str | None = None
    upi_id: str | None = None


@router.get("/company")
def get_company(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    c = db.get(Company, ctx.company_id)
    plan = db.get(Plan, c.plan_id) if c.plan_id else None
    return row(c, extra={"plan": row(plan) if plan else None, "entitlements": entitlements(db, c.id),
                         "branches": [row(b) for b in db.scalars(select(Branch).where(Branch.company_id == c.id,
                                                                                    Branch.deleted_at.is_(None)))]})


@router.patch("/company")
def update_company(body: CompanyPatch, ctx: Ctx = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    c = db.get(Company, ctx.company_id)
    before = snapshot(c)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(c, k, v)
    audit(db, ctx, "company", c.id, "update", before, snapshot(c))
    db.commit()
    return row(c)


class BranchIn(BaseModel):
    name: str
    code: str = Field(max_length=10)
    city: str | None = None
    address: str | None = None


@router.post("/branches", status_code=201)
def create_branch(body: BranchIn, ctx: Ctx = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    b = Branch(company_id=ctx.company_id, **body.model_dump())
    db.add(b)
    db.commit()
    return row(b)


# ---------- users & roles ----------
class UserIn(BaseModel):
    email: EmailStr
    full_name: str
    phone: str | None = None
    role_code: str
    branch_id: uuid.UUID | None = None
    driver_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    password: str = Field(min_length=10)


def _roles(db, company_id):
    return db.scalars(select(Role).where((Role.company_id.is_(None)) | (Role.company_id == company_id))).all()


@router.get("/users")
def list_users(ctx: Ctx = Depends(require("users.manage")), db: Session = Depends(get_db)):
    return [row(u, extra={"role_code": u.role.code, "role_name": u.role.name})
            for u in db.scalars(select(User).where(User.company_id == ctx.company_id, User.deleted_at.is_(None))
                                .order_by(User.full_name))]


@router.post("/users", status_code=201)
def create_user(body: UserIn, ctx: Ctx = Depends(require("users.manage")), db: Session = Depends(get_db)):
    role = next((r for r in _roles(db, ctx.company_id) if r.code == body.role_code), None)
    if not role or role.code == "super_admin":
        raise HTTPException(422, "Invalid role")
    if role.code == "branch_manager" and not body.branch_id:
        raise HTTPException(422, "Branch managers need a branch")
    if role.code == "driver" and not body.driver_id:
        raise HTTPException(422, "Driver users must be linked to a driver record")
    if role.code == "customer" and not body.customer_id:
        raise HTTPException(422, "Customer users must be linked to a customer")
    if db.scalar(select(User.id).where(User.email == body.email.lower())):
        raise HTTPException(409, "Email already in use")
    u = User(company_id=ctx.company_id, role_id=role.id, email=body.email.lower(), full_name=body.full_name,
             phone=body.phone, branch_id=body.branch_id, driver_id=body.driver_id, customer_id=body.customer_id,
             password_hash=hash_password(body.password))
    db.add(u)
    db.flush()
    audit(db, ctx, "user", u.id, "create", after={"email": u.email, "role": role.code})
    db.commit()
    return row(u, extra={"role_code": role.code})


class UserPatch(BaseModel):
    role_code: str | None = None
    is_active: bool | None = None
    branch_id: uuid.UUID | None = None


@router.patch("/users/{uid}")
def update_user(uid: uuid.UUID, body: UserPatch, ctx: Ctx = Depends(require("users.manage")), db: Session = Depends(get_db)):
    u = tenant_get(db, User, uid, ctx)
    if u.id == ctx.user.id and body.is_active is False:
        raise HTTPException(409, "You cannot deactivate yourself")
    before = {"role": u.role.code, "active": u.is_active}
    if body.role_code:
        role = next((r for r in _roles(db, ctx.company_id) if r.code == body.role_code), None)
        if not role or role.code == "super_admin":
            raise HTTPException(422, "Invalid role")
        u.role_id = role.id
    if body.is_active is not None:
        u.is_active = body.is_active
        if not body.is_active:
            from app.models import UserSession
            for s in db.scalars(select(UserSession).where(UserSession.user_id == u.id, UserSession.revoked_at.is_(None))):
                s.revoked_at = datetime.now(timezone.utc)
    if body.branch_id is not None:
        u.branch_id = body.branch_id
    audit(db, ctx, "user", u.id, "update", before, body.model_dump(mode="json", exclude_unset=True))
    db.commit()
    db.refresh(u)
    return row(u, extra={"role_code": u.role.code})


@router.get("/roles")
def list_roles(ctx: Ctx = Depends(require("users.manage")), db: Session = Depends(get_db)):
    return {"permissions": PERMISSIONS,
            "roles": [{"id": str(r.id), "code": r.code, "name": r.name, "scope": r.scope, "system": r.company_id is None,
                       "permissions": sorted(p.code for p in r.permissions)} for r in _roles(db, ctx.company_id)]}


class RoleIn(BaseModel):
    code: str = Field(pattern=r"^[a-z_]{3,40}$")
    name: str
    scope: str = "company"
    permissions: list[str]


@router.post("/roles", status_code=201)
def create_role(body: RoleIn, ctx: Ctx = Depends(require("users.manage")), db: Session = Depends(get_db)):
    """Companies can define custom roles; system roles are not editable per tenant."""
    bad = set(body.permissions) - set(PERMISSIONS) | ({"platform.admin"} & set(body.permissions))
    if bad:
        raise HTTPException(422, f"Invalid permissions: {sorted(bad)}")
    r = Role(company_id=ctx.company_id, code=body.code, name=body.name, scope=body.scope)
    r.permissions = list(db.scalars(select(Permission).where(Permission.code.in_(body.permissions))))
    db.add(r)
    audit(db, ctx, "role", body.code, "create", after=body.model_dump())
    db.commit()
    return {"id": str(r.id), "code": r.code}


# ---------- plans (platform) ----------
@router.get("/plans")
def plans(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    return [row(p, extra={"entitlements": [row(e) for e in p.entitlements]}) for p in db.scalars(select(Plan))]


class AssignPlanIn(BaseModel):
    company_id: uuid.UUID
    plan_code: str


@router.post("/plans/assign")
def assign_plan(body: AssignPlanIn, ctx: Ctx = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    p = db.scalar(select(Plan).where(Plan.code == body.plan_code))
    c = db.get(Company, body.company_id)
    if not p or not c:
        raise HTTPException(404, "Not found")
    c.plan_id = p.id
    audit(db, ctx, "company", c.id, "plan_assigned", after={"plan": p.code}, company_id=c.id)
    db.commit()
    return {"ok": True}


# ---------- integrations ----------
@router.get("/integrations")
def list_integrations(ctx: Ctx = Depends(require("integrations.manage")), db: Session = Depends(get_db)):
    cfgs = {c.kind: c for c in db.scalars(select(IntegrationConfig).where(IntegrationConfig.company_id == ctx.company_id))}
    catalog = [("WHATSAPP", "meta_cloud", "WhatsApp Business (Meta Cloud API)"), ("EMAIL", "smtp", "Email (SMTP)"),
               ("SMS", "msg91", "SMS (DLT-registered sender)"), ("GPS", "vendor_api", "GPS / telematics"),
               ("OCR", "tesseract", "OCR engine"), ("BANK", "csv_import", "Bank statements"),
               ("LLM", "anthropic", "AI analytics (LLM)")]
    out = []
    for kind, provider, label in catalog:
        c = cfgs.get(kind)
        live_ready = bool(c and c.secret_ref and os.environ.get(c.secret_ref))
        out.append({"kind": kind, "label": label, "provider": c.provider if c else provider,
                    "mode": c.mode if c else "SANDBOX", "enabled": c.enabled if c else False,
                    "sender_identity": c.sender_identity if c else None, "settings": c.settings if c else {},
                    "secret_ref": c.secret_ref if c else None, "secret_present": live_ready,
                    "last_test_at": c.last_test_at.isoformat() if c and c.last_test_at else None,
                    "last_test_result": c.last_test_result if c else None,
                    "implemented": kind in ("WHATSAPP", "EMAIL", "OCR", "BANK"),
                    "note": {"WHATSAPP": "LIVE needs a Meta WABA, approved templates and a token in the referenced env var.",
                             "EMAIL": "LIVE sends via SMTP using credentials from the referenced env var.",
                             "SMS": "Adapter interface ready; provider not yet implemented – always sandbox.",
                             "GPS": "No GPS feed connected. Trip positions are never simulated.",
                             "OCR": "Tesseract runs locally; suggestions always need human approval.",
                             "BANK": "CSV statement import is live. Bank API (account aggregator) not connected.",
                             "LLM": "Rule-based analytics active. An LLM adapter can be enabled with a server-side key."}[kind]})
    return out


class IntegrationIn(BaseModel):
    provider: str
    mode: str = "SANDBOX"
    enabled: bool = True
    sender_identity: str | None = None
    settings: dict = {}
    secret_ref: str | None = Field(None, pattern=r"^[A-Z][A-Z0-9_]{2,80}$")


@router.put("/integrations/{kind}")
def save_integration(kind: str, body: IntegrationIn, ctx: Ctx = Depends(require("integrations.manage")),
                     db: Session = Depends(get_db)):
    if body.mode == "LIVE" and not (body.secret_ref and os.environ.get(body.secret_ref)):
        raise HTTPException(422, "LIVE mode needs a server-side secret (env var named in secret_ref) to be present")
    if any(k.lower() in ("token", "password", "api_key", "secret") for k in body.settings):
        raise HTTPException(422, "Do not put secrets in settings; reference them with secret_ref")
    c = db.scalar(select(IntegrationConfig).where(IntegrationConfig.company_id == ctx.company_id,
                                                 IntegrationConfig.kind == kind))
    if not c:
        c = IntegrationConfig(company_id=ctx.company_id, kind=kind)
        db.add(c)
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    audit(db, ctx, "integration", kind, "save", after=body.model_dump())
    db.commit()
    return row(c)


@router.post("/integrations/{kind}/test")
def test_integration(kind: str, ctx: Ctx = Depends(require("integrations.manage")), db: Session = Depends(get_db)):
    c = db.scalar(select(IntegrationConfig).where(IntegrationConfig.company_id == ctx.company_id,
                                                 IntegrationConfig.kind == kind))
    if kind == "OCR":
        import shutil
        result = "Tesseract available" if shutil.which("tesseract") else "Tesseract binary not found"
    elif not c or c.mode != "LIVE":
        result = "Sandbox mode: messages are recorded locally and NOT delivered to anyone."
    else:
        result = "Live credentials present. Send a manual reminder to a test customer to confirm delivery."
    if c:
        c.last_test_at, c.last_test_result = datetime.now(timezone.utc), result
        db.commit()
    return {"result": result}


@router.post("/webhooks/whatsapp/{company_id}")
async def whatsapp_webhook(company_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    """Delivery receipts from Meta. Rejected unless the X-Hub-Signature-256 HMAC verifies."""
    cfg = db.scalar(select(IntegrationConfig).where(IntegrationConfig.company_id == company_id,
                                                   IntegrationConfig.kind == "WHATSAPP"))
    secret = os.environ.get((cfg.settings or {}).get("app_secret_ref", "")) if cfg else None
    body = await request.body()
    if not secret or not verify_webhook_signature(secret, body, request.headers.get("x-hub-signature-256", "")):
        raise HTTPException(401, "Invalid signature")
    payload = await request.json()
    updated = 0
    for entry in payload.get("entry", []):
        for ch in entry.get("changes", []):
            for st in ch.get("value", {}).get("statuses", []):
                log = db.scalar(select(CommunicationLog).where(CommunicationLog.company_id == company_id,
                                                              CommunicationLog.provider_message_id == st.get("id")))
                if log:
                    log.delivery_status = st.get("status", "").upper()[:20]
                    log.status_updated_at = datetime.now(timezone.utc)
                    updated += 1
    db.commit()
    return {"updated": updated}


# ---------- notifications & audit ----------
@router.get("/notifications")
def notifications(unread: bool = False, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    stmt = select(Notification).where(Notification.user_id == ctx.user.id)
    if unread:
        stmt = stmt.where(Notification.read_at.is_(None))
    items = db.scalars(stmt.order_by(Notification.created_at.desc()).limit(50)).all()
    count = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == ctx.user.id,
                                                                           Notification.read_at.is_(None)))
    return {"unread": count, "items": [row(n) for n in items]}


@router.post("/notifications/read")
def mark_read(ids: list[uuid.UUID] | None = None, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    stmt = select(Notification).where(Notification.user_id == ctx.user.id, Notification.read_at.is_(None))
    if ids:
        stmt = stmt.where(Notification.id.in_(ids))
    for n in db.scalars(stmt):
        n.read_at = datetime.now(timezone.utc)
    db.commit()
    return {"ok": True}


@router.get("/audit")
def audit_log(entity_type: str | None = None, entity_id: str | None = None, financial: bool = False,
              ctx: Ctx = Depends(require("audit.view")), db: Session = Depends(get_db)):
    stmt = select(AuditLog).where(AuditLog.company_id == ctx.company_id)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if financial:
        stmt = stmt.where(AuditLog.is_financial.is_(True))
    return [row(a) for a in db.scalars(stmt.order_by(AuditLog.id.desc()).limit(300))]
