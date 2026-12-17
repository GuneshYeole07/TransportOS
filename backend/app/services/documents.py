import uuid
from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.audit import audit
from app.core.numbering import next_number
from app.core.security import new_token
from app.integrations.storage import storage, sha256, validate_upload, UploadRejected
from app.models import Document, DocumentVersion, OcrExtraction, Company, Order, Customer, Trip
from app.integrations.ocr import get_provider

OCR_TYPES = {"FUEL_RECEIPT", "TOLL_RECEIPT", "EXPENSE_RECEIPT", "WEIGHBRIDGE", "OTHER", "INVOICE", "PO", "GATE_ENTRY",
             "GATE_EXIT", "LOADING", "UNLOADING"}


def _key(company_id, doc_id, version, filename):
    safe = "".join(ch for ch in filename if ch.isalnum() or ch in "._-")[-80:] or "file"
    return f"{company_id}/{doc_id}/v{version}-{safe}"


def _store_version(db, doc: Document, data: bytes, filename: str, user_id, note=None, content_type=None):
    try:
        ctype = content_type or validate_upload(data)
    except UploadRejected as e:
        raise HTTPException(422, str(e))
    digest = sha256(data)
    dup = db.scalar(select(DocumentVersion).where(DocumentVersion.company_id == doc.company_id,
                                                  DocumentVersion.sha256 == digest,
                                                  DocumentVersion.document_id != doc.id))
    if dup:
        doc.is_duplicate_suspect = True
    key = _key(doc.company_id, doc.id, doc.current_version, filename)
    storage().put(key, data, ctype)
    v = DocumentVersion(company_id=doc.company_id, document_id=doc.id, version=doc.current_version, storage_key=key,
                        filename=filename[:200], content_type=ctype, size_bytes=len(data), sha256=digest,
                        uploaded_by=user_id, note=note)
    db.add(v)
    return v


def create_document(db: Session, ctx, *, doc_type: str, title: str, data: bytes, filename: str, source="UPLOAD",
                    status="SUBMITTED", run_ocr=True, content_type=None, **links) -> Document:
    doc = Document(id=uuid.uuid4(), company_id=ctx.company_id, doc_no=next_number(db, ctx.company_id, "DOC"),
                   doc_type=doc_type, title=title, status=status, source=source, verify_token=new_token(18),
                   uploaded_by=ctx.user.id, current_version=1, **links)
    # infer customer / order links from a trip
    if doc.trip_id and not doc.order_id:
        trip = db.get(Trip, doc.trip_id)
        doc.order_id, doc.customer_id = trip.order_id, trip.customer_id
    db.add(doc)
    db.flush()
    v = _store_version(db, doc, data, filename, ctx.user.id, content_type=content_type)
    audit(db, ctx, "document", doc.id, "create", after={"doc_no": doc.doc_no, "type": doc_type, "sha256": v.sha256})
    if run_ocr and doc_type in OCR_TYPES:
        run_ocr_for(db, doc, data, v.content_type)
    return doc


def add_version(db, ctx, doc: Document, data: bytes, filename: str, note: str | None):
    doc.current_version += 1
    v = _store_version(db, doc, data, filename, ctx.user.id, note)
    if doc.status in ("VERIFIED", "REJECTED"):
        doc.status = "SUBMITTED"  # new evidence requires fresh verification
        doc.verified_at = doc.verified_by = None
    audit(db, ctx, "document", doc.id, "new_version", after={"version": doc.current_version, "sha256": v.sha256})
    return v


def run_ocr_for(db, doc: Document, data: bytes, ctype: str):
    res = get_provider().run(data, ctype)
    db.add(OcrExtraction(company_id=doc.company_id, document_id=doc.id, version=doc.current_version,
                         provider=res.provider, status="FAILED" if res.error else "PENDING_REVIEW",
                         classified_type=res.classified_type, raw_text=(res.text or "")[:20000],
                         extracted=res.fields, confidence=res.confidence, error=res.error))


def set_status(db, ctx, doc: Document, status: str, reason: str | None = None):
    before = doc.status
    if status not in ("VERIFIED", "REJECTED"):
        raise HTTPException(422, "Invalid status")
    if status == "REJECTED" and not reason:
        raise HTTPException(422, "A rejection reason is required")
    doc.status = status
    doc.rejection_reason = reason if status == "REJECTED" else None
    doc.verified_by, doc.verified_at = ctx.user.id, datetime.now(timezone.utc)
    audit(db, ctx, "document", doc.id, f"status:{before}->{status}", {"status": before}, {"status": status, "reason": reason})
    from app.services.invoicing import refresh_readiness_for_trip
    if doc.trip_id:
        refresh_readiness_for_trip(db, doc.trip_id, ctx)


def generate_lr(db, ctx, trip: Trip) -> Document:
    from app.services.pdfs import lorry_receipt_pdf
    if trip.status in ("PLANNED", "CANCELLED"):
        raise HTTPException(409, "Assign vehicle and driver before generating the LR")
    existing = db.scalar(select(Document).where(Document.trip_id == trip.id, Document.doc_type == "LR",
                                                Document.deleted_at.is_(None)))
    company = db.get(Company, ctx.company_id)
    order = db.get(Order, trip.order_id)
    customer = db.get(Customer, trip.customer_id)
    if not trip.lr_number:
        trip.lr_number = next_number(db, ctx.company_id, "LR")
    token = existing.verify_token if existing else new_token(18)
    pdf = lorry_receipt_pdf(company, trip, order, customer, trip.lr_number, token)
    fname = f"{trip.lr_number.replace('/', '-')}.pdf"
    if existing:
        add_version(db, ctx, existing, pdf, fname, "Regenerated")
        existing.status = "VERIFIED"
        return existing
    doc = create_document(db, ctx, doc_type="LR", title=f"Lorry Receipt {trip.lr_number}", data=pdf, filename=fname,
                          source="GENERATED", status="VERIFIED", run_ocr=False, trip_id=trip.id,
                          content_type="application/pdf", external_ref=trip.lr_number)
    doc.verify_token = token
    doc.verified_by, doc.verified_at = ctx.user.id, datetime.now(timezone.utc)
    return doc


def doc_out(doc: Document, include_url=True) -> dict:
    v = doc.versions[0] if doc.versions else None
    return {
        "id": str(doc.id), "doc_no": doc.doc_no, "doc_type": doc.doc_type, "title": doc.title, "status": doc.status,
        "source": doc.source, "trip_id": str(doc.trip_id) if doc.trip_id else None,
        "order_id": str(doc.order_id) if doc.order_id else None,
        "customer_id": str(doc.customer_id) if doc.customer_id else None,
        "invoice_id": str(doc.invoice_id) if doc.invoice_id else None,
        "expense_id": str(doc.expense_id) if doc.expense_id else None,
        "external_ref": doc.external_ref, "version": doc.current_version, "created_at": doc.created_at.isoformat(),
        "verified_at": doc.verified_at.isoformat() if doc.verified_at else None,
        "rejection_reason": doc.rejection_reason, "is_duplicate_suspect": doc.is_duplicate_suspect,
        "content_type": v.content_type if v else None, "filename": v.filename if v else None,
        "size_bytes": v.size_bytes if v else None,
        "url": storage().signed_url(v.storage_key, v.filename) if (v and include_url) else None,
        "verify_token": doc.verify_token,
    }
