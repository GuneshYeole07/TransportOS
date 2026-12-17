import uuid
from datetime import date
from decimal import Decimal
from sqlalchemy import String, ForeignKey, Boolean, Integer, Date, Numeric, UniqueConstraint, Index, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from geoalchemy2 import Geography
from app.core.db import Base, IdMixin, TimestampMixin, SoftDeleteMixin

Money = Numeric(14, 2)


class Customer(Base, IdMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("company_id", "code"),)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id"))
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    gstin: Mapped[str | None] = mapped_column(String(15))
    state_code: Mapped[str] = mapped_column(String(2), default="27")
    billing_address: Mapped[str | None] = mapped_column(String(500))
    contact_name: Mapped[str | None] = mapped_column(String(120))
    contact_email: Mapped[str | None] = mapped_column(String(200))
    contact_phone: Mapped[str | None] = mapped_column(String(20))
    whatsapp_number: Mapped[str | None] = mapped_column(String(20))
    accounts_email: Mapped[str | None] = mapped_column(String(200))
    payment_terms_days: Mapped[int] = mapped_column(Integer, default=30)
    credit_limit: Mapped[Decimal] = mapped_column(Money, default=0)
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("12.00"))  # GTA forward charge 12% or RCM 5%
    reverse_charge: Mapped[bool] = mapped_column(Boolean, default=False)
    reminders_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    reminder_policy_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reminder_policies.id"))
    billing_requirements: Mapped[list["CustomerBillingRequirement"]] = relationship(
        back_populates="customer", cascade="all, delete-orphan", lazy="selectin"
    )


class CustomerBillingRequirement(Base, IdMixin):
    """Customer-specific documents that must be verified before an invoice is ready for submission."""
    __tablename__ = "customer_billing_requirements"
    __table_args__ = (UniqueConstraint("customer_id", "doc_type"),)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"))
    doc_type: Mapped[str] = mapped_column(String(30))  # LR, POD, WEIGHBRIDGE, PO, GATE_PASS ...
    customer: Mapped[Customer] = relationship(back_populates="billing_requirements")


class Transporter(Base, IdMixin, TimestampMixin, SoftDeleteMixin):
    """Fleet owner / broker for attached or hired vehicles."""
    __tablename__ = "transporters"
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    pan: Mapped[str | None] = mapped_column(String(10))
    phone: Mapped[str | None] = mapped_column(String(20))
    bank_account: Mapped[str | None] = mapped_column(String(40))
    bank_ifsc: Mapped[str | None] = mapped_column(String(11))


class Vehicle(Base, IdMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "vehicles"
    __table_args__ = (UniqueConstraint("company_id", "registration_no"),)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id"))
    registration_no: Mapped[str] = mapped_column(String(15))
    category: Mapped[str] = mapped_column(String(30), default="HCV")  # LCV|MCV|HCV|Trailer
    vehicle_type: Mapped[str] = mapped_column(String(40), default="Open Body")  # Container, Open Body, Trailer, Tanker
    make_model: Mapped[str | None] = mapped_column(String(80))
    capacity_tonnes: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=0)
    ownership: Mapped[str] = mapped_column(String(10), default="OWNED")  # OWNED|ATTACHED|HIRED
    transporter_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("transporters.id"))
    owner_name: Mapped[str | None] = mapped_column(String(120))
    owner_phone: Mapped[str | None] = mapped_column(String(20))
    rc_number: Mapped[str | None] = mapped_column(String(30))
    chassis_no: Mapped[str | None] = mapped_column(String(30))
    registration_date: Mapped[date | None] = mapped_column(Date)
    insurance_expiry: Mapped[date | None] = mapped_column(Date)
    fitness_expiry: Mapped[date | None] = mapped_column(Date)
    permit_expiry: Mapped[date | None] = mapped_column(Date)
    puc_expiry: Mapped[date | None] = mapped_column(Date)
    expected_kmpl: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("4.00"))
    odometer_km: Mapped[int] = mapped_column(Integer, default=0)
    availability: Mapped[str] = mapped_column(String(20), default="AVAILABLE")  # AVAILABLE|ON_TRIP|MAINTENANCE|INACTIVE
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    # Last known position as reported by a GPS integration (never fabricated)
    last_location = mapped_column(Geography("POINT", srid=4326), nullable=True)


class VehicleMaintenance(Base, IdMixin, TimestampMixin):
    __tablename__ = "vehicle_maintenance"
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))  # SERVICE, TYRE, REPAIR, BATTERY
    description: Mapped[str | None] = mapped_column(String(300))
    scheduled_date: Mapped[date | None] = mapped_column(Date)
    completed_date: Mapped[date | None] = mapped_column(Date)
    odometer_km: Mapped[int | None] = mapped_column(Integer)
    cost: Mapped[Decimal] = mapped_column(Money, default=0)
    vendor: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="SCHEDULED")  # SCHEDULED|DONE|CANCELLED


class Driver(Base, IdMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "drivers"
    __table_args__ = (UniqueConstraint("company_id", "licence_no"), Index("ix_driver_company_name", "company_id", "full_name"))
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id"))
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(20))
    alt_phone: Mapped[str | None] = mapped_column(String(20))
    address: Mapped[str | None] = mapped_column(String(300))
    licence_no: Mapped[str] = mapped_column(String(25))
    licence_class: Mapped[str] = mapped_column(String(20), default="HTV")
    licence_expiry: Mapped[date | None] = mapped_column(Date)
    emergency_contact_name: Mapped[str | None] = mapped_column(String(120))
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(20))
    assigned_vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id"))
    status: Mapped[str] = mapped_column(String(20), default="AVAILABLE")  # AVAILABLE|ON_TRIP|LEAVE|INACTIVE
    joined_on: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
