import uuid
from datetime import datetime
from sqlalchemy import String, ForeignKey, Integer, DateTime, UniqueConstraint, Index, JSON, Boolean, Numeric
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.db import Base, IdMixin, TimestampMixin, SoftDeleteMixin

DOC_TYPES = ["LR", "GR", "POD", "POD_PHOTO", "SIGNATURE", "WEIGHBRIDGE", "LOADING", "UNLOADING", "EXPENSE_RECEIPT",
             "FUEL_RECEIPT", "TOLL_RECEIPT", "GATE_ENTRY", "GATE_EXIT", "INVOICE", "PO", "VEHICLE_DOC", "DRIVER_DOC", "OTHER"]
DOC_STATUSES = ["DRAFT", "SUBMITTED", "VERIFIED", "REJECTED", "SUPERSEDED"]


class Document(Base, IdMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("company_id", "doc_no"),
        UniqueConstraint("verify_token"),
        Index("ix_documents_trip_type", "trip_id", "doc_type"),
    )
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    doc_no: Mapped[str] = mapped_column(String(40))
    doc_type: Mapped[str] = mapped_column(String(20), index=True)
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(15), default="SUBMITTED")
    source: Mapped[str] = mapped_column(String(15), default="UPLOAD")  # UPLOAD|GENERATED|DRIVER_APP|PORTAL
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id"), index=True)
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("orders.id"), index=True)
    trip_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trips.id"), index=True)
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id"))
    driver_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("drivers.id"))
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("invoices.id"), index=True)
    expense_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("expenses.id"))
    external_ref: Mapped[str | None] = mapped_column(String(60))  # e.g. weighbridge slip no.
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    verify_token: Mapped[str] = mapped_column(String(40))  # QR verification
    verified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(String(300))
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    is_duplicate_suspect: Mapped[bool] = mapped_column(Boolean, default=False)
    versions: Mapped[list["DocumentVersion"]] = relationship(order_by="DocumentVersion.version.desc()", lazy="selectin")


class DocumentVersion(Base, IdMixin, TimestampMixin):
    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("document_id", "version"), Index("ix_docver_sha", "company_id", "sha256"))
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(60))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str | None] = mapped_column(String(300))


class OcrExtraction(Base, IdMixin, TimestampMixin):
    """Machine suggestions only. Values become business data only after a human approves them."""
    __tablename__ = "ocr_extractions"
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    provider: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="PENDING_REVIEW")  # PENDING_REVIEW|APPROVED|REJECTED|FAILED
    classified_type: Mapped[str | None] = mapped_column(String(20))
    raw_text: Mapped[str | None] = mapped_column(String)
    extracted: Mapped[dict] = mapped_column(JSON, default=dict)  # suggestions with confidences
    approved_values: Mapped[dict | None] = mapped_column(JSON)
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(String(300))
