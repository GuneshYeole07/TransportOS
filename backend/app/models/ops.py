import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import String, ForeignKey, Integer, Date, DateTime, Numeric, UniqueConstraint, Index, Text, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from geoalchemy2 import Geography
from app.core.db import Base, IdMixin, TimestampMixin, SoftDeleteMixin

Money = Numeric(14, 2)

ORDER_STATUSES = ["DRAFT", "CONFIRMED", "ASSIGNED", "IN_TRANSIT", "DELIVERED", "COMPLETED", "CANCELLED"]
TRIP_STATUSES = ["PLANNED", "VEHICLE_ASSIGNED", "DISPATCHED", "IN_TRANSIT", "AT_CHECKPOINT", "ARRIVED",
                 "DELIVERED", "COMPLETED", "CANCELLED"]


class Order(Base, IdMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "orders"
    __table_args__ = (UniqueConstraint("company_id", "order_no"), Index("ix_orders_company_status", "company_id", "status"))
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id"))
    order_no: Mapped[str] = mapped_column(String(30))
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    customer_ref: Mapped[str | None] = mapped_column(String(60))  # customer's PO number
    consignor_name: Mapped[str | None] = mapped_column(String(200))
    consignee_name: Mapped[str | None] = mapped_column(String(200))
    pickup_address: Mapped[str] = mapped_column(String(300))
    pickup_city: Mapped[str] = mapped_column(String(80))
    delivery_address: Mapped[str] = mapped_column(String(300))
    delivery_city: Mapped[str] = mapped_column(String(80))
    pickup_point = mapped_column(Geography("POINT", srid=4326), nullable=True)
    delivery_point = mapped_column(Geography("POINT", srid=4326), nullable=True)
    distance_km: Mapped[int | None] = mapped_column(Integer)
    goods_description: Mapped[str] = mapped_column(String(300))
    packages: Mapped[int | None] = mapped_column(Integer)
    weight_kg: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)
    vehicle_type_required: Mapped[str | None] = mapped_column(String(40))
    rate_type: Mapped[str] = mapped_column(String(15), default="FIXED")  # FIXED|PER_TONNE|PER_KM
    rate: Mapped[Decimal] = mapped_column(Money, default=0)
    freight_amount: Mapped[Decimal] = mapped_column(Money, default=0)
    expected_pickup: Mapped[date | None] = mapped_column(Date)
    expected_delivery: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    cancel_reason: Mapped[str | None] = mapped_column(String(300))
    notes: Mapped[str | None] = mapped_column(Text)
    customer = relationship("Customer", lazy="joined")


class Trip(Base, IdMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "trips"
    __table_args__ = (UniqueConstraint("company_id", "trip_no"), Index("ix_trips_company_status", "company_id", "status"))
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id"))
    trip_no: Mapped[str] = mapped_column(String(30))
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id"), index=True)
    driver_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("drivers.id"), index=True)
    origin: Mapped[str] = mapped_column(String(120))
    destination: Mapped[str] = mapped_column(String(120))
    route_description: Mapped[str | None] = mapped_column(String(300))
    planned_distance_km: Mapped[int | None] = mapped_column(Integer)
    planned_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    planned_hours: Mapped[Decimal | None] = mapped_column(Numeric(6, 1))
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expected_arrival: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    odometer_start: Mapped[int | None] = mapped_column(Integer)
    odometer_end: Mapped[int | None] = mapped_column(Integer)
    loaded_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    unloaded_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    freight_amount: Mapped[Decimal] = mapped_column(Money, default=0)  # revenue attributable to this trip
    vehicle_hire_cost: Mapped[Decimal] = mapped_column(Money, default=0)  # for hired/attached vehicles
    status: Mapped[str] = mapped_column(String(20), default="PLANNED")
    is_delayed: Mapped[bool] = mapped_column(Boolean, default=False)
    lr_number: Mapped[str | None] = mapped_column(String(30))
    cancel_reason: Mapped[str | None] = mapped_column(String(300))
    order = relationship("Order", lazy="joined")
    customer = relationship("Customer", lazy="joined")
    vehicle = relationship("Vehicle", lazy="joined")
    driver = relationship("Driver", lazy="joined")
    stops: Mapped[list["TripStop"]] = relationship(order_by="TripStop.sequence", cascade="all, delete-orphan")


class TripStop(Base, IdMixin, TimestampMixin):
    __tablename__ = "trip_stops"
    trip_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(15))  # PICKUP|CHECKPOINT|DROP
    name: Mapped[str] = mapped_column(String(160))
    location = mapped_column(Geography("POINT", srid=4326), nullable=True)
    planned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    departed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DispatchRecord(Base, IdMixin, TimestampMixin):
    __tablename__ = "dispatch_records"
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    trip_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trips.id"), unique=True)
    dispatched_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    dispatched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    odometer_start: Mapped[int] = mapped_column(Integer)
    loaded_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    seal_no: Mapped[str | None] = mapped_column(String(40))
    driver_advance: Mapped[Decimal] = mapped_column(Money, default=0)
    remarks: Mapped[str | None] = mapped_column(String(300))


class TripEvent(Base, IdMixin, TimestampMixin):
    """Timeline of a trip: status changes, loading, unloading, delays, exceptions."""
    __tablename__ = "trip_events"
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    trip_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trips.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(30))  # STATUS|LOADING|UNLOADING|DELAY|EXCEPTION|CHECKPOINT|NOTE
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str | None] = mapped_column(String(20))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    delay_minutes: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(300))
    location = mapped_column(Geography("POINT", srid=4326), nullable=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


POD_STATUSES = ["PENDING", "SUBMITTED", "UNDER_VERIFICATION", "APPROVED", "REJECTED", "RESUBMISSION_REQUIRED"]


class PodRecord(Base, IdMixin, TimestampMixin):
    __tablename__ = "pod_records"
    __table_args__ = (UniqueConstraint("company_id", "client_ref"),)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    trip_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trips.id"), unique=True)
    status: Mapped[str] = mapped_column(String(25), default="PENDING")
    client_ref: Mapped[str | None] = mapped_column(String(64))  # idempotency key from offline device queue
    receiver_name: Mapped[str | None] = mapped_column(String(120))
    receiver_phone: Mapped[str | None] = mapped_column(String(20))
    receiver_designation: Mapped[str | None] = mapped_column(String(80))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_packages: Mapped[int | None] = mapped_column(Integer)
    shortage_qty: Mapped[int] = mapped_column(Integer, default=0)
    damage_qty: Mapped[int] = mapped_column(Integer, default=0)
    damage_notes: Mapped[str | None] = mapped_column(String(500))
    location = mapped_column(Geography("POINT", srid=4326), nullable=True)
    location_accuracy_m: Mapped[int | None] = mapped_column(Integer)
    captured_offline: Mapped[bool] = mapped_column(Boolean, default=False)
    signature_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id"))
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_notes: Mapped[str | None] = mapped_column(String(500))
    trip = relationship("Trip", lazy="joined")
