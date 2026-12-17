import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.core.db import get_db
from app.core.deps import require, require_any, Ctx, tenant_get, scoped
from app.core.audit import audit
from app.core.security import verify_signed_path
from app.integrations.storage import storage
from app.models import (Document, DocumentVersion, OcrExtraction, Trip, PodRecord, Expense, FuelRecord, Customer,
                        Vehicle, DriverAdvance)
from app.models.docs import DOC_TYPES
from app.models.finance import EXPENSE_CATEGORIES
from app.modules.common import row, search, page
from app.services.documents import create_document, add_version, set_status, doc_out
from app.services import trips as tripsvc
from app.services.invoicing import refresh_readiness_for_trip
from app.services.fmt import today_ist

router = APIRouter(tags=["documents"])


@router.get("/files/{key:path}")
def get_file(key: str, exp: int, sig: str):
    """Signed, short-lived URLs: no session needed, but the link expires and cannot be forged."""
    if not verify_signed_path(key, exp, sig):
        raise HTTPException(403, "Link expired or invalid")
    data = storage().get(key)
    ctype = "application/pdf" if data.startswith(b"%PDF") else ("image/png" if data.startswith(b"\x89PNG") else
                                                                 "image/webp" if data[8:12] == b"WEBP" else "image/jpeg")
    return Response(data, media_type=ctype, headers={"Cache-Control": "private, max-age=60",
                                                      "X-Content-Type-Options": "nosniff",
                                                      "Content-Disposition": f'inline; filename="{key.rsplit("/", 1)[-1]}"'})


@router.get("/documents")
def list_documents(q: str | None = None, doc_type: str | None = None, status: str | None = None,
                   trip_id: uuid.UUID | None = None, customer_id: uuid.UUID | None = None, duplicates: bool = False,
                   ctx: Ctx = Depends(require("documents.read")), db: Session = Depends(get_db)):
    stmt = scoped(select(Document), Document, ctx).outerjoin(Trip, Document.trip_id == Trip.id)
    stmt = search(stmt, q, Document.doc_no, Document.title, Document.external_ref, Trip.trip_no, Trip.lr_number)
    for col, val in ((Document.doc_type, doc_type), (Document.status, status), (Document.trip_id, trip_id),
                     (Document.customer_id, customer_id)):
        if val:
            stmt = stmt.where(col.in_(val.split(",")) if isinstance(val, str) else col == val)
    if duplicates:
        stmt = stmt.where(Document.is_duplicate_suspect.is_(True))
    docs = page(db, stmt.order_by(Document.created_at.desc()), 300)
    trips = {t.id: t for t in db.scalars(select(Trip).where(Trip.id.in_([d.trip_id for d in docs if d.trip_id])))}
    return [{**doc_out(d, include_url=False), "trip_no": trips[d.trip_id].trip_no if d.trip_id in trips else None}
            for d in docs]


@router.post("/documents", status_code=201)
async def upload_document(file: UploadFile = File(...), doc_type: str = Form(...), title: str | None = Form(None),
                          trip_id: uuid.UUID | None = Form(None), order_id: uuid.UUID | None = Form(None),
                          customer_id: uuid.UUID | None = Form(None), vehicle_id: uuid.UUID | None = Form(None),
                          external_ref: str | None = Form(None),
                          ctx: Ctx = Depends(require("documents.write")), db: Session = Depends(get_db)):
    if doc_type not in DOC_TYPES:
        raise HTTPException(422, "Unknown document type")
    if trip_id:
        tenant_get(db, Trip, trip_id, ctx)
    if customer_id:
        tenant_get(db, Customer, customer_id, ctx)
    data = await file.read()
    d = create_document(db, ctx, doc_type=doc_type, title=title or f"{doc_type} {file.filename}", data=data,
                        filename=file.filename or "upload", trip_id=trip_id, order_id=order_id,
                        customer_id=customer_id, vehicle_id=vehicle_id, external_ref=external_ref)
    db.commit()
    return doc_out(d)


@router.get("/documents/missing")
def missing_documents(ctx: Ctx = Depends(require("documents.read")), db: Session = Depends(get_db)):
    """Delivered/arrived trips missing a customer-required document or approved POD."""
    out = []
    trips = db.scalars(scoped(select(Trip), Trip, ctx).where(Trip.status.in_(["ARRIVED", "DELIVERED", "COMPLETED", "DISPATCHED", "IN_TRANSIT"]))).all()
    for t in trips:
        cust = db.get(Customer, t.customer_id)
        required = [r.doc_type for r in cust.billing_requirements] or ["LR", "POD"]
        have = {d.doc_type: d.status for d in db.scalars(select(Document).where(Document.trip_id == t.id,
                                                                                Document.deleted_at.is_(None)))}
        pod = db.scalar(select(PodRecord).where(PodRecord.trip_id == t.id))
        missing = []
        for r in required:
            st = pod.status if (r == "POD" and pod) else have.get(r)
            if r == "POD" and t.status in ("DISPATCHED", "IN_TRANSIT"):
                continue
            if st not in ("VERIFIED", "APPROVED"):
                missing.append({"doc_type": r, "state": st or "MISSING"})
        if missing:
            out.append({"trip_id": str(t.id), "trip_no": t.trip_no, "customer": cust.name, "status": t.status,
                        "route": f"{t.origin} → {t.destination}", "missing": missing})
    return out


@router.get("/documents/{did}")
def get_document(did: uuid.UUID, ctx: Ctx = Depends(require("documents.read")), db: Session = Depends(get_db)):
    d = tenant_get(db, Document, did, ctx)
    ocr = db.scalars(select(OcrExtraction).where(OcrExtraction.document_id == d.id).order_by(OcrExtraction.created_at.desc())).all()
    dups = []
    if d.is_duplicate_suspect:
        shas = [v.sha256 for v in d.versions]
        dups = [{"id": str(x.id), "doc_no": x.doc_no, "title": x.title} for x in db.scalars(
            select(Document).join(DocumentVersion).where(DocumentVersion.sha256.in_(shas), Document.id != d.id,
                                                         Document.company_id == ctx.company_id))]
    return {**doc_out(d), "duplicates_of": dups,
            "versions": [{**row(v, exclude=("storage_key",)), "url": storage().signed_url(v.storage_key, v.filename)}
                         for v in d.versions],
            "ocr": [row(o) for o in ocr]}


@router.post("/documents/{did}/versions", status_code=201)
async def new_version(did: uuid.UUID, file: UploadFile = File(...), note: str | None = Form(None),
                      ctx: Ctx = Depends(require("documents.write")), db: Session = Depends(get_db)):
    d = tenant_get(db, Document, did, ctx)
    if d.source == "GENERATED":
        raise HTTPException(409, "Generated documents are regenerated, not replaced")
    data = await file.read()
    add_version(db, ctx, d, data, file.filename or "upload", note)
    from app.services.documents import run_ocr_for, OCR_TYPES
    if d.doc_type in OCR_TYPES:
        run_ocr_for(db, d, data, d.versions[0].content_type if d.versions else "image/jpeg")
    if d.trip_id:
        refresh_readiness_for_trip(db, d.trip_id, ctx)
    db.commit()
    db.refresh(d)
    return doc_out(d)


class ReviewIn(BaseModel):
    status: str
    reason: str | None = None


@router.post("/documents/{did}/review")
def review_document(did: uuid.UUID, body: ReviewIn, ctx: Ctx = Depends(require("documents.verify")), db: Session = Depends(get_db)):
    d = tenant_get(db, Document, did, ctx)
    set_status(db, ctx, d, body.status, body.reason)
    db.commit()
    return doc_out(d)


@router.get("/ocr")
def ocr_queue(status: str = "PENDING_REVIEW", ctx: Ctx = Depends(require("documents.read")), db: Session = Depends(get_db)):
    rows = db.scalars(select(OcrExtraction).where(OcrExtraction.company_id == ctx.company_id,
                                                  OcrExtraction.status.in_(status.split(",")))
                      .order_by(OcrExtraction.created_at.desc()).limit(200)).all()
    out = []
    for o in rows:
        d = db.get(Document, o.document_id)
        out.append({**row(o, exclude=("raw_text",)), "document": doc_out(d)})
    return out


class OcrApproveIn(BaseModel):
    values: dict
    apply_to_expense: bool = True


@router.post("/ocr/{oid}/approve")
def approve_ocr(oid: uuid.UUID, body: OcrApproveIn, ctx: Ctx = Depends(require("documents.verify")), db: Session = Depends(get_db)):
    """Human-approved values are the only OCR output that touches business records."""
    o = tenant_get(db, OcrExtraction, oid, ctx)
    if o.status not in ("PENDING_REVIEW", "FAILED"):
        raise HTTPException(409, "Already reviewed")
    o.status, o.approved_values = "APPROVED", body.values
    o.reviewed_by, o.reviewed_at = ctx.user.id, datetime.now(timezone.utc)
    d = db.get(Document, o.document_id)
    applied = None
    if body.apply_to_expense and d.expense_id:
        e = db.get(Expense, d.expense_id)
        if e.status != "PENDING":
            raise HTTPException(409, "Linked expense is no longer pending; values not applied")
        before = {"amount": str(e.amount), "reference_no": e.reference_no}
        if "amount" in body.values:
            e.amount = Decimal(str(body.values["amount"]))
        if "document_no" in body.values:
            e.reference_no = str(body.values["document_no"])[:60]
        if "supplier" in body.values:
            e.vendor = str(body.values["supplier"])[:160]
        if e.fuel and "litres" in body.values:
            e.fuel.litres = Decimal(str(body.values["litres"]))
        applied = {"expense_id": str(e.id)}
        audit(db, ctx, "expense", e.id, "ocr_values_applied", before, body.values, financial=True)
    if "document_no" in body.values and not d.external_ref:
        d.external_ref = str(body.values["document_no"])[:60]
    audit(db, ctx, "ocr", o.id, "approve", after=body.values)
    db.commit()
    return {"ok": True, "applied": applied}


@router.post("/ocr/{oid}/reject")
def reject_ocr(oid: uuid.UUID, ctx: Ctx = Depends(require("documents.verify")), db: Session = Depends(get_db)):
    o = tenant_get(db, OcrExtraction, oid, ctx)
    o.status, o.reviewed_by, o.reviewed_at = "REJECTED", ctx.user.id, datetime.now(timezone.utc)
    db.commit()
    return {"ok": True}


# ---------------- POD ----------------
def pod_out(db, p: PodRecord):
    t = p.trip
    docs = db.scalars(select(Document).where(Document.trip_id == t.id, Document.doc_type.in_(
        ["POD", "POD_PHOTO", "SIGNATURE", "UNLOADING"]), Document.deleted_at.is_(None))).all()
    return row(p, extra={"trip_no": t.trip_no, "route": f"{t.origin} → {t.destination}",
                         "customer": t.customer.name, "vehicle": t.vehicle.registration_no if t.vehicle else None,
                         "driver": t.driver.full_name if t.driver else None, "trip_status": t.status,
                         "lat": None, "documents": [doc_out(d) for d in docs]})


@router.get("/pods")
def list_pods(status: str | None = None, ctx: Ctx = Depends(require_any("pod.verify", "documents.read")),
              db: Session = Depends(get_db)):
    stmt = select(PodRecord).join(Trip).where(PodRecord.company_id == ctx.company_id)
    if ctx.branch_id:
        stmt = stmt.where(Trip.branch_id == ctx.branch_id)
    if status:
        stmt = stmt.where(PodRecord.status.in_(status.split(",")))
    return [pod_out(db, p) for p in db.scalars(stmt.order_by(PodRecord.updated_at.desc()).limit(300))]


async def submit_pod_core(db, ctx, trip: Trip, *, receiver_name, receiver_phone, receiver_designation, delivered_at,
                          delivered_packages, shortage_qty, damage_qty, damage_notes, lat, lng, accuracy, offline,
                          client_ref, photos: list[UploadFile], signature: UploadFile | None, odometer_end=None):
    from app.modules.ops import point
    if trip.status not in ("DISPATCHED", "IN_TRANSIT", "AT_CHECKPOINT", "ARRIVED", "DELIVERED"):
        raise HTTPException(409, f"POD cannot be submitted for a trip in status {trip.status}")
    pod = db.scalar(select(PodRecord).where(PodRecord.trip_id == trip.id))
    if pod and client_ref and pod.client_ref == client_ref:
        return pod  # idempotent replay from offline queue
    if pod and pod.status in ("SUBMITTED", "UNDER_VERIFICATION", "APPROVED"):
        raise HTTPException(409, f"POD already {pod.status.lower().replace('_', ' ')}")
    if not photos:
        raise HTTPException(422, "At least one delivery photo is required")
    if not receiver_name:
        raise HTTPException(422, "Receiver name is required")
    if pod is None:
        pod = PodRecord(company_id=trip.company_id, trip_id=trip.id)
        db.add(pod)
    pod.status, pod.client_ref = "SUBMITTED", client_ref
    pod.receiver_name, pod.receiver_phone, pod.receiver_designation = receiver_name, receiver_phone, receiver_designation
    pod.delivered_at = delivered_at or datetime.now(timezone.utc)
    pod.delivered_packages, pod.shortage_qty, pod.damage_qty, pod.damage_notes = delivered_packages, shortage_qty or 0, damage_qty or 0, damage_notes
    pod.location, pod.location_accuracy_m, pod.captured_offline = point(lat, lng), accuracy, offline
    pod.submitted_by, pod.submitted_at = ctx.user.id, datetime.now(timezone.utc)
    pod.review_notes = None
    db.flush()
    for i, ph in enumerate(photos, 1):
        data = await ph.read()
        create_document(db, ctx, doc_type="POD_PHOTO", title=f"Delivery photo {i} – {trip.trip_no}", data=data,
                        filename=ph.filename or f"pod{i}.jpg", source="DRIVER_APP", status="SUBMITTED", run_ocr=False,
                        trip_id=trip.id)
    if signature is not None:
        data = await signature.read()
        sd = create_document(db, ctx, doc_type="SIGNATURE", title=f"Receiver signature – {trip.trip_no}", data=data,
                             filename=signature.filename or "signature.png", source="DRIVER_APP", status="SUBMITTED",
                             run_ocr=False, trip_id=trip.id)
        pod.signature_document_id = sd.id
    if odometer_end and (not trip.odometer_start or odometer_end >= trip.odometer_start):
        trip.odometer_end = odometer_end
        v = db.get(Vehicle, trip.vehicle_id)
        v.odometer_km = max(v.odometer_km or 0, odometer_end)
    # trip lifecycle: arrive (if needed) then delivered
    for step in ("ARRIVED", "DELIVERED"):
        if trip.status in ("DISPATCHED", "IN_TRANSIT", "AT_CHECKPOINT") and step == "ARRIVED":
            tripsvc.transition(db, trip, "ARRIVED", ctx, "Auto: POD submitted", pod.delivered_at)
        elif trip.status == "ARRIVED" and step == "DELIVERED":
            tripsvc.transition(db, trip, "DELIVERED", ctx, "POD submitted", pod.delivered_at)
    if pod.shortage_qty or pod.damage_qty:
        tripsvc.add_event(db, trip, ctx, "EXCEPTION", reason=f"Shortage {pod.shortage_qty}, damage {pod.damage_qty}: {damage_notes or ''}")
    audit(db, ctx, "pod", pod.id, "submit", after={"trip": trip.trip_no, "offline": offline, "photos": len(photos)})
    from app.services.collections import notify_role
    notify_role(db, trip.company_id, "operations_manager", f"POD submitted: {trip.trip_no}",
                f"Received by {receiver_name}. Shortage {pod.shortage_qty}, damage {pod.damage_qty}.", "/pod", "INFO",
                dedupe=f"pod:{pod.id}:{pod.submitted_at.timestamp()}")
    return pod


@router.post("/trips/{tid}/pod", status_code=201)
async def submit_pod(tid: uuid.UUID, receiver_name: str = Form(...), receiver_phone: str | None = Form(None),
                     receiver_designation: str | None = Form(None), delivered_at: datetime | None = Form(None),
                     delivered_packages: int | None = Form(None), shortage_qty: int = Form(0), damage_qty: int = Form(0),
                     damage_notes: str | None = Form(None), lat: float | None = Form(None), lng: float | None = Form(None),
                     accuracy: int | None = Form(None), offline: bool = Form(False), client_ref: str | None = Form(None),
                     odometer_end: int | None = Form(None),
                     photos: list[UploadFile] = File(default=[]), signature: UploadFile | None = File(None),
                     ctx: Ctx = Depends(require("pod.submit")), db: Session = Depends(get_db)):
    t = tenant_get(db, Trip, tid, ctx)
    if "driver.app" in ctx.perms and t.driver_id != ctx.user.driver_id:
        raise HTTPException(404, "Trip not found")
    pod = await submit_pod_core(db, ctx, t, receiver_name=receiver_name, receiver_phone=receiver_phone,
                                receiver_designation=receiver_designation, delivered_at=delivered_at,
                                delivered_packages=delivered_packages, shortage_qty=shortage_qty, damage_qty=damage_qty,
                                damage_notes=damage_notes, lat=lat, lng=lng, accuracy=accuracy, offline=offline,
                                client_ref=client_ref, photos=photos, signature=signature, odometer_end=odometer_end)
    db.commit()
    return pod_out(db, pod)


class PodReviewIn(BaseModel):
    decision: str  # UNDER_VERIFICATION | APPROVED | REJECTED | RESUBMISSION_REQUIRED
    notes: str | None = None


@router.post("/pods/{pid}/review")
def review_pod(pid: uuid.UUID, body: PodReviewIn, ctx: Ctx = Depends(require("pod.verify")), db: Session = Depends(get_db)):
    p = tenant_get(db, PodRecord, pid, ctx)
    allowed = {"SUBMITTED": {"UNDER_VERIFICATION", "APPROVED", "REJECTED", "RESUBMISSION_REQUIRED"},
               "UNDER_VERIFICATION": {"APPROVED", "REJECTED", "RESUBMISSION_REQUIRED"}}
    if body.decision not in allowed.get(p.status, set()):
        raise HTTPException(409, f"Cannot move POD from {p.status} to {body.decision}")
    if body.decision in ("REJECTED", "RESUBMISSION_REQUIRED") and not body.notes:
        raise HTTPException(422, "Explain what is wrong so the driver can fix it")
    before = p.status
    p.status, p.review_notes = body.decision, body.notes
    p.reviewed_by, p.reviewed_at = ctx.user.id, datetime.now(timezone.utc)
    trip = db.get(Trip, p.trip_id)
    pod_docs = db.scalars(select(Document).where(Document.trip_id == trip.id, Document.doc_type.in_(
        ["POD_PHOTO", "SIGNATURE"]), Document.status == "SUBMITTED")).all()
    if body.decision == "APPROVED":
        for d in pod_docs:
            d.status, d.verified_by, d.verified_at = "VERIFIED", ctx.user.id, datetime.now(timezone.utc)
        if trip.status == "ARRIVED":
            tripsvc.transition(db, trip, "DELIVERED", ctx)
        if trip.status == "DELIVERED":
            tripsvc.transition(db, trip, "COMPLETED", ctx, "POD approved")
    elif body.decision in ("REJECTED", "RESUBMISSION_REQUIRED"):
        for d in pod_docs:
            d.status, d.rejection_reason = "REJECTED", body.notes
    audit(db, ctx, "pod", p.id, f"review:{before}->{body.decision}", after={"notes": body.notes})
    db.flush()
    refresh_readiness_for_trip(db, trip.id, ctx)  # POD approval can make an invoice ready for submission
    db.commit()
    return pod_out(db, p)


# ---------------- expenses ----------------
def expense_out(db, e: Expense):
    t = db.get(Trip, e.trip_id) if e.trip_id else None
    v = db.get(Vehicle, e.vehicle_id) if e.vehicle_id else None
    receipt = db.get(Document, e.receipt_document_id) if e.receipt_document_id else None
    ocr = None
    if receipt:
        o = db.scalar(select(OcrExtraction).where(OcrExtraction.document_id == receipt.id).order_by(OcrExtraction.created_at.desc()))
        ocr = row(o, exclude=("raw_text",)) if o else None
    return row(e, extra={"trip_no": t.trip_no if t else None, "vehicle_no": v.registration_no if v else None,
                         "fuel": row(e.fuel) if e.fuel else None,
                         "receipt": doc_out(receipt) if receipt else None, "ocr": ocr})


@router.get("/expenses")
def list_expenses(status: str | None = None, category: str | None = None, trip_id: uuid.UUID | None = None,
                  vehicle_id: uuid.UUID | None = None, q: str | None = None,
                  ctx: Ctx = Depends(require("expenses.read")), db: Session = Depends(get_db)):
    stmt = scoped(select(Expense), Expense, ctx).outerjoin(Trip, Expense.trip_id == Trip.id)
    stmt = search(stmt, q, Expense.vendor, Expense.reference_no, Trip.trip_no, Expense.notes)
    for col, val in ((Expense.status, status), (Expense.category, category)):
        if val:
            stmt = stmt.where(col.in_(val.split(",")))
    if trip_id:
        stmt = stmt.where(Expense.trip_id == trip_id)
    if vehicle_id:
        stmt = stmt.where(Expense.vehicle_id == vehicle_id)
    return [expense_out(db, e) for e in page(db, stmt.order_by(Expense.expense_date.desc(), Expense.created_at.desc()), 500)]


async def create_expense_core(db, ctx, *, category, amount, expense_date, trip_id, vehicle_id, driver_id, vendor,
                              reference_no, payment_mode, notes, litres, rate_per_litre, odometer_km, station,
                              receipt: UploadFile | None):
    if category not in EXPENSE_CATEGORIES:
        raise HTTPException(422, "Unknown category")
    if amount <= 0:
        raise HTTPException(422, "Amount must be positive")
    trip = None
    if trip_id:
        trip = tenant_get(db, Trip, trip_id, ctx)
        vehicle_id = vehicle_id or trip.vehicle_id
        driver_id = driver_id or trip.driver_id
    if category == "DIESEL" and not (litres and vehicle_id):
        raise HTTPException(422, "Diesel entries need litres and a vehicle")
    e = Expense(company_id=ctx.company_id, trip_id=trip_id, vehicle_id=vehicle_id, driver_id=driver_id,
                category=category, amount=amount, expense_date=expense_date, vendor=vendor, reference_no=reference_no,
                payment_mode=payment_mode, notes=notes, submitted_by=ctx.user.id)
    db.add(e)
    db.flush()
    if category == "DIESEL":
        db.add(FuelRecord(company_id=ctx.company_id, expense_id=e.id, vehicle_id=vehicle_id, trip_id=trip_id,
                          litres=litres, rate_per_litre=rate_per_litre or (Decimal(amount) / Decimal(litres)).quantize(Decimal("0.01")),
                          odometer_km=odometer_km, station=station or vendor))
    if receipt is not None:
        data = await receipt.read()
        dt = {"DIESEL": "FUEL_RECEIPT", "TOLL": "TOLL_RECEIPT"}.get(category, "EXPENSE_RECEIPT")
        d = create_document(db, ctx, doc_type=dt, title=f"{category.title()} receipt {reference_no or ''}".strip(),
                            data=data, filename=receipt.filename or "receipt.jpg",
                            source="DRIVER_APP" if "driver.app" in ctx.perms else "UPLOAD", trip_id=trip_id,
                            vehicle_id=vehicle_id, expense_id=e.id)
        e.receipt_document_id = d.id
    audit(db, ctx, "expense", e.id, "submit", after={"category": category, "amount": str(amount)}, financial=True)
    return e


@router.post("/expenses", status_code=201)
async def create_expense(category: str = Form(...), amount: Decimal = Form(...), expense_date: date = Form(...),
                         trip_id: uuid.UUID | None = Form(None), vehicle_id: uuid.UUID | None = Form(None),
                         driver_id: uuid.UUID | None = Form(None), vendor: str | None = Form(None),
                         reference_no: str | None = Form(None), payment_mode: str = Form("CASH"),
                         notes: str | None = Form(None), litres: Decimal | None = Form(None),
                         rate_per_litre: Decimal | None = Form(None), odometer_km: int | None = Form(None),
                         station: str | None = Form(None), receipt: UploadFile | None = File(None),
                         ctx: Ctx = Depends(require("expenses.submit")), db: Session = Depends(get_db)):
    if "driver.app" in ctx.perms:
        driver_id = ctx.user.driver_id
        if trip_id:
            t = tenant_get(db, Trip, trip_id, ctx)
            if t.driver_id != driver_id:
                raise HTTPException(404, "Trip not found")
    e = await create_expense_core(db, ctx, category=category, amount=amount, expense_date=expense_date, trip_id=trip_id,
                                  vehicle_id=vehicle_id, driver_id=driver_id, vendor=vendor, reference_no=reference_no,
                                  payment_mode=payment_mode, notes=notes, litres=litres, rate_per_litre=rate_per_litre,
                                  odometer_km=odometer_km, station=station, receipt=receipt)
    db.commit()
    return expense_out(db, e)


class ExpenseReviewIn(BaseModel):
    decision: str
    reason: str | None = None
    amount: Decimal | None = None  # approver may correct the amount (audited)


@router.post("/expenses/{eid}/review")
def review_expense(eid: uuid.UUID, body: ExpenseReviewIn, ctx: Ctx = Depends(require("expenses.approve")),
                   db: Session = Depends(get_db)):
    e = tenant_get(db, Expense, eid, ctx)
    if e.status != "PENDING":
        raise HTTPException(409, "Expense already reviewed")
    if e.submitted_by == ctx.user.id and ctx.role not in ("owner",):
        raise HTTPException(403, "You cannot approve your own expense")
    if body.decision not in ("APPROVED", "REJECTED"):
        raise HTTPException(422, "decision must be APPROVED or REJECTED")
    if body.decision == "REJECTED" and not body.reason:
        raise HTTPException(422, "Rejection reason required")
    before = {"status": e.status, "amount": str(e.amount)}
    if body.amount is not None and body.decision == "APPROVED":
        e.amount = body.amount
    e.status, e.rejection_reason = body.decision, body.reason
    e.approved_by, e.approved_at = ctx.user.id, datetime.now(timezone.utc)
    audit(db, ctx, "expense", e.id, f"review:{body.decision}", before, {"status": e.status, "amount": str(e.amount)},
          financial=True)
    db.commit()
    return expense_out(db, e)


@router.get("/expenses/summary")
def expense_summary(ctx: Ctx = Depends(require("expenses.read")), db: Session = Depends(get_db)):
    """Expected vs actual per trip (expected diesel from planned km / expected km/L)."""
    from app.services.analytics import fuel_anomalies
    rows = []
    trips = db.scalars(scoped(select(Trip), Trip, ctx).where(Trip.status.in_(["DELIVERED", "COMPLETED", "ARRIVED"]))
                       .order_by(Trip.dispatched_at.desc()).limit(50)).all()
    diesel_price = db.scalar(select(func.avg(FuelRecord.rate_per_litre)).where(FuelRecord.company_id == ctx.company_id)) or Decimal("92")
    for t in trips:
        km = (t.odometer_end - t.odometer_start) if (t.odometer_end and t.odometer_start) else (t.planned_distance_km or 0)
        exp_diesel = (Decimal(km) / (t.vehicle.expected_kmpl or Decimal(4)) * Decimal(diesel_price)) if t.vehicle else Decimal(0)
        actual = db.execute(select(Expense.category, func.sum(Expense.amount)).where(
            Expense.trip_id == t.id, Expense.status != "REJECTED", Expense.deleted_at.is_(None)).group_by(Expense.category)).all()
        a = {c: float(v) for c, v in actual}
        rows.append({"trip_id": str(t.id), "trip_no": t.trip_no, "km": km, "expected_diesel": round(float(exp_diesel), 2),
                     "actual_diesel": a.get("DIESEL", 0.0), "actual_total": round(sum(a.values()), 2), "by_category": a})
    return {"trips": rows, "fuel_anomalies": fuel_anomalies(db, ctx.company_id),
            "avg_diesel_rate": float(diesel_price)}
