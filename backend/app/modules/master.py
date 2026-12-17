import uuid
from datetime import date
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.core.db import get_db
from app.core.deps import require, Ctx, tenant_get, scoped
from app.core.audit import audit, snapshot
from app.models import (Customer, CustomerBillingRequirement, Vehicle, VehicleMaintenance, Driver, Trip, Expense,
                        DriverAdvance, Invoice, Payment, Transporter)
from app.modules.common import row, search, page
from app.services.analytics import expiries
from app.services.fmt import today_ist
import re

router = APIRouter(tags=["master-data"])
REG_RE = re.compile(r"^[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{4}$")
GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


# ---------------- customers ----------------
class CustomerIn(BaseModel):
    code: str = Field(min_length=2, max_length=20)
    name: str = Field(min_length=2, max_length=200)
    gstin: str | None = None
    state_code: str = "27"
    billing_address: str | None = None
    contact_name: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    whatsapp_number: str | None = None
    accounts_email: str | None = None
    payment_terms_days: int = Field(30, ge=0, le=180)
    credit_limit: Decimal = Decimal(0)
    gst_rate: Decimal = Decimal("12.00")
    reverse_charge: bool = False
    reminders_enabled: bool = True
    reminder_policy_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None
    billing_requirements: list[str] | None = None

    @field_validator("gstin")
    @classmethod
    def _g(cls, v):
        if v:
            v = v.upper().strip()
            if not GSTIN_RE.match(v):
                raise ValueError("Invalid GSTIN format")
        return v or None

    @field_validator("gst_rate")
    @classmethod
    def _r(cls, v):
        if v not in (Decimal("0"), Decimal("5"), Decimal("12"), Decimal("18")):
            raise ValueError("GST rate for GTA must be 0, 5, 12 or 18")
        return v


class CustomerPatch(CustomerIn):
    code: str | None = None
    name: str | None = None
    payment_terms_days: int | None = None


def customer_out(db, c: Customer):
    outstanding = db.scalar(select(func.coalesce(func.sum(Invoice.balance_due), 0)).where(
        Invoice.customer_id == c.id, Invoice.workflow_status != "CANCELLED")) or 0
    return row(c, extra={"billing_requirements": [r.doc_type for r in c.billing_requirements],
                         "outstanding": str(outstanding)})


@router.get("/customers")
def list_customers(q: str | None = None, ctx: Ctx = Depends(require("customers.read")), db: Session = Depends(get_db)):
    stmt = search(scoped(select(Customer), Customer, ctx), q, Customer.name, Customer.code, Customer.gstin).order_by(Customer.name)
    return [customer_out(db, c) for c in page(db, stmt, 500)]


@router.post("/customers", status_code=201)
def create_customer(body: CustomerIn, ctx: Ctx = Depends(require("customers.write")), db: Session = Depends(get_db)):
    data = body.model_dump(exclude={"billing_requirements"})
    if db.scalar(select(Customer.id).where(Customer.company_id == ctx.company_id, Customer.code == body.code)):
        raise HTTPException(409, "Customer code already exists")
    c = Customer(company_id=ctx.company_id, **data)
    for dt in body.billing_requirements or ["LR", "POD"]:
        c.billing_requirements.append(CustomerBillingRequirement(doc_type=dt))
    db.add(c)
    db.flush()
    audit(db, ctx, "customer", c.id, "create", after=snapshot(c))
    db.commit()
    return customer_out(db, c)


@router.get("/customers/{cid}")
def get_customer(cid: uuid.UUID, ctx: Ctx = Depends(require("customers.read")), db: Session = Depends(get_db)):
    c = tenant_get(db, Customer, cid, ctx)
    from app.services.analytics import customer_behaviour
    beh = next((b for b in customer_behaviour(db, ctx.company_id) if b["customer_id"] == str(c.id)), None)
    invs = db.scalars(select(Invoice).where(Invoice.customer_id == c.id).order_by(Invoice.invoice_date.desc())).all()
    pays = db.scalars(select(Payment).where(Payment.customer_id == c.id).order_by(Payment.payment_date.desc())).all()
    from app.services.invoicing import invoice_out
    return {**customer_out(db, c), "behaviour": beh, "invoices": [invoice_out(i) for i in invs],
            "payments": [row(p, extra={"allocations": [{"invoice_no": a.invoice.invoice_no, "amount": str(a.amount),
                                                        "kind": a.kind} for a in p.allocations]}) for p in pays]}


@router.patch("/customers/{cid}")
def update_customer(cid: uuid.UUID, body: CustomerPatch, ctx: Ctx = Depends(require("customers.write")),
                    db: Session = Depends(get_db)):
    c = tenant_get(db, Customer, cid, ctx)
    before = snapshot(c)
    data = body.model_dump(exclude_unset=True)
    reqs = data.pop("billing_requirements", None)
    for k, v in data.items():
        setattr(c, k, v)
    if reqs is not None:
        c.billing_requirements.clear()
        db.flush()
        for dt in dict.fromkeys(reqs):
            c.billing_requirements.append(CustomerBillingRequirement(doc_type=dt))
    audit(db, ctx, "customer", c.id, "update", before, snapshot(c))
    db.flush()
    if "payment_terms_days" in data or "reminder_policy_id" in data or "reminders_enabled" in data:
        from app.services.collections import plan_reminders
        for inv in db.scalars(select(Invoice).where(Invoice.customer_id == c.id, Invoice.balance_due > 0)):
            plan_reminders(db, inv)
    if reqs is not None:
        from app.services.invoicing import apply_readiness
        for inv in db.scalars(select(Invoice).where(Invoice.customer_id == c.id)):
            apply_readiness(db, inv, ctx)
    db.commit()
    return customer_out(db, c)


# ---------------- transporters ----------------
class TransporterIn(BaseModel):
    name: str
    pan: str | None = None
    phone: str | None = None
    bank_account: str | None = None
    bank_ifsc: str | None = None


@router.get("/transporters")
def list_transporters(ctx: Ctx = Depends(require("fleet.read")), db: Session = Depends(get_db)):
    return [row(t) for t in db.scalars(scoped(select(Transporter), Transporter, ctx).order_by(Transporter.name))]


@router.post("/transporters", status_code=201)
def create_transporter(body: TransporterIn, ctx: Ctx = Depends(require("fleet.write")), db: Session = Depends(get_db)):
    t = Transporter(company_id=ctx.company_id, **body.model_dump())
    db.add(t)
    db.commit()
    return row(t)


# ---------------- vehicles ----------------
class VehicleIn(BaseModel):
    registration_no: str
    category: str = "HCV"
    vehicle_type: str = "Open Body"
    make_model: str | None = None
    capacity_tonnes: Decimal = Decimal(0)
    ownership: str = "OWNED"
    transporter_id: uuid.UUID | None = None
    owner_name: str | None = None
    owner_phone: str | None = None
    rc_number: str | None = None
    chassis_no: str | None = None
    registration_date: date | None = None
    insurance_expiry: date | None = None
    fitness_expiry: date | None = None
    permit_expiry: date | None = None
    puc_expiry: date | None = None
    expected_kmpl: Decimal = Decimal("4.0")
    odometer_km: int = 0
    branch_id: uuid.UUID | None = None

    @field_validator("registration_no")
    @classmethod
    def _reg(cls, v):
        v = re.sub(r"[\s-]", "", v.upper())
        if not REG_RE.match(v):
            raise ValueError("Invalid Indian registration number (e.g. MH12AB1234)")
        return v

    @field_validator("ownership")
    @classmethod
    def _own(cls, v):
        if v not in ("OWNED", "ATTACHED", "HIRED"):
            raise ValueError("ownership must be OWNED, ATTACHED or HIRED")
        return v


class VehiclePatch(VehicleIn):
    registration_no: str | None = None
    availability: str | None = None


def vehicle_out(db, v: Vehicle, today=None):
    today = today or today_ist()
    alerts = [{"document": lbl, "expiry": getattr(v, f).isoformat(), "days_left": (getattr(v, f) - today).days}
              for f, lbl in [("insurance_expiry", "Insurance"), ("fitness_expiry", "Fitness"),
                             ("permit_expiry", "Permit"), ("puc_expiry", "PUC")]
              if getattr(v, f) and (getattr(v, f) - today).days <= 30]
    return row(v, extra={"expiry_alerts": alerts})


@router.get("/vehicles")
def list_vehicles(q: str | None = None, availability: str | None = None, include_archived: bool = False,
                  ctx: Ctx = Depends(require("fleet.read")), db: Session = Depends(get_db)):
    stmt = search(scoped(select(Vehicle), Vehicle, ctx), q, Vehicle.registration_no, Vehicle.vehicle_type, Vehicle.owner_name)
    if availability:
        stmt = stmt.where(Vehicle.availability == availability)
    if not include_archived:
        stmt = stmt.where(Vehicle.archived.is_(False))
    return [vehicle_out(db, v) for v in page(db, stmt.order_by(Vehicle.registration_no), 500)]


@router.post("/vehicles", status_code=201)
def create_vehicle(body: VehicleIn, ctx: Ctx = Depends(require("fleet.write")), db: Session = Depends(get_db)):
    from app.services.entitlements import check_limit
    n = db.scalar(select(func.count()).select_from(Vehicle).where(Vehicle.company_id == ctx.company_id,
                                                                  Vehicle.archived.is_(False), Vehicle.deleted_at.is_(None)))
    check_limit(db, ctx.company_id, "max_vehicles", n + 1)
    if db.scalar(select(Vehicle.id).where(Vehicle.company_id == ctx.company_id, Vehicle.registration_no == body.registration_no)):
        raise HTTPException(409, "Vehicle already registered")
    v = Vehicle(company_id=ctx.company_id, **body.model_dump())
    db.add(v)
    db.flush()
    audit(db, ctx, "vehicle", v.id, "create", after=snapshot(v))
    db.commit()
    return vehicle_out(db, v)


@router.get("/vehicles/{vid}")
def get_vehicle(vid: uuid.UUID, ctx: Ctx = Depends(require("fleet.read")), db: Session = Depends(get_db)):
    v = tenant_get(db, Vehicle, vid, ctx)
    trips = db.scalars(select(Trip).where(Trip.vehicle_id == v.id).order_by(Trip.created_at.desc()).limit(50)).all()
    maint = db.scalars(select(VehicleMaintenance).where(VehicleMaintenance.vehicle_id == v.id)
                       .order_by(VehicleMaintenance.scheduled_date.desc())).all()
    costs = db.execute(select(Expense.category, func.sum(Expense.amount)).where(
        Expense.vehicle_id == v.id, Expense.status == "APPROVED", Expense.deleted_at.is_(None)).group_by(Expense.category)).all()
    maint_cost = sum((m.cost for m in maint if m.status == "DONE"), Decimal(0))
    km = sum(((t.odometer_end or 0) - (t.odometer_start or 0) for t in trips if t.odometer_end), 0)
    total_cost = sum((Decimal(a) for _, a in costs), Decimal(0)) + maint_cost
    revenue = sum((t.freight_amount for t in trips if t.status in ("DELIVERED", "COMPLETED")), Decimal(0))
    return {**vehicle_out(db, v),
            "trips": [{"id": str(t.id), "trip_no": t.trip_no, "route": f"{t.origin} → {t.destination}",
                       "status": t.status, "dispatched_at": t.dispatched_at.isoformat() if t.dispatched_at else None,
                       "freight": str(t.freight_amount)} for t in trips],
            "maintenance": [row(m) for m in maint],
            "operating_costs": {"by_category": {c: str(a) for c, a in costs}, "maintenance": str(maint_cost),
                                "total": str(total_cost), "km": km, "revenue": str(revenue),
                                "cost_per_km": str(round(total_cost / km, 2)) if km else None}}


@router.patch("/vehicles/{vid}")
def update_vehicle(vid: uuid.UUID, body: VehiclePatch, ctx: Ctx = Depends(require("fleet.write")),
                   db: Session = Depends(get_db)):
    v = tenant_get(db, Vehicle, vid, ctx)
    before = snapshot(v)
    data = body.model_dump(exclude_unset=True)
    if "availability" in data:
        if data["availability"] not in ("AVAILABLE", "MAINTENANCE", "INACTIVE"):
            raise HTTPException(422, "availability can be set to AVAILABLE, MAINTENANCE or INACTIVE")
        if v.availability == "ON_TRIP":
            raise HTTPException(409, "Vehicle is on an active trip")
    for k, val in data.items():
        setattr(v, k, val)
    audit(db, ctx, "vehicle", v.id, "update", before, snapshot(v))
    db.commit()
    return vehicle_out(db, v)


@router.post("/vehicles/{vid}/archive")
def archive_vehicle(vid: uuid.UUID, ctx: Ctx = Depends(require("fleet.write")), db: Session = Depends(get_db)):
    v = tenant_get(db, Vehicle, vid, ctx)
    if v.availability == "ON_TRIP":
        raise HTTPException(409, "Cannot archive a vehicle on an active trip")
    v.archived, v.availability = True, "INACTIVE"
    audit(db, ctx, "vehicle", v.id, "archive")
    db.commit()
    return {"ok": True}


class MaintIn(BaseModel):
    kind: str
    description: str | None = None
    scheduled_date: date | None = None
    completed_date: date | None = None
    odometer_km: int | None = None
    cost: Decimal = Decimal(0)
    vendor: str | None = None
    status: str = "SCHEDULED"


@router.post("/vehicles/{vid}/maintenance", status_code=201)
def add_maintenance(vid: uuid.UUID, body: MaintIn, ctx: Ctx = Depends(require("fleet.write")), db: Session = Depends(get_db)):
    v = tenant_get(db, Vehicle, vid, ctx)
    m = VehicleMaintenance(company_id=ctx.company_id, vehicle_id=v.id, **body.model_dump())
    db.add(m)
    audit(db, ctx, "vehicle", v.id, "maintenance", after=body.model_dump(mode="json"))
    db.commit()
    return row(m)


@router.patch("/maintenance/{mid}")
def update_maintenance(mid: uuid.UUID, body: MaintIn, ctx: Ctx = Depends(require("fleet.write")), db: Session = Depends(get_db)):
    m = tenant_get(db, VehicleMaintenance, mid, ctx)
    for k, val in body.model_dump(exclude_unset=True).items():
        setattr(m, k, val)
    db.commit()
    return row(m)


@router.get("/maintenance")
def list_maintenance(status: str | None = None, ctx: Ctx = Depends(require("fleet.read")), db: Session = Depends(get_db)):
    stmt = select(VehicleMaintenance).where(VehicleMaintenance.company_id == ctx.company_id)
    if status:
        stmt = stmt.where(VehicleMaintenance.status == status)
    vehicles = {v.id: v.registration_no for v in db.scalars(select(Vehicle).where(Vehicle.company_id == ctx.company_id))}
    return [row(m, extra={"vehicle": vehicles.get(m.vehicle_id)})
            for m in db.scalars(stmt.order_by(VehicleMaintenance.scheduled_date.desc()))]


@router.get("/expiries")
def list_expiries(days: int = 30, ctx: Ctx = Depends(require("fleet.read")), db: Session = Depends(get_db)):
    return expiries(db, ctx.company_id, today_ist(), days)


# ---------------- drivers ----------------
class DriverIn(BaseModel):
    full_name: str = Field(min_length=2)
    phone: str = Field(pattern=r"^[6-9]\d{9}$")
    alt_phone: str | None = None
    address: str | None = None
    licence_no: str = Field(min_length=6)
    licence_class: str = "HTV"
    licence_expiry: date | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    assigned_vehicle_id: uuid.UUID | None = None
    joined_on: date | None = None
    notes: str | None = None
    branch_id: uuid.UUID | None = None


class DriverPatch(DriverIn):
    full_name: str | None = None
    phone: str | None = None
    licence_no: str | None = None
    status: str | None = None


def driver_out(db, d: Driver):
    adv = db.scalar(select(func.coalesce(func.sum(DriverAdvance.amount - DriverAdvance.settled_amount - DriverAdvance.returned_amount), 0))
                    .where(DriverAdvance.driver_id == d.id, DriverAdvance.status == "OPEN")) or 0
    veh = db.get(Vehicle, d.assigned_vehicle_id) if d.assigned_vehicle_id else None
    return row(d, extra={"open_advance": str(adv), "assigned_vehicle": veh.registration_no if veh else None,
                         "licence_days_left": (d.licence_expiry - today_ist()).days if d.licence_expiry else None})


@router.get("/drivers")
def list_drivers(q: str | None = None, status: str | None = None, ctx: Ctx = Depends(require("drivers.read")),
                 db: Session = Depends(get_db)):
    stmt = search(scoped(select(Driver), Driver, ctx), q, Driver.full_name, Driver.phone, Driver.licence_no)
    if status:
        stmt = stmt.where(Driver.status == status)
    return [driver_out(db, d) for d in page(db, stmt.order_by(Driver.full_name), 500)]


@router.post("/drivers", status_code=201)
def create_driver(body: DriverIn, ctx: Ctx = Depends(require("drivers.write")), db: Session = Depends(get_db)):
    if db.scalar(select(Driver.id).where(Driver.company_id == ctx.company_id, Driver.licence_no == body.licence_no)):
        raise HTTPException(409, "A driver with this licence number exists")
    d = Driver(company_id=ctx.company_id, **body.model_dump())
    db.add(d)
    db.flush()
    audit(db, ctx, "driver", d.id, "create", after=snapshot(d))
    db.commit()
    return driver_out(db, d)


@router.get("/drivers/{did}")
def get_driver(did: uuid.UUID, ctx: Ctx = Depends(require("drivers.read")), db: Session = Depends(get_db)):
    d = tenant_get(db, Driver, did, ctx)
    trips = db.scalars(select(Trip).where(Trip.driver_id == d.id).order_by(Trip.created_at.desc()).limit(50)).all()
    advances = db.scalars(select(DriverAdvance).where(DriverAdvance.driver_id == d.id).order_by(DriverAdvance.given_on.desc())).all()
    expenses = db.scalars(select(Expense).where(Expense.driver_id == d.id, Expense.deleted_at.is_(None))
                          .order_by(Expense.expense_date.desc()).limit(100)).all()
    done = [t for t in trips if t.status in ("DELIVERED", "COMPLETED")]
    on_time = [t for t in done if t.expected_arrival and t.arrived_at and t.arrived_at <= t.expected_arrival]
    from app.models import PodRecord
    pods = db.scalars(select(PodRecord).where(PodRecord.trip_id.in_([t.id for t in done]))).all() if done else []
    perf = {"trips_completed": len(done), "on_time_pct": round(len(on_time) / len(done) * 100, 1) if done else None,
            "km_driven": sum(((t.odometer_end or 0) - (t.odometer_start or 0) for t in done if t.odometer_end), 0),
            "pod_first_time_approval_pct": round(sum(p.status == "APPROVED" for p in pods) / len(pods) * 100, 1) if pods else None,
            "expenses_rejected": sum(e.status == "REJECTED" for e in expenses)}
    return {**driver_out(db, d), "performance": perf,
            "trips": [{"id": str(t.id), "trip_no": t.trip_no, "route": f"{t.origin} → {t.destination}", "status": t.status,
                       "vehicle": t.vehicle.registration_no if t.vehicle else None,
                       "dispatched_at": t.dispatched_at.isoformat() if t.dispatched_at else None} for t in trips],
            "advances": [row(a) for a in advances], "expenses": [row(e) for e in expenses]}


@router.patch("/drivers/{did}")
def update_driver(did: uuid.UUID, body: DriverPatch, ctx: Ctx = Depends(require("drivers.write")), db: Session = Depends(get_db)):
    d = tenant_get(db, Driver, did, ctx)
    before = snapshot(d)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(d, k, v)
    audit(db, ctx, "driver", d.id, "update", before, snapshot(d))
    db.commit()
    return driver_out(db, d)


class AdvanceIn(BaseModel):
    amount: Decimal = Field(gt=0)
    given_on: date
    trip_id: uuid.UUID | None = None
    mode: str = "CASH"


@router.post("/drivers/{did}/advances", status_code=201)
def give_advance(did: uuid.UUID, body: AdvanceIn, ctx: Ctx = Depends(require("drivers.write")), db: Session = Depends(get_db)):
    d = tenant_get(db, Driver, did, ctx)
    a = DriverAdvance(company_id=ctx.company_id, driver_id=d.id, given_by=ctx.user.id, **body.model_dump())
    db.add(a)
    db.flush()
    audit(db, ctx, "driver_advance", a.id, "create", after={"amount": str(a.amount)}, financial=True)
    db.commit()
    return row(a)


class SettleIn(BaseModel):
    returned_amount: Decimal = Decimal(0)


@router.post("/advances/{aid}/settle")
def settle_advance(aid: uuid.UUID, body: SettleIn, ctx: Ctx = Depends(require("expenses.approve")), db: Session = Depends(get_db)):
    """Settlement = approved driver-paid expenses on the trip + cash returned. Difference is shown, never hidden."""
    a = tenant_get(db, DriverAdvance, aid, ctx)
    if a.status == "SETTLED":
        raise HTTPException(409, "Already settled")
    spent = db.scalar(select(func.coalesce(func.sum(Expense.amount), 0)).where(
        Expense.driver_id == a.driver_id, Expense.trip_id == a.trip_id, Expense.status == "APPROVED",
        Expense.payment_mode.in_(["CASH", "ADVANCE", "UPI"]))) or 0 if a.trip_id else Decimal(0)
    a.settled_amount = min(Decimal(spent), a.amount)
    a.returned_amount = body.returned_amount
    a.status = "SETTLED"
    from datetime import datetime, timezone
    a.settled_at = datetime.now(timezone.utc)
    diff = a.amount - a.settled_amount - a.returned_amount
    audit(db, ctx, "driver_advance", a.id, "settle", after={"spent": str(spent), "returned": str(body.returned_amount),
                                                             "difference": str(diff)}, financial=True)
    db.commit()
    return {**row(a), "expenses_against_advance": str(spent), "difference": str(diff),
            "note": "Positive difference is owed by the driver; negative is owed to the driver."}
