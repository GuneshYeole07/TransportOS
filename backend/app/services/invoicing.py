from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.core.audit import audit, snapshot
from app.core.numbering import next_number
from app.core.security import new_token
from app.models import (Invoice, InvoiceItem, InvoiceDocument, InvoiceEvent, Trip, Customer, Company, Document,
                        PodRecord, PaymentAllocation, Payment, InvoiceDeduction, Dispute, PaymentReminder)
from app.services.fmt import money, today_ist

BILLABLE_TRIP = {"DELIVERED", "COMPLETED"}
WORKFLOW_NEXT = {
    "DRAFT": {"DOCUMENTATION_PENDING", "READY_FOR_SUBMISSION", "CANCELLED"},
    "DOCUMENTATION_PENDING": {"READY_FOR_SUBMISSION", "CANCELLED"},
    "READY_FOR_SUBMISSION": {"SUBMITTED", "DOCUMENTATION_PENDING", "CANCELLED"},
    "SUBMITTED": {"ACKNOWLEDGED", "UNDER_VERIFICATION", "APPROVED", "CANCELLED"},
    "ACKNOWLEDGED": {"UNDER_VERIFICATION", "APPROVED", "CANCELLED"},
    "UNDER_VERIFICATION": {"APPROVED", "CANCELLED"},
    "APPROVED": {"CANCELLED"},
    "CANCELLED": set(),
}
COLLECTIBLE = {"SUBMITTED", "ACKNOWLEDGED", "UNDER_VERIFICATION", "APPROVED"}
DEFAULT_REQUIRED = ["LR", "POD"]


def event(db, inv, ctx, ev, frm=None, to=None, detail=None):
    db.add(InvoiceEvent(company_id=inv.company_id, invoice_id=inv.id, event=ev, from_status=frm, to_status=to,
                        detail=detail, user_id=ctx.user.id if ctx else None))


def compute_tax(inv: Invoice, company: Company, customer: Customer):
    sub = money(sum((i.amount for i in inv.items), Decimal(0)))
    inv.subtotal = sub
    inv.cgst_amount = inv.sgst_amount = inv.igst_amount = Decimal("0.00")
    if not inv.reverse_charge and inv.gst_rate > 0:
        tax = money(sub * inv.gst_rate / 100)
        if inv.place_of_supply == company.state_code:
            inv.cgst_amount = money(tax / 2)
            inv.sgst_amount = tax - inv.cgst_amount
        else:
            inv.igst_amount = tax
    inv.total_amount = sub + inv.cgst_amount + inv.sgst_amount + inv.igst_amount


def readiness(db: Session, inv: Invoice) -> dict:
    """Checks every trip on the invoice against the customer's billing requirements."""
    customer = db.get(Customer, inv.customer_id)
    required = [r.doc_type for r in customer.billing_requirements] or DEFAULT_REQUIRED
    checks, ok = [], True
    for item in inv.items:
        if not item.trip_id:
            continue
        trip = db.get(Trip, item.trip_id)
        for dt in required:
            if dt == "POD":
                pod = db.scalar(select(PodRecord).where(PodRecord.trip_id == trip.id))
                passed = bool(pod and pod.status == "APPROVED")
                state = pod.status if pod else "MISSING"
            else:
                d = db.scalar(select(Document).where(Document.trip_id == trip.id, Document.doc_type == dt,
                                                     Document.deleted_at.is_(None)).order_by(Document.created_at.desc()))
                passed = bool(d and d.status == "VERIFIED")
                state = d.status if d else "MISSING"
            ok &= passed
            checks.append({"trip_id": str(trip.id), "trip_no": trip.trip_no, "lr_number": trip.lr_number,
                           "doc_type": dt, "state": state, "passed": passed})
    return {"ready": ok and bool(inv.items), "required": required, "checks": checks}


def attach_trip_documents(db, inv: Invoice):
    have = {d for (d,) in db.execute(select(InvoiceDocument.document_id).where(InvoiceDocument.invoice_id == inv.id))}
    for item in inv.items:
        if not item.trip_id:
            continue
        docs = db.scalars(select(Document).where(Document.trip_id == item.trip_id, Document.deleted_at.is_(None),
                                                 Document.status != "REJECTED")).all()
        for d in docs:
            if d.id not in have:
                db.add(InvoiceDocument(invoice_id=inv.id, document_id=d.id, required_type=d.doc_type))
                have.add(d.id)


def apply_readiness(db, inv: Invoice, ctx):
    if inv.workflow_status not in ("DRAFT", "DOCUMENTATION_PENDING", "READY_FOR_SUBMISSION"):
        return
    r = readiness(db, inv)
    new = "READY_FOR_SUBMISSION" if r["ready"] else "DOCUMENTATION_PENDING"
    if new != inv.workflow_status:
        event(db, inv, ctx, "readiness", inv.workflow_status, new,
              "All required documents verified" if r["ready"] else "Waiting for required documents")
        inv.workflow_status = new
    attach_trip_documents(db, inv)
    refresh_status(db, inv)


def refresh_readiness_for_trip(db, trip_id, ctx):
    item = db.scalar(select(InvoiceItem).where(InvoiceItem.trip_id == trip_id))
    if item:
        inv = db.get(Invoice, item.invoice_id)
        db.flush()
        apply_readiness(db, inv, ctx)


def create_invoice(db: Session, ctx, customer_id, trip_ids: list, invoice_date: date | None = None,
                   notes: str | None = None, extra_lines: list[dict] | None = None) -> Invoice:
    customer = db.get(Customer, customer_id)
    if not customer or customer.company_id != ctx.company_id:
        raise HTTPException(404, "Customer not found")
    company = db.get(Company, ctx.company_id)
    trips = db.scalars(select(Trip).where(Trip.id.in_(trip_ids), Trip.company_id == ctx.company_id)).all()
    if len(trips) != len(set(trip_ids)) or not trips:
        raise HTTPException(422, "Select at least one valid trip")
    for t in trips:
        if t.customer_id != customer.id:
            raise HTTPException(422, f"Trip {t.trip_no} belongs to another customer")
        if t.status not in BILLABLE_TRIP:
            raise HTTPException(422, f"Trip {t.trip_no} is not delivered yet")
        if db.scalar(select(InvoiceItem).join(Invoice).where(InvoiceItem.trip_id == t.id,
                                                             Invoice.workflow_status != "CANCELLED")):
            raise HTTPException(409, f"Trip {t.trip_no} is already invoiced")
    idate = invoice_date or today_ist()
    inv = Invoice(company_id=ctx.company_id, branch_id=trips[0].branch_id, customer_id=customer.id,
                  invoice_no=next_number(db, ctx.company_id, "INVOICE", idate), invoice_date=idate,
                  due_date=idate + timedelta(days=customer.payment_terms_days),
                  place_of_supply=customer.state_code, reverse_charge=customer.reverse_charge,
                  gst_rate=Decimal("5.00") if customer.reverse_charge else customer.gst_rate,
                  portal_token=new_token(18), notes=notes, created_by=ctx.user.id, workflow_status="DRAFT")
    for t in trips:
        inv.items.append(InvoiceItem(trip_id=t.id, lr_number=t.lr_number,
                                     vehicle_no=t.vehicle.registration_no if t.vehicle else None,
                                     description=f"Freight {t.origin} to {t.destination} ({t.trip_no})",
                                     quantity=1, rate=t.freight_amount, amount=t.freight_amount))
    for line in extra_lines or []:
        amt = money(line["amount"])
        inv.items.append(InvoiceItem(description=line["description"][:300], quantity=1, rate=amt, amount=amt))
    compute_tax(inv, company, customer)
    inv.balance_due = inv.total_amount
    db.add(inv)
    db.flush()
    event(db, inv, ctx, "created", None, "DRAFT", f"{len(trips)} trip(s)")
    audit(db, ctx, "invoice", inv.id, "create", after=snapshot(inv, ["invoice_no", "total_amount", "due_date"]), financial=True)
    apply_readiness(db, inv, ctx)
    return inv


def has_open_dispute(db, inv) -> bool:
    return bool(db.scalar(select(func.count()).select_from(Dispute).where(
        Dispute.invoice_id == inv.id, Dispute.status.in_(["OPEN", "UNDER_REVIEW"]))))


def refresh_balances(db, inv: Invoice):
    """Only allocations from VERIFIED payments reduce the balance. A customer's claim never does."""
    paid = db.scalar(select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).join(Payment).where(
        PaymentAllocation.invoice_id == inv.id, Payment.verification == "VERIFIED")) or 0
    ded = db.scalar(select(func.coalesce(func.sum(InvoiceDeduction.amount), 0)).where(
        InvoiceDeduction.invoice_id == inv.id, InvoiceDeduction.status == "APPROVED")) or 0
    inv.amount_paid, inv.deductions_amount = money(paid), money(ded)
    inv.balance_due = money(inv.total_amount - inv.amount_paid - inv.deductions_amount)


def refresh_status(db, inv: Invoice, today: date | None = None) -> str:
    today = today or today_ist()
    refresh_balances(db, inv)
    before = inv.status
    w = inv.workflow_status
    if w == "CANCELLED":
        s = "CANCELLED"
    elif inv.balance_due <= 0 and inv.total_amount > 0 and w in COLLECTIBLE:
        s = "PAID"
        inv.paid_at = inv.paid_at or datetime.now(timezone.utc)
    elif has_open_dispute(db, inv):
        s = "DISPUTED"
    elif w in COLLECTIBLE and inv.amount_paid > 0:
        s = "PARTIALLY_PAID"
    elif w in COLLECTIBLE and inv.due_date < today:
        s = "OVERDUE"
    else:
        s = w
    if s != "PAID":
        inv.paid_at = None
    inv.status = s
    if before != s:
        db.add(InvoiceEvent(company_id=inv.company_id, invoice_id=inv.id, event="status", from_status=before, to_status=s))
    if s in ("PAID", "CANCELLED"):
        for r in db.scalars(select(PaymentReminder).where(PaymentReminder.invoice_id == inv.id,
                                                         PaymentReminder.status == "SCHEDULED")):
            r.status, r.status_reason = "CANCELLED", f"Invoice {s.lower()}"
    return s


def move_workflow(db, ctx, inv: Invoice, to: str, **kw):
    frm = inv.workflow_status
    if to not in WORKFLOW_NEXT.get(frm, set()):
        raise HTTPException(409, f"Invoice cannot move from {frm} to {to}")
    if to == "READY_FOR_SUBMISSION" and not readiness(db, inv)["ready"]:
        raise HTTPException(409, "Required documents are not yet verified")
    if to == "CANCELLED":
        if inv.amount_paid > 0:
            raise HTTPException(409, "Reverse payment allocations before cancelling")
        if not kw.get("reason"):
            raise HTTPException(422, "Cancellation reason required")
        inv.cancelled_reason = kw["reason"]
    now = datetime.now(timezone.utc)
    if to == "SUBMITTED":
        inv.submitted_at, inv.submission_mode = now, kw.get("mode") or "EMAIL"
    if to == "ACKNOWLEDGED":
        inv.acknowledged_at, inv.acknowledged_by_name = now, kw.get("by_name")
    if to == "APPROVED":
        inv.approved_at = now
    inv.workflow_status = to
    event(db, inv, ctx, to.lower(), frm, to, kw.get("reason") or kw.get("note"))
    audit(db, ctx, "invoice", inv.id, f"workflow:{frm}->{to}", {"workflow_status": frm}, {"workflow_status": to},
          financial=True)
    refresh_status(db, inv)
    from app.services.collections import plan_reminders
    db.flush()
    plan_reminders(db, inv)


def overdue_days(inv: Invoice, today: date | None = None) -> int:
    today = today or today_ist()
    if inv.balance_due <= 0 or inv.workflow_status == "CANCELLED":
        return 0
    return max(0, (today - inv.due_date).days)


def aging_bucket(inv: Invoice, today: date | None = None) -> str:
    d = overdue_days(inv, today)
    if d == 0:
        return "NOT_DUE"
    if d <= 15:
        return "1_15"
    if d <= 30:
        return "16_30"
    if d <= 60:
        return "31_60"
    return "60_PLUS"


def invoice_out(inv: Invoice, today=None) -> dict:
    return {
        "id": str(inv.id), "invoice_no": inv.invoice_no, "customer_id": str(inv.customer_id),
        "customer_name": inv.customer.name if inv.customer else None,
        "invoice_date": inv.invoice_date.isoformat(), "due_date": inv.due_date.isoformat(),
        "subtotal": str(inv.subtotal), "cgst": str(inv.cgst_amount), "sgst": str(inv.sgst_amount),
        "igst": str(inv.igst_amount), "gst_rate": str(inv.gst_rate), "reverse_charge": inv.reverse_charge,
        "total": str(inv.total_amount), "paid": str(inv.amount_paid), "deductions": str(inv.deductions_amount),
        "balance": str(inv.balance_due), "status": inv.status, "workflow_status": inv.workflow_status,
        "overdue_days": overdue_days(inv, today), "aging": aging_bucket(inv, today),
        "submitted_at": inv.submitted_at.isoformat() if inv.submitted_at else None,
        "branch_id": str(inv.branch_id) if inv.branch_id else None, "place_of_supply": inv.place_of_supply,
        "sac_code": inv.sac_code,
    }
