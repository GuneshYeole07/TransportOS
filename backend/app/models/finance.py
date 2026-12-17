import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import (String, ForeignKey, Integer, Date, DateTime, Numeric, UniqueConstraint, Index, Text, Boolean,
                        CheckConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.db import Base, IdMixin, TimestampMixin, SoftDeleteMixin

Money = Numeric(14, 2)

EXPENSE_CATEGORIES = ["DIESEL", "TOLL", "PARKING", "DRIVER_ALLOWANCE", "LOADING", "UNLOADING", "MAINTENANCE",
                      "POLICE_RTO", "MISC"]


class Expense(Base, IdMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "expenses"
    __table_args__ = (Index("ix_expenses_trip", "trip_id"), CheckConstraint("amount >= 0", name="ck_expense_amount"))
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    trip_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trips.id"))
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id"), index=True)
    driver_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("drivers.id"))
    category: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal] = mapped_column(Money)
    expense_date: Mapped[date] = mapped_column(Date)
    vendor: Mapped[str | None] = mapped_column(String(160))
    reference_no: Mapped[str | None] = mapped_column(String(60))
    payment_mode: Mapped[str] = mapped_column(String(20), default="CASH")  # CASH|FASTAG|FUEL_CARD|UPI|BANK|ADVANCE
    notes: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(15), default="PENDING")  # PENDING|APPROVED|REJECTED
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(String(300))
    receipt_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id", use_alter=True))
    fuel: Mapped["FuelRecord | None"] = relationship(back_populates="expense", uselist=False, lazy="joined")


class FuelRecord(Base, IdMixin, TimestampMixin):
    __tablename__ = "fuel_records"
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    expense_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("expenses.id", ondelete="CASCADE"), unique=True)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id"), index=True)
    trip_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trips.id"))
    litres: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    rate_per_litre: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    odometer_km: Mapped[int | None] = mapped_column(Integer)
    station: Mapped[str | None] = mapped_column(String(160))
    full_tank: Mapped[bool] = mapped_column(Boolean, default=True)
    expense: Mapped[Expense] = relationship(back_populates="fuel")


class DriverAdvance(Base, IdMixin, TimestampMixin):
    __tablename__ = "driver_advances"
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    driver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("drivers.id"), index=True)
    trip_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trips.id"))
    amount: Mapped[Decimal] = mapped_column(Money)
    given_on: Mapped[date] = mapped_column(Date)
    mode: Mapped[str] = mapped_column(String(15), default="CASH")
    settled_amount: Mapped[Decimal] = mapped_column(Money, default=0)  # approved expenses adjusted against it
    returned_amount: Mapped[Decimal] = mapped_column(Money, default=0)
    status: Mapped[str] = mapped_column(String(15), default="OPEN")  # OPEN|SETTLED
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    given_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


INVOICE_STATUSES = ["DRAFT", "DOCUMENTATION_PENDING", "READY_FOR_SUBMISSION", "SUBMITTED", "ACKNOWLEDGED",
                    "UNDER_VERIFICATION", "APPROVED", "DISPUTED", "PARTIALLY_PAID", "PAID", "OVERDUE", "CANCELLED"]


class Invoice(Base, IdMixin, TimestampMixin):
    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("company_id", "invoice_no"),
        UniqueConstraint("portal_token"),
        Index("ix_invoices_company_status_due", "company_id", "status", "due_date"),
        CheckConstraint("total_amount >= 0", name="ck_invoice_total"),
    )
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id"))
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    invoice_no: Mapped[str] = mapped_column(String(30))
    invoice_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    place_of_supply: Mapped[str] = mapped_column(String(2))
    sac_code: Mapped[str] = mapped_column(String(10), default="996511")  # road transport of goods
    reverse_charge: Mapped[bool] = mapped_column(Boolean, default=False)
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("12.00"))
    subtotal: Mapped[Decimal] = mapped_column(Money, default=0)
    cgst_amount: Mapped[Decimal] = mapped_column(Money, default=0)
    sgst_amount: Mapped[Decimal] = mapped_column(Money, default=0)
    igst_amount: Mapped[Decimal] = mapped_column(Money, default=0)
    total_amount: Mapped[Decimal] = mapped_column(Money, default=0)
    amount_paid: Mapped[Decimal] = mapped_column(Money, default=0)  # sum of approved allocations
    deductions_amount: Mapped[Decimal] = mapped_column(Money, default=0)  # sum of approved deductions
    balance_due: Mapped[Decimal] = mapped_column(Money, default=0)
    # workflow_status: document/approval progress (DRAFT..APPROVED / CANCELLED), set by people and readiness checks.
    # status: effective status shown to users = workflow_status overlaid with payment facts (PAID, PARTIALLY_PAID,
    # OVERDUE, DISPUTED). Always recomputed by services.invoicing.refresh_status(); never set directly.
    workflow_status: Mapped[str] = mapped_column(String(25), default="DRAFT")
    status: Mapped[str] = mapped_column(String(25), default="DRAFT")
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submission_mode: Mapped[str | None] = mapped_column(String(30))  # EMAIL|PORTAL|COURIER|HAND
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_by_name: Mapped[str | None] = mapped_column(String(120))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_reason: Mapped[str | None] = mapped_column(String(300))
    portal_token: Mapped[str] = mapped_column(String(40))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    customer = relationship("Customer", lazy="joined")
    items: Mapped[list["InvoiceItem"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class InvoiceItem(Base, IdMixin):
    __tablename__ = "invoice_items"
    __table_args__ = (UniqueConstraint("trip_id", name="uq_invoice_item_trip"),)  # a trip is billed once
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    trip_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trips.id"))
    description: Mapped[str] = mapped_column(String(300))
    lr_number: Mapped[str | None] = mapped_column(String(30))
    vehicle_no: Mapped[str | None] = mapped_column(String(15))
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=1)
    rate: Mapped[Decimal] = mapped_column(Money)
    amount: Mapped[Decimal] = mapped_column(Money)


class InvoiceDocument(Base, IdMixin, TimestampMixin):
    __tablename__ = "invoice_documents"
    __table_args__ = (UniqueConstraint("invoice_id", "document_id"),)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"))
    required_type: Mapped[str | None] = mapped_column(String(20))


class InvoiceEvent(Base, IdMixin, TimestampMixin):
    __tablename__ = "invoice_events"
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(25))
    to_status: Mapped[str | None] = mapped_column(String(25))
    event: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str | None] = mapped_column(String(500))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class InvoiceDeduction(Base, IdMixin, TimestampMixin):
    __tablename__ = "invoice_deductions"
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))  # TDS|SHORTAGE|DAMAGE|DELAY_PENALTY|OTHER
    amount: Mapped[Decimal] = mapped_column(Money)
    reason: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(15), default="PROPOSED")  # PROPOSED|APPROVED|REJECTED
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class Dispute(Base, IdMixin, TimestampMixin):
    __tablename__ = "disputes"
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id"), index=True)
    raised_by: Mapped[str] = mapped_column(String(15))  # CUSTOMER|INTERNAL
    category: Mapped[str] = mapped_column(String(30))  # RATE|SHORTAGE|DAMAGE|DOCS_MISSING|DUPLICATE|OTHER
    description: Mapped[str] = mapped_column(String(800))
    disputed_amount: Mapped[Decimal | None] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(15), default="OPEN")  # OPEN|UNDER_REVIEW|RESOLVED|REJECTED
    resolution: Mapped[str | None] = mapped_column(String(800))
    resume_reminders: Mapped[bool] = mapped_column(Boolean, default=False)  # human decision on resolution
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Payment(Base, IdMixin, TimestampMixin):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("company_id", "idempotency_key"),
        Index("ix_payments_ref", "company_id", "reference_no"),
        CheckConstraint("amount > 0", name="ck_payment_amount"),
    )
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id"), index=True)
    payment_no: Mapped[str] = mapped_column(String(30))
    amount: Mapped[Decimal] = mapped_column(Money)
    payment_date: Mapped[date] = mapped_column(Date)
    method: Mapped[str] = mapped_column(String(15))  # NEFT|RTGS|IMPS|UPI|CHEQUE|CASH
    reference_no: Mapped[str | None] = mapped_column(String(60))
    source: Mapped[str] = mapped_column(String(15), default="MANUAL")  # MANUAL|BANK_IMPORT
    bank_line_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("bank_statement_lines.id"))
    allocated_amount: Mapped[Decimal] = mapped_column(Money, default=0)
    status: Mapped[str] = mapped_column(String(20), default="UNALLOCATED")  # UNALLOCATED|PARTIALLY_ALLOCATED|ALLOCATED|REVERSED
    verification: Mapped[str] = mapped_column(String(20), default="PENDING")  # PENDING|VERIFIED (bank or authorised)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[str] = mapped_column(String(80))
    notes: Mapped[str | None] = mapped_column(String(300))
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    customer = relationship("Customer", lazy="joined")
    allocations: Mapped[list["PaymentAllocation"]] = relationship(lazy="selectin")


class PaymentAllocation(Base, IdMixin, TimestampMixin):
    """Allocations are append-only. A correction is a REVERSAL row, never an edit."""
    __tablename__ = "payment_allocations"
    __table_args__ = (CheckConstraint("amount <> 0", name="ck_alloc_nonzero"),)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id"), index=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Money)
    kind: Mapped[str] = mapped_column(String(10), default="ALLOCATE")  # ALLOCATE|REVERSAL
    allocated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    invoice = relationship("Invoice", lazy="joined")


class BankStatementImport(Base, IdMixin, TimestampMixin):
    __tablename__ = "bank_statement_imports"
    __table_args__ = (UniqueConstraint("company_id", "file_sha256"),)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    file_sha256: Mapped[str] = mapped_column(String(64))
    bank_account: Mapped[str | None] = mapped_column(String(40))
    line_count: Mapped[int] = mapped_column(Integer, default=0)
    imported_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class BankStatementLine(Base, IdMixin, TimestampMixin):
    """Reconciliation record: one bank credit and its match decision."""
    __tablename__ = "bank_statement_lines"
    __table_args__ = (UniqueConstraint("company_id", "line_hash"),)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    import_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("bank_statement_imports.id"), index=True)
    txn_date: Mapped[date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(String(300))
    reference_no: Mapped[str | None] = mapped_column(String(60))
    amount: Mapped[Decimal] = mapped_column(Money)
    line_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="UNMATCHED")  # UNMATCHED|SUGGESTED|MATCHED|IGNORED
    suggested_customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id"))
    suggestion: Mapped[str | None] = mapped_column(String(500))  # human-readable reason for the suggestion
    suggested_invoice_ids: Mapped[str | None] = mapped_column(String(500))  # comma separated ids (hint only)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payments.id", use_alter=True))
    reconciled_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
