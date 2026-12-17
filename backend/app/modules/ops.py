import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from geoalchemy2.elements import WKTElement
from app.core.db import get_db
from app.core.deps import require, Ctx, tenant_get, scoped
from app.core.audit import audit, snapshot
from app.core.numbering import next_number
from app.models import (Order, Trip, TripStop, TripEvent, Customer, Vehicle, Driver, Document, PodRecord, Expense,
                        DispatchRecord, InvoiceItem, Invoice)
from app.modules.common import row, search, page
from app.services import trips as tripsvc
from app.services.documents import create_document, doc_out, generate_lr

router = APIRouter(tags=["operations"])


def point(lat, lng):
    return WKTElement(f"POINT({lng} {lat})", srid=4326) if lat is not None and lng is not None else None


# ---------------- orders ----------------
class OrderIn(BaseModel):
    customer_id: uuid.UUID
    customer_ref: str | None = None
    consignor_name: str | None = None
    consignee_name: str | None = None
    pickup_address: str = Field(min_length=3)
    pickup_city: str = Field(min_length=2)
    delivery_address: str = Field(min_length=3)
    delivery_city: str = Field(min_length=2)
    pickup_lat: float | None = None
    pickup_lng: float | None = None
    delivery_lat: float | None = None
    delivery_lng: float | None = None
    distance_km: int | None = Field(None, ge=1, le=5000)
    goods_description: str = Field(min_length=2)
    packages: int | None = None
    weight_kg: Decimal = Field(Decimal(0), ge=0)
    vehicle_type_required: str | None = None
    rate_type: str = "FIXED"
    rate: Decimal = Field(Decimal(0), ge=0)
    expected_pickup: date | None = None
    expected_delivery: date | None = None
    notes: str | None = None
    branch_id: uuid.UUID | None = None
    status: str = "DRAFT"

    @model_validator(mode="after")
    def _check(self):
        if self.rate_type not in ("FIXED", "PER_TONNE", "PER_KM"):
            raise ValueError("rate_type must be FIXED, PER_TONNE or PER_KM")
        if self.expected_pickup and self.expected_delivery and self.expected_delivery < self.expected_pickup:
            raise ValueError("Delivery date cannot be before pickup date")
        if self.status not in ("DRAFT", "CONFIRMED"):
            raise ValueError("New orders start as DRAFT or CONFIRMED")
        return self


def freight(rate_type, rate, weight_kg, km) -> Decimal:
    if rate_type == "PER_TONNE":
        return (Decimal(rate) * Decimal(weight_kg) / 1000).quantize(Decimal("0.01"))
    if rate_type == "PER_KM":
        return (Decimal(rate) * Decimal(km or 0)).quantize(Decimal("0.01"))
    return Decimal(rate)


def order_out(db, o: Order):
    trips = db.scalars(select(Trip).where(Trip.order_id == o.id, Trip.deleted_at.is_(None))).all()
    return row(o, extra={"customer_name": o.customer.name,
                         "trips": [{"id": str(t.id), "trip_no": t.trip_no, "status": t.status,
                                    "vehicle": t.vehicle.registration_no if t.vehicle else None} for t in trips]})


@router.get("/orders")
def list_orders(q: str | None = None, status: str | None = None, customer_id: uuid.UUID | None = None,
                ctx: Ctx = Depends(require("orders.read")), db: Session = Depends(get_db)):
    stmt = search(scoped(select(Order), Order, ctx).join(Customer), q, Order.order_no, Order.pickup_city,
                  Order.delivery_city, Order.goods_description, Customer.name, Order.customer_ref)
    if status:
        stmt = stmt.where(Order.status == status)
    if customer_id:
        stmt = stmt.where(Order.customer_id == customer_id)
    return [order_out(db, o) for o in page(db, stmt.order_by(Order.created_at.desc()), 500)]


@router.post("/orders", status_code=201)
def create_order(body: OrderIn, ctx: Ctx = Depends(require("orders.write")), db: Session = Depends(get_db)):
    tenant_get(db, Customer, body.customer_id, ctx)
    data = body.model_dump(exclude={"pickup_lat", "pickup_lng", "delivery_lat", "delivery_lng"})
    o = Order(company_id=ctx.company_id, order_no=next_number(db, ctx.company_id, "ORDER"), **data,
              pickup_point=point(body.pickup_lat, body.pickup_lng), delivery_point=point(body.delivery_lat, body.delivery_lng))
    o.branch_id = o.branch_id or ctx.user.branch_id
    o.freight_amount = freight(o.rate_type, o.rate, o.weight_kg, o.distance_km)
    db.add(o)
    db.flush()
    audit(db, ctx, "order", o.id, "create", after=snapshot(o, ["order_no", "freight_amount", "status"]))
    db.commit()
    return order_out(db, o)


@router.get("/orders/{oid}")
def get_order(oid: uuid.UUID, ctx: Ctx = Depends(require("orders.read")), db: Session = Depends(get_db)):
    o = tenant_get(db, Order, oid, ctx)
    docs = db.scalars(select(Document).where(Document.order_id == o.id, Document.deleted_at.is_(None))).all()
    return {**order_out(db, o), "documents": [doc_out(d) for d in docs]}


class OrderPatch(BaseModel):
    customer_ref: str | None = None
    consignor_name: str | None = None
    consignee_name: str | None = None
    pickup_address: str | None = None
    delivery_address: str | None = None
    goods_description: str | None = None
    packages: int | None = None
    weight_kg: Decimal | None = None
    rate_type: str | None = None
    rate: Decimal | None = None
    distance_km: int | None = None
    expected_pickup: date | None = None
    expected_delivery: date | None = None
    notes: str | None = None


@router.patch("/orders/{oid}")
def update_order(oid: uuid.UUID, body: OrderPatch, ctx: Ctx = Depends(require("orders.write")), db: Session = Depends(get_db)):
    o = tenant_get(db, Order, oid, ctx)
    if o.status in ("COMPLETED", "CANCELLED"):
        raise HTTPException(409, f"Order is {o.status.lower()}")
    before = snapshot(o)
    data = body.model_dump(exclude_unset=True)
    if o.status not in ("DRAFT", "CONFIRMED") and {"rate", "rate_type", "weight_kg"} & data.keys():
        raise HTTPException(409, "Commercial terms are locked once a trip is assigned")
    for k, v in data.items():
        setattr(o, k, v)
    o.freight_amount = freight(o.rate_type, o.rate, o.weight_kg, o.distance_km)
    audit(db, ctx, "order", o.id, "update", before, snapshot(o))
    db.commit()
    return order_out(db, o)


@router.post("/orders/{oid}/confirm")
def confirm_order(oid: uuid.UUID, ctx: Ctx = Depends(require("orders.write")), db: Session = Depends(get_db)):
    o = tenant_get(db, Order, oid, ctx)
    if o.status != "DRAFT":
        raise HTTPException(409, "Only draft orders can be confirmed")
    if o.freight_amount <= 0:
        raise HTTPException(422, "Set an agreed freight rate before confirming")
    o.status = "CONFIRMED"
    audit(db, ctx, "order", o.id, "confirm")
    db.commit()
    return order_out(db, o)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3)


@router.post("/orders/{oid}/cancel")
def cancel_order(oid: uuid.UUID, body: ReasonIn, ctx: Ctx = Depends(require("orders.write")), db: Session = Depends(get_db)):
    o = tenant_get(db, Order, oid, ctx)
    live = db.scalar(select(func.count()).select_from(Trip).where(Trip.order_id == o.id, Trip.status.notin_(
        ["PLANNED", "VEHICLE_ASSIGNED", "CANCELLED"])))
    if live:
        raise HTTPException(409, "Order has dispatched trips and cannot be cancelled")
    for t in db.scalars(select(Trip).where(Trip.order_id == o.id, Trip.status.in_(["PLANNED", "VEHICLE_ASSIGNED"]))):
        tripsvc.transition(db, t, "CANCELLED", ctx, body.reason)
    o.status, o.cancel_reason = "CANCELLED", body.reason
    audit(db, ctx, "order", o.id, "cancel", after={"reason": body.reason})
    db.commit()
    return order_out(db, o)


@router.post("/orders/{oid}/attachments", status_code=201)
async def order_attachment(oid: uuid.UUID, file: UploadFile = File(...), doc_type: str = Form("PO"),
                           ctx: Ctx = Depends(require("orders.write")), db: Session = Depends(get_db)):
    o = tenant_get(db, Order, oid, ctx)
    data = await file.read()
    d = create_document(db, ctx, doc_type=doc_type, title=f"{doc_type} for {o.order_no}", data=data,
                        filename=file.filename or "file", order_id=o.id, customer_id=o.customer_id)
    db.commit()
    return doc_out(d)


# ---------------- trips ----------------
class TripIn(BaseModel):
    order_id: uuid.UUID
    vehicle_id: uuid.UUID | None = None
    driver_id: uuid.UUID | None = None
    planned_start: datetime | None = None
    route_description: str | None = None
    planned_distance_km: int | None = None
    freight_amount: Decimal | None = None  # defaults to order freight (split for multi-truck orders)
    vehicle_hire_cost: Decimal = Decimal(0)
    stops: list[dict] = []


def trip_out(db, t: Trip, detail=False):
    base = row(t, extra={
        "customer_name": t.customer.name if t.customer else None, "order_no": t.order.order_no if t.order else None,
        "vehicle_no": t.vehicle.registration_no if t.vehicle else None,
        "driver_name": t.driver.full_name if t.driver else None, "driver_phone": t.driver.phone if t.driver else None,
    })
    pod = db.scalar(select(PodRecord).where(PodRecord.trip_id == t.id))
    base["pod_status"] = pod.status if pod else None
    item = db.scalar(select(InvoiceItem).join(Invoice).where(InvoiceItem.trip_id == t.id, Invoice.workflow_status != "CANCELLED"))
    base["invoice"] = None
    if item:
        inv = db.get(Invoice, item.invoice_id)
        base["invoice"] = {"id": str(inv.id), "invoice_no": inv.invoice_no, "status": inv.status}
    if detail:
        base["stops"] = [row(s) for s in t.stops]
        base["events"] = [row(e) for e in db.scalars(select(TripEvent).where(TripEvent.trip_id == t.id)
                                                     .order_by(TripEvent.occurred_at))]
        docs = db.scalars(select(Document).where(Document.trip_id == t.id, Document.deleted_at.is_(None))
                          .order_by(Document.created_at)).all()
        base["documents"] = [doc_out(d) for d in docs]
        base["pod"] = row(pod) if pod else None
        exps = db.scalars(select(Expense).where(Expense.trip_id == t.id, Expense.deleted_at.is_(None))).all()
        base["expenses"] = [row(e, extra={"litres": str(e.fuel.litres) if e.fuel else None}) for e in exps]
        dr = db.scalar(select(DispatchRecord).where(DispatchRecord.trip_id == t.id))
        base["dispatch"] = row(dr) if dr else None
        base["allowed_transitions"] = sorted(tripsvc.TRANSITIONS.get(t.status, []))
        from app.services.analytics import trip_profitability
        prof = [r for r in trip_profitability(db, t.company_id) if r["trip_id"] == str(t.id)]
        base["profitability"] = prof[0] if prof else None
        from app.models import Customer as C
        cust = db.get(C, t.customer_id)
        required = [r.doc_type for r in cust.billing_requirements] or ["LR", "POD"]
        have = {d.doc_type: d.status for d in docs}
        base["doc_checklist"] = [{"doc_type": r, "state": (pod.status if (r == "POD" and pod) else have.get(r, "MISSING"))}
                                 for r in required]
    return base


def _check_assignable(db, ctx, vehicle_id, driver_id, trip_id=None):
    if vehicle_id:
        v = tenant_get(db, Vehicle, vehicle_id, ctx)
        if v.archived or v.availability in ("MAINTENANCE", "INACTIVE"):
            raise HTTPException(409, f"Vehicle {v.registration_no} is {v.availability.lower()}")
        clash = db.scalar(select(Trip).where(Trip.vehicle_id == v.id, Trip.status.in_(tripsvc.ACTIVE), Trip.id != trip_id))
        if clash:
            raise HTTPException(409, f"Vehicle {v.registration_no} is already on trip {clash.trip_no}")
    if driver_id:
        d = tenant_get(db, Driver, driver_id, ctx)
        if d.status in ("LEAVE", "INACTIVE"):
            raise HTTPException(409, f"Driver {d.full_name} is {d.status.lower()}")
        from app.services.fmt import today_ist
        if d.licence_expiry and d.licence_expiry < today_ist():
            raise HTTPException(409, f"Driver {d.full_name}'s licence expired on {d.licence_expiry:%d/%m/%Y}")
        clash = db.scalar(select(Trip).where(Trip.driver_id == d.id, Trip.status.in_(tripsvc.ACTIVE), Trip.id != trip_id))
        if clash:
            raise HTTPException(409, f"Driver {d.full_name} is already on trip {clash.trip_no}")


@router.get("/trips")
def list_trips(q: str | None = None, status: str | None = None, active: bool = False, delayed: bool = False,
               vehicle_id: uuid.UUID | None = None, driver_id: uuid.UUID | None = None, uninvoiced: bool = False,
               customer_id: uuid.UUID | None = None, ctx: Ctx = Depends(require("trips.read")), db: Session = Depends(get_db)):
    stmt = scoped(select(Trip), Trip, ctx).join(Customer, Trip.customer_id == Customer.id).outerjoin(
        Vehicle, Trip.vehicle_id == Vehicle.id)
    stmt = search(stmt, q, Trip.trip_no, Trip.origin, Trip.destination, Trip.lr_number, Customer.name, Vehicle.registration_no)
    if status:
        stmt = stmt.where(Trip.status.in_(status.split(",")))
    if active:
        stmt = stmt.where(Trip.status.in_(tripsvc.ACTIVE))
    if delayed:
        stmt = stmt.where(Trip.is_delayed.is_(True))
    if vehicle_id:
        stmt = stmt.where(Trip.vehicle_id == vehicle_id)
    if driver_id:
        stmt = stmt.where(Trip.driver_id == driver_id)
    if customer_id:
        stmt = stmt.where(Trip.customer_id == customer_id)
    if uninvoiced:
        stmt = stmt.where(Trip.status.in_(["DELIVERED", "COMPLETED"]), ~Trip.id.in_(
            select(InvoiceItem.trip_id).join(Invoice).where(InvoiceItem.trip_id.isnot(None), Invoice.workflow_status != "CANCELLED")))
    trips = page(db, stmt.order_by(Trip.created_at.desc()), 500)
    for t in trips:
        tripsvc.refresh_delay(t)
    db.commit()
    return [trip_out(db, t) for t in trips]


@router.post("/trips", status_code=201)
def create_trip(body: TripIn, ctx: Ctx = Depends(require("trips.write")), db: Session = Depends(get_db)):
    o = tenant_get(db, Order, body.order_id, ctx)
    if o.status not in ("CONFIRMED", "ASSIGNED", "IN_TRANSIT"):
        raise HTTPException(409, "Only confirmed orders can be converted to trips")
    _check_assignable(db, ctx, body.vehicle_id, body.driver_id)
    t = Trip(company_id=ctx.company_id, branch_id=o.branch_id, trip_no=next_number(db, ctx.company_id, "TRIP"),
             order_id=o.id, customer_id=o.customer_id, vehicle_id=body.vehicle_id, driver_id=body.driver_id,
             origin=o.pickup_city, destination=o.delivery_city, route_description=body.route_description,
             planned_distance_km=body.planned_distance_km or o.distance_km, planned_start=body.planned_start,
             freight_amount=body.freight_amount if body.freight_amount is not None else o.freight_amount,
             vehicle_hire_cost=body.vehicle_hire_cost)
    t.planned_hours = tripsvc.estimate_hours(t.planned_distance_km)
    db.add(t)
    db.flush()
    t.stops.append(TripStop(sequence=1, kind="PICKUP", name=o.pickup_address, location=o.pickup_point))
    for i, s in enumerate(body.stops, 2):
        t.stops.append(TripStop(sequence=i, kind="CHECKPOINT", name=s.get("name", "Checkpoint")))
    t.stops.append(TripStop(sequence=len(body.stops) + 2, kind="DROP", name=o.delivery_address, location=o.delivery_point))
    tripsvc.add_event(db, t, ctx, "STATUS", None, "PLANNED", "Trip created from order " + o.order_no)
    audit(db, ctx, "trip", t.id, "create", after={"trip_no": t.trip_no, "order": o.order_no})
    db.flush()
    if t.vehicle_id and t.driver_id:
        tripsvc.transition(db, t, "VEHICLE_ASSIGNED", ctx)
    db.commit()
    return trip_out(db, t, True)


@router.get("/trips/{tid}")
def get_trip(tid: uuid.UUID, ctx: Ctx = Depends(require("trips.read")), db: Session = Depends(get_db)):
    t = tenant_get(db, Trip, tid, ctx)
    tripsvc.refresh_delay(t)
    db.commit()
    return trip_out(db, t, True)


class AssignIn(BaseModel):
    vehicle_id: uuid.UUID
    driver_id: uuid.UUID
    vehicle_hire_cost: Decimal | None = None


@router.post("/trips/{tid}/assign")
def assign(tid: uuid.UUID, body: AssignIn, ctx: Ctx = Depends(require("trips.write")), db: Session = Depends(get_db)):
    t = tenant_get(db, Trip, tid, ctx)
    if t.status not in ("PLANNED", "VEHICLE_ASSIGNED"):
        raise HTTPException(409, "Vehicle can only be (re)assigned before dispatch")
    _check_assignable(db, ctx, body.vehicle_id, body.driver_id, t.id)
    old = (t.vehicle_id, t.driver_id)
    t.vehicle_id, t.driver_id = body.vehicle_id, body.driver_id
    if body.vehicle_hire_cost is not None:
        t.vehicle_hire_cost = body.vehicle_hire_cost
    db.flush()
    db.refresh(t)
    if t.status == "PLANNED":
        tripsvc.transition(db, t, "VEHICLE_ASSIGNED", ctx)
    else:
        # release previous resources
        for model, rid in ((Vehicle, old[0]), (Driver, old[1])):
            if rid and rid not in (t.vehicle_id, t.driver_id):
                r = db.get(model, rid)
                setattr(r, "availability" if model is Vehicle else "status", "AVAILABLE")
        tripsvc._sync_resources(db, t)
        tripsvc.add_event(db, t, ctx, "NOTE", reason="Vehicle/driver reassigned")
    db.commit()
    return trip_out(db, t, True)


class DispatchIn(BaseModel):
    odometer_start: int = Field(ge=0)
    loaded_weight_kg: Decimal | None = None
    seal_no: str | None = None
    driver_advance: Decimal = Decimal(0)
    remarks: str | None = None
    dispatched_at: datetime | None = None


@router.post("/trips/{tid}/dispatch")
def dispatch(tid: uuid.UUID, body: DispatchIn, ctx: Ctx = Depends(require("trips.dispatch")), db: Session = Depends(get_db)):
    t = tenant_get(db, Trip, tid, ctx)
    tripsvc.dispatch(db, t, ctx, body.odometer_start, body.loaded_weight_kg, body.seal_no, body.driver_advance,
                     body.remarks, body.dispatched_at)
    if not t.lr_number:
        generate_lr(db, ctx, t)
    db.commit()
    return trip_out(db, t, True)


class StatusIn(BaseModel):
    status: str
    reason: str | None = None
    at: datetime | None = None
    odometer_end: int | None = None
    unloaded_weight_kg: Decimal | None = None


@router.post("/trips/{tid}/status")
def set_status(tid: uuid.UUID, body: StatusIn, ctx: Ctx = Depends(require("trips.dispatch")), db: Session = Depends(get_db)):
    t = tenant_get(db, Trip, tid, ctx)
    if body.status == "DISPATCHED":
        raise HTTPException(422, "Use the dispatch action to dispatch a trip")
    if body.status == "CANCELLED" and not body.reason:
        raise HTTPException(422, "Cancellation reason required")
    if body.status == "COMPLETED":
        pod = db.scalar(select(PodRecord).where(PodRecord.trip_id == t.id))
        if not pod or pod.status != "APPROVED":
            raise HTTPException(409, "A trip is completed when its POD is approved")
    if body.status in ("ARRIVED", "DELIVERED") and body.odometer_end is not None:
        if t.odometer_start and body.odometer_end < t.odometer_start:
            raise HTTPException(422, "Closing odometer is below opening odometer")
        t.odometer_end = body.odometer_end
        v = db.get(Vehicle, t.vehicle_id)
        v.odometer_km = max(v.odometer_km or 0, body.odometer_end)
    if body.unloaded_weight_kg is not None:
        t.unloaded_weight_kg = body.unloaded_weight_kg
        tripsvc.add_event(db, t, ctx, "UNLOADING", reason=f"Unloaded {body.unloaded_weight_kg} kg")
    if body.status == "CANCELLED":
        t.cancel_reason = body.reason
    tripsvc.transition(db, t, body.status, ctx, body.reason, body.at)
    tripsvc.refresh_delay(t)
    db.commit()
    return trip_out(db, t, True)


class EventIn(BaseModel):
    event_type: str
    reason: str = Field(min_length=2)
    delay_minutes: int | None = None
    lat: float | None = None
    lng: float | None = None
    new_expected_arrival: datetime | None = None


@router.post("/trips/{tid}/events", status_code=201)
def add_event(tid: uuid.UUID, body: EventIn, ctx: Ctx = Depends(require("trips.dispatch")), db: Session = Depends(get_db)):
    t = tenant_get(db, Trip, tid, ctx)
    if body.event_type not in ("DELAY", "EXCEPTION", "CHECKPOINT", "NOTE", "LOADING", "UNLOADING"):
        raise HTTPException(422, "Unknown event type")
    e = TripEvent(company_id=t.company_id, trip_id=t.id, event_type=body.event_type, reason=body.reason,
                  delay_minutes=body.delay_minutes, occurred_at=datetime.now(timezone.utc), user_id=ctx.user.id,
                  location=point(body.lat, body.lng))
    db.add(e)
    if body.event_type == "DELAY":
        t.is_delayed = True
        if body.new_expected_arrival:
            t.expected_arrival = body.new_expected_arrival
        elif body.delay_minutes and t.expected_arrival:
            from datetime import timedelta
            t.expected_arrival = t.expected_arrival + timedelta(minutes=body.delay_minutes)
    db.commit()
    return trip_out(db, t, True)


@router.post("/trips/{tid}/lr", status_code=201)
def make_lr(tid: uuid.UUID, ctx: Ctx = Depends(require("documents.write")), db: Session = Depends(get_db)):
    t = tenant_get(db, Trip, tid, ctx)
    d = generate_lr(db, ctx, t)
    db.commit()
    return doc_out(d)
