import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Header
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.core.db import get_db
from app.core.deps import require, require_any, Ctx, tenant_get, scoped
from app.core.audit import audit
from app.models import (Invoice, InvoiceItem, InvoiceDocument, InvoiceEvent, InvoiceDeduction, Dispute, Document, Customer,
                        Company, PaymentReminder, CommunicationLog, CustomerResponse, PaymentPromise, Payment,
                        PaymentAllocation, ReminderPolicy, ReminderRule, MessageTemplate, BankStatementLine,
                        BankStatementImport, IdempotencyRecord, Trip, JobRun)
from app.modules.common import row, search, page
from app.services import invoicing as inv_svc
from app.services import collections as col
from app.services import payments as pay
from app.services.documents import doc_out
from app.services.fmt import today_ist, money

router = APIRouter(tags=["finance"])


# ---------------- invoices ----------------
class InvoiceIn(BaseModel):
    customer_id: uuid.UUID
    trip_ids: list[uuid.UUID] = Field(min_length=1)
    invoice_date: date | None = None
    notes: str | None = None
    extra_lines: list[dict] = []


@router.get("/invoices")
def list_invoices(q: str | None = None, status: str | None = None, customer_id: uuid.UUID | None = None,
                  aging: str | None = None, date_from: date | None = None, date_to: date | None = None,
                  branch_id: uuid.UUID | None = None, min_overdue: int | None = None, max_overdue: int | None = None,
                  ctx: Ctx = Depends(require("invoices.read")), db: Session = Depends(get_db)):
    stmt = scoped(select(Invoice), Invoice, ctx).join(Customer)
    stmt = search(stmt, q, Invoice.invoice_no, Customer.name)
    if status:
        stmt = stmt.where(Invoice.status.in_(status.split(",")))
    if customer_id:
        stmt = stmt.where(Invoice.customer_id == customer_id)
    if branch_id:
        stmt = stmt.where(Invoice.branch_id == branch_id)
    if date_from:
        stmt = stmt.where(Invoice.invoice_date >= date_from)
    if date_to:
        stmt = stmt.where(Invoice.invoice_date <= date_to)
    today = today_ist()
    out = [inv_svc.invoice_out(i, today) for i in page(db, stmt.order_by(Invoice.invoice_date.desc(), Invoice.invoice_no.desc()), 500)]
    if aging:
        out = [o for o in out if o["aging"] in aging.split(",")]
    if min_overdue is not None:
        out = [o for o in out if o["overdue_days"] >= min_overdue]
    if max_overdue is not None:
        out = [o for o in out if o["overdue_days"] <= max_overdue]
    return out


@router.post("/invoices", status_code=201)
def create_invoice(body: InvoiceIn, ctx: Ctx = Depends(require("invoices.write")), db: Session = Depends(get_db)):
    inv = inv_svc.create_invoice(db, ctx, body.customer_id, body.trip_ids, body.invoice_date, body.notes, body.extra_lines)
    db.commit()
    return invoice_detail(db, inv)


def invoice_detail(db, inv: Invoice):
    docs = db.scalars(select(Document).join(InvoiceDocument, InvoiceDocument.document_id == Document.id)
                      .where(InvoiceDocument.invoice_id == inv.id)).all()
    pdf = db.scalar(select(Document).where(Document.invoice_id == inv.id, Document.doc_type == "INVOICE")
                    .order_by(Document.created_at.desc()))
    allocs = db.scalars(select(PaymentAllocation).where(PaymentAllocation.invoice_id == inv.id)
                        .order_by(PaymentAllocation.created_at)).all()
    return {
        **inv_svc.invoice_out(inv), "notes": inv.notes, "portal_token": inv.portal_token,
        "acknowledged_at": inv.acknowledged_at.isoformat() if inv.acknowledged_at else None,
        "acknowledged_by_name": inv.acknowledged_by_name, "submission_mode": inv.submission_mode,
        "approved_at": inv.approved_at.isoformat() if inv.approved_at else None,
        "cancelled_reason": inv.cancelled_reason,
        "items": [row(i) for i in inv.items],
        "readiness": inv_svc.readiness(db, inv),
        "allowed_actions": sorted(inv_svc.WORKFLOW_NEXT.get(inv.workflow_status, [])),
        "documents": [doc_out(d) for d in docs], "pdf": doc_out(pdf) if pdf else None,
        "events": [row(e) for e in db.scalars(select(InvoiceEvent).where(InvoiceEvent.invoice_id == inv.id)
                                              .order_by(InvoiceEvent.created_at))],
        "reminders": [row(r) for r in db.scalars(select(PaymentReminder).where(PaymentReminder.invoice_id == inv.id)
                                                 .order_by(PaymentReminder.scheduled_for))],
        "communications": [row(c) for c in db.scalars(select(CommunicationLog).where(CommunicationLog.invoice_id == inv.id)
                                                      .order_by(CommunicationLog.created_at.desc()))],
        "responses": [row(r) for r in db.scalars(select(CustomerResponse).where(CustomerResponse.invoice_id == inv.id)
                                                 .order_by(CustomerResponse.created_at.desc()))],
        "promises": [row(p) for p in db.scalars(select(PaymentPromise).where(PaymentPromise.invoice_id == inv.id)
                                                .order_by(PaymentPromise.created_at.desc()))],
        "disputes": [row(d) for d in db.scalars(select(Dispute).where(Dispute.invoice_id == inv.id)
                                                .order_by(Dispute.created_at.desc()))],
        "deductions": [row(d) for d in db.scalars(select(InvoiceDeduction).where(InvoiceDeduction.invoice_id == inv.id))],
        "allocations": [row(a, extra={"payment_no": db.get(Payment, a.payment_id).payment_no,
                                      "payment_verification": db.get(Payment, a.payment_id).verification,
                                      "payment_ref": db.get(Payment, a.payment_id).reference_no}) for a in allocs],
    }


@router.get("/invoices/{iid}")
def get_invoice(iid: uuid.UUID, ctx: Ctx = Depends(require("invoices.read")), db: Session = Depends(get_db)):
    inv = tenant_get(db, Invoice, iid, ctx)
    inv_svc.refresh_status(db, inv)
    db.commit()
    return invoice_detail(db, inv)


class WorkflowIn(BaseModel):
    to: str
    reason: str | None = None
    note: str | None = None
    mode: str | None = None
    by_name: str | None = None


@router.post("/invoices/{iid}/workflow")
def invoice_workflow(iid: uuid.UUID, body: WorkflowIn, ctx: Ctx = Depends(require("invoices.write")),
                     db: Session = Depends(get_db)):
    inv = tenant_get(db, Invoice, iid, ctx)
    if body.to == "CANCELLED" and "invoices.cancel" not in ctx.perms:
        raise HTTPException(403, "Missing permission: invoices.cancel")
    inv_svc.move_workflow(db, ctx, inv, body.to, reason=body.reason, note=body.note, mode=body.mode, by_name=body.by_name)
    db.commit()
    return invoice_detail(db, inv)


@router.post("/invoices/{iid}/recheck")
def recheck(iid: uuid.UUID, ctx: Ctx = Depends(require("invoices.write")), db: Session = Depends(get_db)):
    inv = tenant_get(db, Invoice, iid, ctx)
    inv_svc.apply_readiness(db, inv, ctx)
    db.commit()
    return invoice_detail(db, inv)


@router.post("/invoices/{iid}/pdf", status_code=201)
def make_pdf(iid: uuid.UUID, ctx: Ctx = Depends(require("invoices.write")), db: Session = Depends(get_db)):
    from app.services.pdfs import invoice_pdf
    from app.services.documents import create_document, add_version
    inv = tenant_get(db, Invoice, iid, ctx)
    company, customer = db.get(Company, ctx.company_id), db.get(Customer, inv.customer_id)
    existing = db.scalar(select(Document).where(Document.invoice_id == inv.id, Document.doc_type == "INVOICE"))
    from app.core.security import new_token
    token = existing.verify_token if existing else new_token(18)
    data = invoice_pdf(company, inv, customer, inv.items, token)
    fname = inv.invoice_no.replace("/", "-") + ".pdf"
    if existing:
        add_version(db, ctx, existing, data, fname, "Regenerated")
        existing.status = "VERIFIED"
        d = existing
    else:
        d = create_document(db, ctx, doc_type="INVOICE", title=f"Tax invoice {inv.invoice_no}", data=data, filename=fname,
                            source="GENERATED", status="VERIFIED", run_ocr=False, invoice_id=inv.id,
                            customer_id=inv.customer_id, content_type="application/pdf", external_ref=inv.invoice_no)
        d.verify_token = token
    db.commit()
    db.refresh(d)
    return doc_out(d)


class DeductionIn(BaseModel):
    kind: str
    amount: Decimal = Field(gt=0)
    reason: str | None = None


@router.post("/invoices/{iid}/deductions", status_code=201)
def add_deduction(iid: uuid.UUID, body: DeductionIn, ctx: Ctx = Depends(require("invoices.write")),
                  db: Session = Depends(get_db)):
    inv = tenant_get(db, Invoice, iid, ctx)
    if body.amount > inv.balance_due:
        raise HTTPException(422, "Deduction exceeds balance due")
    d = InvoiceDeduction(company_id=ctx.company_id, invoice_id=inv.id, **body.model_dump())
    db.add(d)
    db.flush()
    audit(db, ctx, "invoice", inv.id, "deduction_proposed", after=body.model_dump(mode="json"), financial=True)
    db.commit()
    return row(d)


class DecisionIn(BaseModel):
    decision: str


@router.post("/deductions/{did}/decide")
def decide_deduction(did: uuid.UUID, body: DecisionIn, ctx: Ctx = Depends(require("invoices.cancel")),
                     db: Session = Depends(get_db)):
    d = tenant_get(db, InvoiceDeduction, did, ctx)
    if d.status != "PROPOSED" or body.decision not in ("APPROVED", "REJECTED"):
        raise HTTPException(409, "Invalid decision")
    d.status, d.approved_by = body.decision, ctx.user.id
    inv = db.get(Invoice, d.invoice_id)
    db.flush()
    inv_svc.refresh_status(db, inv)
    col.plan_reminders(db, inv)
    audit(db, ctx, "invoice", inv.id, f"deduction_{body.decision.lower()}", after={"amount": str(d.amount), "kind": d.kind},
          financial=True)
    db.commit()
    return row(d)


class DisputeIn(BaseModel):
    category: str
    description: str = Field(min_length=5)
    disputed_amount: Decimal | None = None


@router.post("/invoices/{iid}/disputes", status_code=201)
def raise_dispute(iid: uuid.UUID, body: DisputeIn, ctx: Ctx = Depends(require("collections.manage")),
                  db: Session = Depends(get_db)):
    inv = tenant_get(db, Invoice, iid, ctx)
    d = Dispute(company_id=ctx.company_id, invoice_id=inv.id, raised_by="INTERNAL", **body.model_dump())
    db.add(d)
    db.flush()
    inv_svc.refresh_status(db, inv)
    inv_svc.event(db, inv, ctx, "dispute_opened", detail=body.description)
    audit(db, ctx, "invoice", inv.id, "dispute_opened", after=body.model_dump(mode="json"))
    db.commit()
    return row(d)


class ResolveIn(BaseModel):
    status: str  # UNDER_REVIEW | RESOLVED | REJECTED
    resolution: str | None = None
    resume_reminders: bool = True


@router.post("/disputes/{did}/resolve")
def resolve_dispute(did: uuid.UUID, body: ResolveIn, ctx: Ctx = Depends(require("collections.manage")),
                    db: Session = Depends(get_db)):
    d = tenant_get(db, Dispute, did, ctx)
    if body.status not in ("UNDER_REVIEW", "RESOLVED", "REJECTED"):
        raise HTTPException(422, "Invalid status")
    if body.status != "UNDER_REVIEW" and not body.resolution:
        raise HTTPException(422, "Resolution notes required")
    d.status, d.resolution, d.resume_reminders = body.status, body.resolution, body.resume_reminders
    if body.status != "UNDER_REVIEW":
        d.resolved_by, d.resolved_at = ctx.user.id, datetime.now(timezone.utc)
    inv = db.get(Invoice, d.invoice_id)
    db.flush()
    inv_svc.refresh_status(db, inv)
    # Held reminders: a human decides whether collection resumes.
    for r in db.scalars(select(PaymentReminder).where(PaymentReminder.invoice_id == inv.id,
                                                     PaymentReminder.status == "HELD_FOR_REVIEW")):
        if body.status != "UNDER_REVIEW":
            r.status = "CANCELLED"
            r.status_reason = "Dispute closed; superseded by fresh schedule" if body.resume_reminders else "Dispute closed; reminders stopped by reviewer"
    if body.status != "UNDER_REVIEW":
        if body.resume_reminders:
            col.plan_reminders(db, inv)
        else:
            inv_obj = db.get(Customer, inv.customer_id)  # noqa: F841
    inv_svc.event(db, inv, ctx, f"dispute_{body.status.lower()}", detail=body.resolution)
    audit(db, ctx, "dispute", d.id, body.status, after={"resolution": body.resolution, "resume": body.resume_reminders})
    db.commit()
    return row(d)


@router.get("/disputes")
def list_disputes(status: str | None = None, ctx: Ctx = Depends(require("collections.read")), db: Session = Depends(get_db)):
    stmt = select(Dispute).where(Dispute.company_id == ctx.company_id)
    if status:
        stmt = stmt.where(Dispute.status.in_(status.split(",")))
    out = []
    for d in db.scalars(stmt.order_by(Dispute.created_at.desc())):
        inv = db.get(Invoice, d.invoice_id)
        out.append(row(d, extra={"invoice_no": inv.invoice_no, "customer": inv.customer.name, "balance": str(inv.balance_due)}))
    return out


# ---------------- collections ----------------
class ManualReminderIn(BaseModel):
    channels: list[str] = ["EMAIL", "WHATSAPP"]
    template_code: str = "manual"
    override_dispute: bool = False
    override_reason: str | None = None


@router.post("/invoices/{iid}/remind", status_code=201)
def manual_reminder(iid: uuid.UUID, body: ManualReminderIn, ctx: Ctx = Depends(require("collections.manage")),
                    db: Session = Depends(get_db)):
    inv = tenant_get(db, Invoice, iid, ctx)
    r = col.send_manual(db, ctx, inv, body.channels, body.template_code, body.override_dispute, body.override_reason)
    db.commit()
    return row(r)


class ResponseIn(BaseModel):
    response_type: str
    channel: str = "PHONE"
    responder_name: str | None = None
    amount: Decimal | None = None
    reference: str | None = None
    promised_date: date | None = None
    message: str | None = None


@router.post("/invoices/{iid}/responses", status_code=201)
def log_response(iid: uuid.UUID, body: ResponseIn, ctx: Ctx = Depends(require("collections.manage")),
                 db: Session = Depends(get_db)):
    inv = tenant_get(db, Invoice, iid, ctx)
    r = col.record_response(db, inv, body.response_type, channel=body.channel, name=body.responder_name,
                            amount=body.amount, reference=body.reference, promised_date=body.promised_date,
                            message=body.message, ctx=ctx)
    db.commit()
    return row(r)


@router.get("/receivables")
def receivables(customer_id: uuid.UUID | None = None, ctx: Ctx = Depends(require("collections.read")),
                db: Session = Depends(get_db)):
    today = today_ist()
    stmt = scoped(select(Invoice), Invoice, ctx).where(Invoice.workflow_status != "CANCELLED")
    if customer_id:
        stmt = stmt.where(Invoice.customer_id == customer_id)
    invs = db.scalars(stmt).all()
    for i in invs:
        inv_svc.refresh_status(db, i, today)
    db.commit()
    open_ = [i for i in invs if i.balance_due > 0 and i.workflow_status in inv_svc.COLLECTIBLE]
    wk, mo = today + timedelta(days=7), (today.replace(day=28) + timedelta(days=4)).replace(day=1)
    s = lambda xs: str(money(sum((x.balance_due for x in xs), Decimal(0))))  # noqa: E731
    aging = {}
    for b in ["NOT_DUE", "1_15", "16_30", "31_60", "60_PLUS"]:
        xs = [i for i in open_ if inv_svc.aging_bucket(i, today) == b]
        aging[b] = {"amount": s(xs), "count": len(xs)}
    promises = db.scalars(select(PaymentPromise).where(PaymentPromise.company_id == ctx.company_id,
                                                      PaymentPromise.status == "OPEN").order_by(PaymentPromise.promised_date)).all()
    pre = [i for i in invs if i.workflow_status in ("DRAFT", "DOCUMENTATION_PENDING", "READY_FOR_SUBMISSION")]
    upcoming = db.scalars(select(PaymentReminder).where(PaymentReminder.company_id == ctx.company_id,
                                                       PaymentReminder.status.in_(["SCHEDULED", "HELD_FOR_REVIEW"]))
                          .order_by(PaymentReminder.scheduled_for).limit(25)).all()
    return {
        "as_of": today.isoformat(),
        "totals": {
            "outstanding": s(open_), "overdue": s([i for i in open_ if inv_svc.overdue_days(i, today) > 0]),
            "due_this_week": s([i for i in open_ if today <= i.due_date <= wk]),
            "due_this_month": s([i for i in open_ if today <= i.due_date < mo]),
            "awaiting_approval": s([i for i in open_ if i.workflow_status in ("SUBMITTED", "ACKNOWLEDGED", "UNDER_VERIFICATION")]),
            "disputed": s([i for i in open_ if i.status == "DISPUTED"]),
            "partially_paid": s([i for i in open_ if i.status == "PARTIALLY_PAID"]),
            "promised": str(money(sum((db.get(Invoice, p.invoice_id).balance_due for p in promises), Decimal(0)))),
            "not_yet_billed": s(pre), "total_overdue_days": sum(inv_svc.overdue_days(i, today) for i in open_),
            "count_open": len(open_), "count_overdue": sum(inv_svc.overdue_days(i, today) > 0 for i in open_),
            "count_disputed": sum(i.status == "DISPUTED" for i in open_),
        },
        "aging": aging,
        "promises": [row(p, extra={"invoice_no": db.get(Invoice, p.invoice_id).invoice_no,
                                   "customer": db.get(Invoice, p.invoice_id).customer.name}) for p in promises],
        "upcoming_reminders": [row(r, extra={"invoice_no": r.invoice.invoice_no, "customer": r.invoice.customer.name})
                               for r in upcoming],
        "invoices": [inv_svc.invoice_out(i, today) for i in sorted(open_, key=lambda x: -inv_svc.overdue_days(x, today))],
    }


@router.get("/reminders")
def list_reminders(status: str | None = None, invoice_id: uuid.UUID | None = None,
                   ctx: Ctx = Depends(require("collections.read")), db: Session = Depends(get_db)):
    stmt = select(PaymentReminder).where(PaymentReminder.company_id == ctx.company_id)
    if status:
        stmt = stmt.where(PaymentReminder.status.in_(status.split(",")))
    if invoice_id:
        stmt = stmt.where(PaymentReminder.invoice_id == invoice_id)
    return [row(r, extra={"invoice_no": r.invoice.invoice_no, "customer": r.invoice.customer.name})
            for r in db.scalars(stmt.order_by(PaymentReminder.scheduled_for.desc()).limit(300))]


@router.get("/communications")
def list_comms(customer_id: uuid.UUID | None = None, ctx: Ctx = Depends(require("collections.read")),
               db: Session = Depends(get_db)):
    stmt = select(CommunicationLog).where(CommunicationLog.company_id == ctx.company_id)
    if customer_id:
        stmt = stmt.where(CommunicationLog.customer_id == customer_id)
    invs = {}
    out = []
    for c in db.scalars(stmt.order_by(CommunicationLog.created_at.desc()).limit(300)):
        if c.invoice_id and c.invoice_id not in invs:
            invs[c.invoice_id] = db.get(Invoice, c.invoice_id)
        i = invs.get(c.invoice_id)
        out.append(row(c, extra={"invoice_no": i.invoice_no if i else None, "customer": i.customer.name if i else None}))
    return out


class RunIn(BaseModel):
    as_of: date | None = None  # simulate a future date (demo / testing the schedule)


@router.post("/collections/run")
def run_engine(body: RunIn, ctx: Ctx = Depends(require("collections.manage")), db: Session = Depends(get_db)):
    summary = col.run_engine(db, ctx.company_id, body.as_of, ctx)
    audit(db, ctx, "job", "reminder_engine", "run", after=summary)
    db.commit()
    return summary


@router.get("/collections/runs")
def engine_runs(ctx: Ctx = Depends(require("collections.read")), db: Session = Depends(get_db)):
    return [row(j) for j in db.scalars(select(JobRun).where(JobRun.company_id == ctx.company_id)
                                       .order_by(JobRun.created_at.desc()).limit(20))]


class RuleIn(BaseModel):
    offset_days: int = Field(ge=-60, le=180)
    stage: str
    channels: list[str]
    template_code: str
    escalate_to_role: str | None = None
    priority: str = "NORMAL"
    active: bool = True


class PolicyIn(BaseModel):
    name: str
    is_default: bool = False
    active: bool = True
    send_hour_ist: int = Field(10, ge=0, le=23)
    skip_sundays: bool = True
    rules: list[RuleIn]


def policy_out(db, p: ReminderPolicy):
    custs = db.scalars(select(Customer.name).where(Customer.reminder_policy_id == p.id)).all()
    return row(p, extra={"rules": [row(r) for r in p.rules], "customers": list(custs)})


@router.get("/reminder-policies")
def list_policies(ctx: Ctx = Depends(require("collections.read")), db: Session = Depends(get_db)):
    col.ensure_defaults(db, ctx.company_id)
    db.commit()
    return [policy_out(db, p) for p in db.scalars(select(ReminderPolicy).where(ReminderPolicy.company_id == ctx.company_id)
                                                  .order_by(ReminderPolicy.is_default.desc(), ReminderPolicy.name))]


def _save_policy(db, ctx, p: ReminderPolicy, body: PolicyIn):
    offs = [r.offset_days for r in body.rules]
    if len(offs) != len(set(offs)):
        raise HTTPException(422, "Each rule needs a distinct day offset")
    for r in body.rules:
        bad = set(r.channels) - {"WHATSAPP", "EMAIL", "SMS", "IN_APP"}
        if bad or not r.channels:
            raise HTTPException(422, f"Invalid channels: {bad or 'none'}")
    if body.is_default:
        for other in db.scalars(select(ReminderPolicy).where(ReminderPolicy.company_id == ctx.company_id,
                                                            ReminderPolicy.id != p.id)):
            other.is_default = False
    p.name, p.is_default, p.active, p.send_hour_ist, p.skip_sundays = (body.name, body.is_default, body.active,
                                                                        body.send_hour_ist, body.skip_sundays)
    existing = {r.offset_days: r for r in p.rules}
    keep = set()
    for r in body.rules:
        rr = existing.get(r.offset_days)
        data = r.model_dump()
        data["channels"] = ",".join(r.channels)
        if rr:
            for k, v in data.items():
                setattr(rr, k, v)
        else:
            rr = ReminderRule(**data)
            p.rules.append(rr)
        keep.add(r.offset_days)
    for off, rr in existing.items():
        if off not in keep:
            p.rules.remove(rr)
    db.flush()
    # configuration drives scheduling: rebuild every open invoice's unsent schedule
    n = col.replan_company(db, ctx.company_id)
    audit(db, ctx, "reminder_policy", p.id, "save", after={"rules": [r.model_dump() for r in body.rules], "replanned": n})
    return n


@router.post("/reminder-policies", status_code=201)
def create_policy(body: PolicyIn, ctx: Ctx = Depends(require("collections.configure")), db: Session = Depends(get_db)):
    p = ReminderPolicy(company_id=ctx.company_id, name=body.name)
    db.add(p)
    db.flush()
    n = _save_policy(db, ctx, p, body)
    db.commit()
    return {**policy_out(db, p), "replanned": n}


@router.put("/reminder-policies/{pid}")
def update_policy(pid: uuid.UUID, body: PolicyIn, ctx: Ctx = Depends(require("collections.configure")),
                  db: Session = Depends(get_db)):
    p = tenant_get(db, ReminderPolicy, pid, ctx)
    n = _save_policy(db, ctx, p, body)
    db.commit()
    return {**policy_out(db, p), "replanned": n}


@router.get("/message-templates")
def list_templates(ctx: Ctx = Depends(require("collections.read")), db: Session = Depends(get_db)):
    col.ensure_defaults(db, ctx.company_id)
    db.commit()
    return [row(t) for t in db.scalars(select(MessageTemplate).where(MessageTemplate.company_id == ctx.company_id)
                                       .order_by(MessageTemplate.code, MessageTemplate.channel))]


class TemplateIn(BaseModel):
    subject: str | None = None
    body: str = Field(min_length=10)
    provider_template_name: str | None = None


@router.put("/message-templates/{tid}")
def update_template(tid: uuid.UUID, body: TemplateIn, ctx: Ctx = Depends(require("collections.configure")),
                    db: Session = Depends(get_db)):
    t = tenant_get(db, MessageTemplate, tid, ctx)
    before = {"subject": t.subject, "body": t.body}
    t.subject, t.body, t.provider_template_name = body.subject, body.body, body.provider_template_name
    audit(db, ctx, "message_template", t.id, "update", before, body.model_dump())
    db.commit()
    return row(t)


@router.post("/message-templates/{tid}/preview")
def preview_template(tid: uuid.UUID, invoice_id: uuid.UUID, ctx: Ctx = Depends(require("collections.read")),
                     db: Session = Depends(get_db)):
    t = tenant_get(db, MessageTemplate, tid, ctx)
    inv = tenant_get(db, Invoice, invoice_id, ctx)
    subj, body = col.render(db, inv, t.code, t.channel)
    return {"subject": subj, "body": body}


# ---------------- payments & reconciliation ----------------
class PaymentIn(BaseModel):
    customer_id: uuid.UUID
    amount: Decimal = Field(gt=0)
    payment_date: date
    method: str
    reference_no: str | None = None
    notes: str | None = None
    allocations: list[dict] = []  # [{invoice_id, amount}]


@router.get("/payments")
def list_payments(q: str | None = None, status: str | None = None, verification: str | None = None,
                  customer_id: uuid.UUID | None = None, ctx: Ctx = Depends(require("payments.read")),
                  db: Session = Depends(get_db)):
    stmt = select(Payment).where(Payment.company_id == ctx.company_id).outerjoin(Customer, Payment.customer_id == Customer.id)
    stmt = search(stmt, q, Payment.payment_no, Payment.reference_no, Customer.name)
    if status:
        stmt = stmt.where(Payment.status.in_(status.split(",")))
    if verification:
        stmt = stmt.where(Payment.verification == verification)
    if customer_id:
        stmt = stmt.where(Payment.customer_id == customer_id)
    return [row(p, extra={"customer": p.customer.name if p.customer else None,
                          "allocations": [{"id": str(a.id), "invoice_id": str(a.invoice_id), "invoice_no": a.invoice.invoice_no,
                                           "amount": str(a.amount), "kind": a.kind} for a in p.allocations]})
            for p in page(db, stmt.order_by(Payment.payment_date.desc(), Payment.created_at.desc()), 300)]


@router.post("/payments", status_code=201)
def create_payment(body: PaymentIn, idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8),
                   ctx: Ctx = Depends(require("payments.record")), db: Session = Depends(get_db)):
    """Financial write: requires an Idempotency-Key so retries never double-post."""
    rec = db.scalar(select(IdempotencyRecord).where(IdempotencyRecord.company_id == ctx.company_id,
                                                   IdempotencyRecord.scope == "payment",
                                                   IdempotencyRecord.key == idempotency_key))
    if rec:
        return rec.response
    p, created = pay.record_payment(db, ctx, customer_id=body.customer_id, amount=body.amount,
                                    payment_date=body.payment_date, method=body.method, reference_no=body.reference_no,
                                    idempotency_key=idempotency_key, notes=body.notes)
    if body.allocations:
        pay.allocate(db, ctx, p, [(uuid.UUID(a["invoice_id"]), Decimal(str(a["amount"]))) for a in body.allocations])
    resp = row(p, extra={"note": "Recorded as PENDING verification. Invoice balances change once an authorised user "
                                 "verifies the payment against the bank."})
    db.add(IdempotencyRecord(company_id=ctx.company_id, scope="payment", key=idempotency_key, response=resp))
    db.commit()
    return resp


class AllocIn(BaseModel):
    allocations: list[dict]


@router.post("/payments/{pid}/allocate")
def allocate(pid: uuid.UUID, body: AllocIn, ctx: Ctx = Depends(require("payments.record")), db: Session = Depends(get_db)):
    p = tenant_get(db, Payment, pid, ctx)
    pay.allocate(db, ctx, p, [(uuid.UUID(a["invoice_id"]), Decimal(str(a["amount"]))) for a in body.allocations])
    db.commit()
    return row(p)


@router.post("/payments/{pid}/verify")
def verify_payment(pid: uuid.UUID, ctx: Ctx = Depends(require("payments.reconcile")), db: Session = Depends(get_db)):
    p = tenant_get(db, Payment, pid, ctx)
    if p.recorded_by == ctx.user.id and ctx.role != "owner":
        raise HTTPException(403, "Maker-checker: the person who recorded a payment cannot verify it")
    pay.verify(db, ctx, p)
    db.commit()
    return row(p)


class ReverseIn(BaseModel):
    reason: str = Field(min_length=5)


@router.post("/allocations/{aid}/reverse")
def reverse(aid: uuid.UUID, body: ReverseIn, ctx: Ctx = Depends(require("payments.reconcile")), db: Session = Depends(get_db)):
    a = tenant_get(db, PaymentAllocation, aid, ctx)
    pay.reverse_allocation(db, ctx, a, body.reason)
    db.commit()
    return {"ok": True}


@router.post("/bank-imports", status_code=201)
async def bank_import(file: UploadFile = File(...), ctx: Ctx = Depends(require("payments.record")),
                      db: Session = Depends(get_db)):
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(422, "Statement too large")
    imp = pay.import_statement(db, ctx, file.filename or "statement.csv", data)
    db.commit()
    return row(imp)


@router.get("/bank-lines")
def bank_lines(status: str | None = None, ctx: Ctx = Depends(require("payments.read")), db: Session = Depends(get_db)):
    stmt = select(BankStatementLine).where(BankStatementLine.company_id == ctx.company_id)
    if status:
        stmt = stmt.where(BankStatementLine.status.in_(status.split(",")))
    out = []
    for l in db.scalars(stmt.order_by(BankStatementLine.txn_date.desc()).limit(300)):
        sugg = []
        if l.suggested_invoice_ids:
            for i in l.suggested_invoice_ids.split(","):
                inv = db.get(Invoice, uuid.UUID(i))
                if inv:
                    sugg.append({"id": str(inv.id), "invoice_no": inv.invoice_no, "balance": str(inv.balance_due)})
        cust = db.get(Customer, l.suggested_customer_id) if l.suggested_customer_id else None
        out.append(row(l, extra={"suggested_invoices": sugg, "suggested_customer": cust.name if cust else None}))
    return out


class ReconcileIn(BaseModel):
    customer_id: uuid.UUID
    allocations: list[dict] = []


@router.post("/bank-lines/{lid}/reconcile")
def reconcile(lid: uuid.UUID, body: ReconcileIn, ctx: Ctx = Depends(require("payments.reconcile")),
              db: Session = Depends(get_db)):
    l = tenant_get(db, BankStatementLine, lid, ctx)
    tenant_get(db, Customer, body.customer_id, ctx)
    p = pay.reconcile_line(db, ctx, l, body.customer_id,
                           [(uuid.UUID(a["invoice_id"]), Decimal(str(a["amount"]))) for a in body.allocations])
    db.commit()
    return row(p)


@router.post("/bank-lines/{lid}/ignore")
def ignore_line(lid: uuid.UUID, body: ReverseIn, ctx: Ctx = Depends(require("payments.reconcile")),
                db: Session = Depends(get_db)):
    l = tenant_get(db, BankStatementLine, lid, ctx)
    if l.status == "MATCHED":
        raise HTTPException(409, "Already matched")
    l.status = "IGNORED"
    audit(db, ctx, "bank_line", l.id, "ignore", after={"reason": body.reason}, financial=True)
    db.commit()
    return row(l)
