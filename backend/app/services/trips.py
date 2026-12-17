from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.core.audit import audit
from app.models import Trip, TripEvent, Order, Vehicle, Driver, DispatchRecord, PodRecord, DriverAdvance

TRANSITIONS = {
    "PLANNED": {"VEHICLE_ASSIGNED", "CANCELLED"},
    "VEHICLE_ASSIGNED": {"DISPATCHED", "PLANNED", "CANCELLED"},
    "DISPATCHED": {"IN_TRANSIT", "AT_CHECKPOINT", "ARRIVED", "CANCELLED"},
    "IN_TRANSIT": {"AT_CHECKPOINT", "ARRIVED"},
    "AT_CHECKPOINT": {"IN_TRANSIT", "ARRIVED"},
    "ARRIVED": {"DELIVERED"},
    "DELIVERED": {"COMPLETED"},
    "COMPLETED": set(),
    "CANCELLED": set(),
}
ACTIVE = {"VEHICLE_ASSIGNED", "DISPATCHED", "IN_TRANSIT", "AT_CHECKPOINT", "ARRIVED"}
AVG_SPEED_KMPH = Decimal("35")  # Indian highway FTL planning average incl. halts


def now():
    return datetime.now(timezone.utc)


def estimate_hours(distance_km: int | None) -> Decimal | None:
    if not distance_km:
        return None
    return (Decimal(distance_km) / AVG_SPEED_KMPH).quantize(Decimal("0.1"))


def add_event(db, trip, ctx, event_type, from_s=None, to_s=None, reason=None, delay=None, at=None):
    db.add(TripEvent(company_id=trip.company_id, trip_id=trip.id, event_type=event_type, from_status=from_s,
                     to_status=to_s, reason=reason, delay_minutes=delay, occurred_at=at or now(),
                     user_id=ctx.user.id if ctx else None))


def transition(db: Session, trip: Trip, to: str, ctx, reason: str | None = None, at: datetime | None = None):
    frm = trip.status
    if to not in TRANSITIONS.get(frm, set()):
        raise HTTPException(409, f"Trip cannot move from {frm} to {to}")
    if to == "VEHICLE_ASSIGNED" and not (trip.vehicle_id and trip.driver_id):
        raise HTTPException(422, "Assign both vehicle and driver first")
    trip.status = to
    ts = at or now()
    if to == "ARRIVED":
        trip.arrived_at = ts
    elif to == "DELIVERED":
        trip.delivered_at = trip.delivered_at or ts
    elif to == "COMPLETED":
        trip.completed_at = ts
    add_event(db, trip, ctx, "STATUS", frm, to, reason, at=ts)
    _sync_resources(db, trip)
    _sync_order(db, trip)
    audit(db, ctx, "trip", trip.id, f"status:{frm}->{to}", {"status": frm}, {"status": to})


def _sync_resources(db, trip: Trip):
    busy = trip.status in ACTIVE  # truck & driver are free once goods are delivered
    for model, rid in ((Vehicle, trip.vehicle_id), (Driver, trip.driver_id)):
        if not rid:
            continue
        r = db.get(model, rid)
        field = "availability" if model is Vehicle else "status"
        if busy:
            setattr(r, field, "ON_TRIP")
        elif getattr(r, field) == "ON_TRIP":
            other = db.scalar(select(func.count()).select_from(Trip).where(
                (Trip.vehicle_id == rid) if model is Vehicle else (Trip.driver_id == rid),
                Trip.id != trip.id, Trip.status.in_(ACTIVE)))
            if not other:
                setattr(r, field, "AVAILABLE")


ORDER_FROM_TRIP = {"VEHICLE_ASSIGNED": "ASSIGNED", "DISPATCHED": "IN_TRANSIT", "IN_TRANSIT": "IN_TRANSIT",
                   "AT_CHECKPOINT": "IN_TRANSIT", "ARRIVED": "IN_TRANSIT", "DELIVERED": "DELIVERED",
                   "COMPLETED": "COMPLETED"}
ORDER_RANK = ["DRAFT", "CONFIRMED", "ASSIGNED", "IN_TRANSIT", "DELIVERED", "COMPLETED"]


def _sync_order(db, trip: Trip):
    order = db.get(Order, trip.order_id)
    if order.status == "CANCELLED":
        return
    trips = db.scalars(select(Trip).where(Trip.order_id == order.id, Trip.status != "CANCELLED",
                                          Trip.deleted_at.is_(None))).all()
    if not trips:
        order.status = "CONFIRMED"
        return
    # order progresses to the *least advanced* live trip's state (multi-truck orders complete together)
    ranks = [ORDER_RANK.index(ORDER_FROM_TRIP.get(t.status, "CONFIRMED")) for t in trips]
    order.status = ORDER_RANK[min(ranks)]


def dispatch(db, trip: Trip, ctx, odometer_start: int, loaded_weight_kg, seal_no, driver_advance, remarks, at=None):
    if trip.status != "VEHICLE_ASSIGNED":
        raise HTTPException(409, "Only trips with an assigned vehicle and driver can be dispatched")
    veh = db.get(Vehicle, trip.vehicle_id)
    if veh.archived or veh.availability == "MAINTENANCE":
        raise HTTPException(409, "Vehicle is not available for dispatch")
    if odometer_start < (veh.odometer_km or 0):
        raise HTTPException(422, f"Odometer cannot be below vehicle's last reading ({veh.odometer_km} km)")
    ts = at or now()
    trip.dispatched_at = ts
    trip.odometer_start = odometer_start
    trip.loaded_weight_kg = loaded_weight_kg
    hrs = trip.planned_hours or estimate_hours(trip.planned_distance_km)
    trip.planned_hours = hrs
    if hrs:
        trip.expected_arrival = ts + timedelta(hours=float(hrs))
    db.add(DispatchRecord(company_id=trip.company_id, trip_id=trip.id, dispatched_by=ctx.user.id, dispatched_at=ts,
                          odometer_start=odometer_start, loaded_weight_kg=loaded_weight_kg, seal_no=seal_no,
                          driver_advance=driver_advance or 0, remarks=remarks))
    if driver_advance and Decimal(driver_advance) > 0:
        db.add(DriverAdvance(company_id=trip.company_id, driver_id=trip.driver_id, trip_id=trip.id,
                             amount=driver_advance, given_on=ts.date(), given_by=ctx.user.id))
    add_event(db, trip, ctx, "LOADING", reason=f"Loaded {loaded_weight_kg or '-'} kg, seal {seal_no or '-'}", at=ts)
    transition(db, trip, "DISPATCHED", ctx, at=ts)
    if not db.scalar(select(PodRecord).where(PodRecord.trip_id == trip.id)):
        db.add(PodRecord(company_id=trip.company_id, trip_id=trip.id, status="PENDING"))


def refresh_delay(trip: Trip, at: datetime | None = None) -> bool:
    """A trip is delayed when it is still moving after its expected arrival."""
    t = at or now()
    delayed = bool(trip.expected_arrival and trip.status in {"DISPATCHED", "IN_TRANSIT", "AT_CHECKPOINT"}
                   and trip.expected_arrival < t)
    if trip.arrived_at and trip.expected_arrival and trip.arrived_at > trip.expected_arrival + timedelta(hours=2):
        delayed = True
    trip.is_delayed = delayed
    return delayed
