"""External-facing surfaces: driver app, customer portal (login), and public token links (QR verify, pay link)."""
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.db import get_db
from app.core.deps import require, Ctx
from app.models import (Trip, Document, PodRecord, Invoice, InvoiceDocument, Company, Customer, Expense, Order,
                        DriverAdvance)
from app.modules.common import row
from app.modules.documents import submit_pod_core, create_expense_core, expense_out, pod_out
from app.services import trips as tripsvc
from app.services.documents import doc_out
from app.services.invoicing import invoice_out, refresh_status
from app.services.collections import record_response
from app.services.fmt import today_ist

router = APIRouter(tags=["driver-portal-public"])


# ---------------- driver app ----------------
def _driver_trip(db, ctx, tid) -> Trip:
    t = db.get(Trip, tid)
    if not t or t.company_id != ctx.company_id or t.driver_id != ctx.user.driver_id or not ctx.user.driver_id:
        raise HTTPException(404, "Trip not found")
    return t


def driver_trip_out(db, t: Trip):
    pod = db.scalar(select(PodRecord).where(PodRecord.trip_id == t.id))
    docs = db.scalars(select(Document).where(Document.trip_id == t.id, Document.deleted_at.is_(None))).all()
    exps = db.scalars(select(Expense).where(Expense.trip_id == t.id, Expense.deleted_at.is_(None))).all()
    o = t.order
    return {"id": str(t.id), "trip_no": t.trip_no, "status": t.status, "origin": t.origin, "destination": t.destination,
            "pickup_address": o.pickup_address, "delivery_address": o.delivery_address,
            "consignee": o.consignee_name, "goods": o.goods_description, "packages": o.packages,
            "weight_kg": str(o.weight_kg), "vehicle_no": t.vehicle.registration_no if t.vehicle else None,
            "lr_number": t.lr_number, "expected_arrival": t.expected_arrival.isoformat() if t.expected_arrival else None,
            "dispatched_at": t.dispatched_at.isoformat() if t.dispatched_at else None,
            "odometer_start": t.odometer_start,
            "pod": {"status": pod.status, "review_notes": pod.review_notes} if pod else None,
            "documents": [{"id": str(d.id), "doc_type": d.doc_type, "title": d.title, "status": d.status,
                           "url": doc_out(d)["url"]} for d in docs],
            "expenses": [{"id": str(e.id), "category": e.category, "amount": str(e.amount), "status": e.status,
                          "date": e.expense_date.isoformat()} for e in exps],
            "next_statuses": [s for s in sorted(tripsvc.TRANSITIONS.get(t.status, []))
                              if s in ("IN_TRANSIT", "AT_CHECKPOINT", "ARRIVED")]}


@router.get("/driver/trips")
def my_trips(ctx: Ctx = Depends(require("driver.app")), db: Session = Depends(get_db)):
    trips = db.scalars(select(Trip).where(Trip.company_id == ctx.company_id, Trip.driver_id == ctx.user.driver_id,
                                          Trip.deleted_at.is_(None)).order_by(Trip.created_at.desc()).limit(30)).all()
    advances = db.scalars(select(DriverAdvance).where(DriverAdvance.driver_id == ctx.user.driver_id,
                                                      DriverAdvance.status == "OPEN")).all()
    return {"trips": [driver_trip_out(db, t) for t in trips],
            "open_advance": str(sum((a.amount for a in advances), Decimal(0)))}


@router.get("/driver/trips/{tid}")
def my_trip(tid: uuid.UUID, ctx: Ctx = Depends(require("driver.app")), db: Session = Depends(get_db)):
    return driver_trip_out(db, _driver_trip(db, ctx, tid))


class DriverStatusIn(BaseModel):
    status: str
    note: str | None = None
    lat: float | None = None
    lng: float | None = None


@router.post("/driver/trips/{tid}/status")
def my_status(tid: uuid.UUID, body: DriverStatusIn, ctx: Ctx = Depends(require("driver.app")), db: Session = Depends(get_db)):
    t = _driver_trip(db, ctx, tid)
    if body.status not in ("IN_TRANSIT", "AT_CHECKPOINT", "ARRIVED"):
        raise HTTPException(422, "Drivers can mark In transit, At checkpoint or Arrived")
    tripsvc.transition(db, t, body.status, ctx, body.note)
    db.commit()
    return driver_trip_out(db, t)


class DriverDelayIn(BaseModel):
    reason: str = Field(min_length=3)
    delay_minutes: int = Field(ge=5, le=72 * 60)


@router.post("/driver/trips/{tid}/delay")
def my_delay(tid: uuid.UUID, body: DriverDelayIn, ctx: Ctx = Depends(require("driver.app")), db: Session = Depends(get_db)):
    from datetime import timedelta
    t = _driver_trip(db, ctx, tid)
    tripsvc.add_event(db, t, ctx, "DELAY", reason=body.reason, delay=body.delay_minutes)
    t.is_delayed = True
    if t.expected_arrival:
        t.expected_arrival += timedelta(minutes=body.delay_minutes)
    db.commit()
    return driver_trip_out(db, t)


@router.post("/driver/trips/{tid}/pod", status_code=201)
async def my_pod(tid: uuid.UUID, receiver_name: str = Form(...), receiver_phone: str | None = Form(None),
                 receiver_designation: str | None = Form(None), delivered_at: datetime | None = Form(None),
                 delivered_packages: int | None = Form(None), shortage_qty: int = Form(0), damage_qty: int = Form(0),
                 damage_notes: str | None = Form(None), lat: float | None = Form(None), lng: float | None = Form(None),
                 accuracy: int | None = Form(None), offline: bool = Form(False), client_ref: str | None = Form(None),
                 odometer_end: int | None = Form(None), photos: list[UploadFile] = File(default=[]),
                 signature: UploadFile | None = File(None),
                 ctx: Ctx = Depends(require("driver.app")), db: Session = Depends(get_db)):
    t = _driver_trip(db, ctx, tid)
    pod = await submit_pod_core(db, ctx, t, receiver_name=receiver_name, receiver_phone=receiver_phone,
                                receiver_designation=receiver_designation, delivered_at=delivered_at,
                                delivered_packages=delivered_packages, shortage_qty=shortage_qty, damage_qty=damage_qty,
                                damage_notes=damage_notes, lat=lat, lng=lng, accuracy=accuracy, offline=offline,
                                client_ref=client_ref, photos=photos, signature=signature, odometer_end=odometer_end)
    db.commit()
    return {"ok": True, "pod_status": pod.status}


@router.post("/driver/trips/{tid}/expenses", status_code=201)
async def my_expense(tid: uuid.UUID, category: str = Form(...), amount: Decimal = Form(...),
                     expense_date: date | None = Form(None), vendor: str | None = Form(None),
                     reference_no: str | None = Form(None), payment_mode: str = Form("CASH"),
                     litres: Decimal | None = Form(None), odometer_km: int | None = Form(None),
                     notes: str | None = Form(None), receipt: UploadFile | None = File(None),
                     ctx: Ctx = Depends(require("driver.app")), db: Session = Depends(get_db)):
    t = _driver_trip(db, ctx, tid)
    e = await create_expense_core(db, ctx, category=category, amount=amount, expense_date=expense_date or today_ist(),
                                  trip_id=t.id, vehicle_id=t.vehicle_id, driver_id=ctx.user.driver_id, vendor=vendor,
                                  reference_no=reference_no, payment_mode=payment_mode, notes=notes, litres=litres,
                                  rate_per_litre=None, odometer_km=odometer_km, station=vendor, receipt=receipt)
    db.commit()
    return {"ok": True, "id": str(e.id), "status": e.status}


@router.post("/driver/trips/{tid}/documents", status_code=201)
async def my_doc(tid: uuid.UUID, doc_type: str = Form(...), file: UploadFile = File(...),
                 external_ref: str | None = Form(None),
                 ctx: Ctx = Depends(require("driver.app")), db: Session = Depends(get_db)):
    from app.services.documents import create_document
    t = _driver_trip(db, ctx, tid)
    if doc_type not in ("WEIGHBRIDGE", "LOADING", "UNLOADING", "GATE_ENTRY", "GATE_EXIT", "OTHER"):
        raise HTTPException(422, "Drivers can upload weighbridge, loading/unloading, gate or other documents")
    data = await file.read()
    d = create_document(db, ctx, doc_type=doc_type, title=f"{doc_type.title()} – {t.trip_no}", data=data,
                        filename=file.filename or "doc.jpg", source="DRIVER_APP", trip_id=t.id, external_ref=external_ref)
    db.commit()
    return {"ok": True, "id": str(d.id)}


# ---------------- customer portal (authenticated customer users) ----------------
def _customer_id(ctx: Ctx):
    if not ctx.user.customer_id:
        raise HTTPException(403, "Not a customer account")
    return ctx.user.customer_id


@router.get("/portal/summary")
def portal_summary(ctx: Ctx = Depends(require("customer.portal")), db: Session = Depends(get_db)):
    cid = _customer_id(ctx)
    cust = db.get(Customer, cid)
    invs = db.scalars(select(Invoice).where(Invoice.customer_id == cid, Invoice.workflow_status.in_(
        ["SUBMITTED", "ACKNOWLEDGED", "UNDER_VERIFICATION", "APPROVED"])).order_by(Invoice.invoice_date.desc())).all()
    for i in invs:
        refresh_status(db, i)
    db.commit()
    trips = db.scalars(select(Trip).where(Trip.customer_id == cid, Trip.deleted_at.is_(None))
                       .order_by(Trip.created_at.desc()).limit(50)).all()
    return {"customer": cust.name,
            "invoices": [{**invoice_out(i), "portal_token": i.portal_token} for i in invs],
            "shipments": [{"trip_no": t.trip_no, "lr_number": t.lr_number, "route": f"{t.origin} → {t.destination}",
                           "status": t.status, "vehicle_no": t.vehicle.registration_no if t.vehicle else None,
                           "dispatched_at": t.dispatched_at.isoformat() if t.dispatched_at else None,
                           "delivered_at": t.delivered_at.isoformat() if t.delivered_at else None,
                           "order_ref": t.order.customer_ref} for t in trips]}


# ---------------- public token links ----------------
@router.get("/public/verify/{token}")
def verify(token: str, db: Session = Depends(get_db)):
    d = db.scalar(select(Document).where(Document.verify_token == token, Document.deleted_at.is_(None)))
    if not d:
        return {"valid": False, "message": "No document matches this code. It may be forged or withdrawn."}
    company = db.get(Company, d.company_id)
    v = d.versions[0] if d.versions else None
    return {"valid": d.status != "REJECTED", "issuer": company.name, "doc_no": d.doc_no, "doc_type": d.doc_type,
            "reference": d.external_ref, "status": d.status, "issued_at": d.created_at.isoformat(),
            "version": d.current_version, "sha256": v.sha256 if v else None,
            "message": "Authentic document issued via TransportOS." if d.status != "REJECTED" else "This document was rejected."}


def _inv_by_token(db, token) -> Invoice:
    inv = db.scalar(select(Invoice).where(Invoice.portal_token == token))
    if not inv or inv.workflow_status in ("DRAFT", "DOCUMENTATION_PENDING", "READY_FOR_SUBMISSION", "CANCELLED"):
        raise HTTPException(404, "Invoice link is invalid or has been withdrawn")
    return inv


@router.get("/public/invoices/{token}")
def public_invoice(token: str, db: Session = Depends(get_db)):
    inv = _inv_by_token(db, token)
    refresh_status(db, inv)
    db.commit()
    company = db.get(Company, inv.company_id)
    docs = db.scalars(select(Document).join(InvoiceDocument, InvoiceDocument.document_id == Document.id)
                      .where(InvoiceDocument.invoice_id == inv.id, Document.status == "VERIFIED")).all()
    pdf = db.scalar(select(Document).where(Document.invoice_id == inv.id, Document.doc_type == "INVOICE"))
    o = invoice_out(inv)
    return {"invoice": {k: o[k] for k in ("invoice_no", "invoice_date", "due_date", "total", "paid", "balance", "status",
                                         "overdue_days", "customer_name", "subtotal", "cgst", "sgst", "igst")},
            "items": [{"description": i.description, "lr_number": i.lr_number, "vehicle_no": i.vehicle_no,
                       "amount": str(i.amount)} for i in inv.items],
            "payee": {"name": company.name, "bank_name": company.bank_name, "account": company.bank_account,
                      "ifsc": company.bank_ifsc, "upi": company.upi_id},
            "pdf": doc_out(pdf)["url"] if pdf else None,
            "documents": [{"title": d.title, "doc_type": d.doc_type, "url": doc_out(d)["url"]} for d in docs]}


class PublicResponseIn(BaseModel):
    response_type: str
    name: str = Field(min_length=2, max_length=120)
    amount: Decimal | None = None
    reference: str | None = Field(None, max_length=80)
    promised_date: date | None = None
    message: str | None = Field(None, max_length=800)


@router.post("/public/invoices/{token}/respond", status_code=201)
def public_respond(token: str, body: PublicResponseIn, db: Session = Depends(get_db)):
    if body.response_type not in ("PAYMENT_COMPLETED", "PAYMENT_PROMISED", "NEEDS_CLARIFICATION", "DISPUTED",
                                  "PARTIALLY_PAID"):
        raise HTTPException(422, "Unknown response")
    inv = _inv_by_token(db, token)
    record_response(db, inv, body.response_type, channel="PORTAL", name=body.name, amount=body.amount,
                    reference=body.reference, promised_date=body.promised_date, message=body.message)
    db.commit()
    msgs = {"PAYMENT_COMPLETED": "Thank you. Our accounts team will confirm receipt against the bank statement.",
            "PARTIALLY_PAID": "Thank you. We will confirm the amount against the bank statement.",
            "PAYMENT_PROMISED": "Thank you. We have noted your payment date.",
            "DISPUTED": "Your dispute has been recorded. Our accounts manager will contact you.",
            "NEEDS_CLARIFICATION": "Your query has been sent to our accounts team."}
    return {"ok": True, "message": msgs[body.response_type]}
