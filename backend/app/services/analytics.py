"""Derived metrics. Everything here is computed from records at query time; nothing is hard-coded."""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import select, func, and_
from sqlalchemy.orm import Session
from app.models import (Vehicle, Driver, Trip, PodRecord, Invoice, Payment, PaymentAllocation, Expense, FuelRecord,
                        Customer, Document, VehicleMaintenance, Dispute, PaymentPromise, AuditLog, InvoiceItem, Order)
from app.services.fmt import money, today_ist
from app.services.invoicing import aging_bucket, overdue_days, COLLECTIBLE

D0 = Decimal(0)
ACTIVE_TRIP = ["VEHICLE_ASSIGNED", "DISPATCHED", "IN_TRANSIT", "AT_CHECKPOINT", "ARRIVED"]
EXPIRY_FIELDS = [("insurance_expiry", "Insurance"), ("fitness_expiry", "Fitness"), ("permit_expiry", "Permit"),
                 ("puc_expiry", "PUC")]


def _months_back(today: date, n: int) -> list[date]:
    out, y, m = [], today.year, today.month
    for _ in range(n):
        out.append(date(y, m, 1))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(out))


def expiries(db, company_id, today, within=30) -> list[dict]:
    out = []
    lim = today + timedelta(days=within)
    for v in db.scalars(select(Vehicle).where(Vehicle.company_id == company_id, Vehicle.deleted_at.is_(None),
                                             Vehicle.archived.is_(False))):
        for f, label in EXPIRY_FIELDS:
            d = getattr(v, f)
            if d and d <= lim:
                out.append({"kind": "vehicle", "id": str(v.id), "name": v.registration_no, "document": label,
                            "expiry": d.isoformat(), "days_left": (d - today).days})
    for dr in db.scalars(select(Driver).where(Driver.company_id == company_id, Driver.deleted_at.is_(None))):
        if dr.licence_expiry and dr.licence_expiry <= lim:
            out.append({"kind": "driver", "id": str(dr.id), "name": dr.full_name, "document": "Driving licence",
                        "expiry": dr.licence_expiry.isoformat(), "days_left": (dr.licence_expiry - today).days})
    return sorted(out, key=lambda x: x["days_left"])


def dashboard(db: Session, company_id, branch_id=None, today: date | None = None) -> dict:
    today = today or today_ist()

    def b(stmt, model):
        stmt = stmt.where(model.company_id == company_id)
        if branch_id and hasattr(model, "branch_id"):
            stmt = stmt.where((model.branch_id == branch_id) | model.branch_id.is_(None))
        return stmt
    vehicles = db.scalars(b(select(Vehicle).where(Vehicle.deleted_at.is_(None), Vehicle.archived.is_(False)), Vehicle)).all()
    trips = db.scalars(b(select(Trip).where(Trip.deleted_at.is_(None)), Trip)).all()
    invs = db.scalars(b(select(Invoice).where(Invoice.workflow_status != "CANCELLED"), Invoice)).all()
    month_start = today.replace(day=1)
    pods_pending = db.scalar(select(func.count()).select_from(PodRecord).join(Trip).where(
        PodRecord.company_id == company_id, PodRecord.status.in_(["PENDING", "SUBMITTED", "UNDER_VERIFICATION",
                                                                   "RESUBMISSION_REQUIRED", "REJECTED"]),
        Trip.status.in_(["ARRIVED", "DELIVERED", "COMPLETED"])))
    collectible = [i for i in invs if i.workflow_status in COLLECTIBLE and i.balance_due > 0]
    received_month = db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.company_id == company_id, Payment.verification == "VERIFIED", Payment.payment_date >= month_start)) or 0
    aging = defaultdict(lambda: D0)
    for i in collectible:
        aging[aging_bucket(i, today)] += i.balance_due
    kpis = {
        "vehicles_total": len(vehicles),
        "vehicles_available": sum(v.availability == "AVAILABLE" for v in vehicles),
        "vehicles_on_trip": sum(v.availability == "ON_TRIP" for v in vehicles),
        "vehicles_maintenance": sum(v.availability == "MAINTENANCE" for v in vehicles),
        "trips_active": sum(t.status in ACTIVE_TRIP for t in trips),
        "trips_completed_month": sum(t.status == "COMPLETED" and t.completed_at and t.completed_at.date() >= month_start
                                     for t in trips),
        "trips_delayed": sum(t.is_delayed and t.status in ACTIVE_TRIP for t in trips),
        "pods_pending": pods_pending or 0,
        "invoices_pending": sum(i.workflow_status in ("DRAFT", "DOCUMENTATION_PENDING", "READY_FOR_SUBMISSION")
                                for i in invs),
        "uninvoiced_trips": db.scalar(select(func.count()).select_from(Trip).outerjoin(
            InvoiceItem, InvoiceItem.trip_id == Trip.id).where(Trip.company_id == company_id,
                                                              Trip.status.in_(["DELIVERED", "COMPLETED"]),
                                                              InvoiceItem.id.is_(None))) or 0,
        "receivable_total": str(money(sum((i.balance_due for i in collectible), D0))),
        "overdue_total": str(money(sum((i.balance_due for i in collectible if overdue_days(i, today) > 0), D0))),
        "overdue_count": sum(overdue_days(i, today) > 0 for i in collectible),
        "received_this_month": str(money(received_month)),
        "disputed_count": sum(i.status == "DISPUTED" for i in invs),
    }
    # revenue (accrued = invoiced) & collections & expenses by month
    months = _months_back(today, 6)
    trend = []
    for m in months:
        nxt = (m.replace(day=28) + timedelta(days=4)).replace(day=1)
        inv_sum = sum((i.subtotal for i in invs if m <= i.invoice_date < nxt), D0)
        coll = db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.company_id == company_id, Payment.verification == "VERIFIED", Payment.payment_date >= m,
            Payment.payment_date < nxt)) or 0
        exp = db.scalar(select(func.coalesce(func.sum(Expense.amount), 0)).where(
            Expense.company_id == company_id, Expense.status == "APPROVED", Expense.deleted_at.is_(None),
            Expense.expense_date >= m, Expense.expense_date < nxt)) or 0
        trend.append({"month": m.strftime("%b %y"), "invoiced": float(inv_sum), "collected": float(coll),
                      "expenses": float(exp)})
    exp_by_cat = db.execute(select(Expense.category, func.sum(Expense.amount)).where(
        Expense.company_id == company_id, Expense.status == "APPROVED", Expense.deleted_at.is_(None),
        Expense.expense_date >= months[0]).group_by(Expense.category)).all()
    # utilisation over the last 30 days: share of vehicle-days on trip
    window = 30
    start = datetime.combine(today - timedelta(days=window), datetime.min.time(), tzinfo=timezone.utc)
    end = datetime.combine(today + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
    util = []
    for v in vehicles:
        busy = 0.0
        for t in trips:
            if t.vehicle_id != v.id or not t.dispatched_at:
                continue
            s = max(t.dispatched_at, start)
            e = min(t.completed_at or t.delivered_at or end, end)
            if e > s:
                busy += (e - s).total_seconds() / 86400
        util.append({"vehicle": v.registration_no, "utilisation": round(min(busy / window, 1) * 100, 1)})
    profit = trip_profitability(db, company_id, limit=8, branch_id=branch_id)
    alerts = []
    for t in trips:
        if t.is_delayed and t.status in ACTIVE_TRIP:
            alerts.append({"severity": "WARNING", "text": f"{t.trip_no} delayed ({t.origin} → {t.destination})",
                           "link": f"/trips/{t.id}"})
    for e in expiries(db, company_id, today, 15):
        alerts.append({"severity": "CRITICAL" if e["days_left"] < 0 else "WARNING",
                       "text": f"{e['name']}: {e['document']} {'expired' if e['days_left'] < 0 else 'expires in ' + str(e['days_left']) + ' days'}",
                       "link": f"/{'fleet' if e['kind'] == 'vehicle' else 'drivers'}/{e['id']}"})
    for i in sorted(collectible, key=lambda x: -overdue_days(x, today))[:5]:
        if overdue_days(i, today) > 15:
            alerts.append({"severity": "CRITICAL" if overdue_days(i, today) > 30 else "WARNING",
                           "text": f"{i.invoice_no} · {i.customer.name} overdue {overdue_days(i, today)} days",
                           "link": f"/invoices/{i.id}"})
    recent = db.scalars(select(AuditLog).where(AuditLog.company_id == company_id).order_by(AuditLog.id.desc()).limit(12)).all()
    return {
        "as_of": today.isoformat(), "kpis": kpis, "trend": trend,
        "expenses_by_category": [{"category": c, "amount": float(a)} for c, a in exp_by_cat],
        "aging": [{"bucket": k, "amount": float(aging.get(k, D0))} for k in ["NOT_DUE", "1_15", "16_30", "31_60", "60_PLUS"]],
        "utilisation": sorted(util, key=lambda x: -x["utilisation"]),
        "profitability": profit,
        "customer_payments": customer_behaviour(db, company_id, today)[:6],
        "expiries": expiries(db, company_id, today, 30)[:10],
        "alerts": alerts[:12],
        "recent_activity": [{"at": a.created_at.isoformat(), "actor": a.actor_label, "entity": a.entity_type,
                             "action": a.action, "entity_id": a.entity_id} for a in recent],
    }


def _maint_rate(db, company_id) -> dict:
    """Maintenance cost per km for each vehicle over trailing 180 days (allocation basis)."""
    since = today_ist() - timedelta(days=180)
    costs = dict(db.execute(select(VehicleMaintenance.vehicle_id, func.sum(VehicleMaintenance.cost)).where(
        VehicleMaintenance.company_id == company_id, VehicleMaintenance.status == "DONE",
        VehicleMaintenance.completed_date >= since).group_by(VehicleMaintenance.vehicle_id)).all())
    kms = dict(db.execute(select(Trip.vehicle_id, func.sum(Trip.odometer_end - Trip.odometer_start)).where(
        Trip.company_id == company_id, Trip.odometer_end.isnot(None), Trip.dispatched_at >= since)
        .group_by(Trip.vehicle_id)).all())
    return {vid: (Decimal(costs[vid]) / Decimal(kms[vid])) for vid in costs if kms.get(vid)}


def trip_profitability(db, company_id, limit=None, group_by: str | None = None, branch_id=None,
                       date_from: date | None = None, date_to: date | None = None):
    q = select(Trip).where(Trip.company_id == company_id, Trip.deleted_at.is_(None),
                           Trip.status.in_(["DELIVERED", "COMPLETED", "ARRIVED", "IN_TRANSIT", "DISPATCHED"]))
    if branch_id:
        q = q.where((Trip.branch_id == branch_id) | Trip.branch_id.is_(None))
    if date_from:
        q = q.where(Trip.dispatched_at >= datetime.combine(date_from, datetime.min.time(), tzinfo=timezone.utc))
    if date_to:
        q = q.where(Trip.dispatched_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc))
    trips = db.scalars(q.order_by(Trip.dispatched_at.desc().nullslast())).all()
    exp_rows = db.execute(select(Expense.trip_id, Expense.category, func.sum(Expense.amount)).where(
        Expense.company_id == company_id, Expense.status == "APPROVED", Expense.deleted_at.is_(None),
        Expense.trip_id.isnot(None)).group_by(Expense.trip_id, Expense.category)).all()
    exp = defaultdict(dict)
    for tid, cat, amt in exp_rows:
        exp[tid][cat] = Decimal(amt)
    rates = _maint_rate(db, company_id)
    items = {it.trip_id: it for it in db.scalars(select(InvoiceItem).join(Invoice).where(
        Invoice.company_id == company_id, Invoice.workflow_status != "CANCELLED"))}
    rows = []
    for t in trips:
        cats = exp.get(t.id, {})
        km = (t.odometer_end - t.odometer_start) if (t.odometer_end and t.odometer_start) else (t.planned_distance_km or 0)
        maint = money(rates.get(t.vehicle_id, D0) * km)
        direct = sum(cats.values(), D0) + (t.vehicle_hire_cost or D0)
        total = money(direct + maint)
        revenue = money(t.freight_amount)
        item = items.get(t.id)
        collected = D0
        inv_status, outstanding = "NOT_INVOICED", revenue
        if item:
            inv = db.get(Invoice, item.invoice_id)
            share = (item.amount / inv.subtotal) if inv.subtotal else D0
            collected = money(inv.amount_paid * share)
            outstanding = money(inv.balance_due * share)
            inv_status = inv.status
        contrib = revenue - total
        rows.append({
            "trip_id": str(t.id), "trip_no": t.trip_no, "date": (t.dispatched_at.date().isoformat() if t.dispatched_at else None),
            "route": f"{t.origin} → {t.destination}", "customer": t.customer.name if t.customer else None,
            "customer_id": str(t.customer_id), "vehicle": t.vehicle.registration_no if t.vehicle else None,
            "driver": t.driver.full_name if t.driver else None, "km": km, "status": t.status,
            "revenue": float(revenue), "diesel": float(cats.get("DIESEL", D0)), "toll": float(cats.get("TOLL", D0)),
            "driver_cost": float(cats.get("DRIVER_ALLOWANCE", D0)),
            "other_expenses": float(sum((v for k, v in cats.items() if k not in ("DIESEL", "TOLL", "DRIVER_ALLOWANCE")), D0)),
            "hire_cost": float(t.vehicle_hire_cost or 0), "maintenance_allocation": float(maint),
            "total_cost": float(total), "contribution": float(contrib),
            "margin_pct": round(float(contrib / revenue * 100), 1) if revenue else None,
            "collected": float(collected), "outstanding": float(outstanding), "invoice_status": inv_status,
        })
    if group_by:
        key = {"vehicle": "vehicle", "driver": "driver", "customer": "customer", "route": "route"}[group_by]
        g = defaultdict(lambda: {"trips": 0, "revenue": 0.0, "total_cost": 0.0, "contribution": 0.0, "collected": 0.0,
                                 "outstanding": 0.0, "km": 0})
        for r in rows:
            a = g[r[key] or "—"]
            a["trips"] += 1
            for f in ("revenue", "total_cost", "contribution", "collected", "outstanding", "km"):
                a[f] += r[f]
        out = [{"key": k, **v, "margin_pct": round(v["contribution"] / v["revenue"] * 100, 1) if v["revenue"] else None}
               for k, v in g.items()]
        return sorted(out, key=lambda x: -x["contribution"])
    return rows[:limit] if limit else rows


def customer_behaviour(db, company_id, today=None) -> list[dict]:
    """Historical behaviour only. It describes the past and does not guarantee future payment."""
    today = today or today_ist()
    out = []
    for c in db.scalars(select(Customer).where(Customer.company_id == company_id, Customer.deleted_at.is_(None))):
        invs = db.scalars(select(Invoice).where(Invoice.customer_id == c.id, Invoice.workflow_status != "CANCELLED",
                                               Invoice.workflow_status.in_(COLLECTIBLE))).all()
        if not invs:
            continue
        paid = [i for i in invs if i.status == "PAID" and i.paid_at]
        days_to_pay = [(i.paid_at.date() - i.invoice_date).days for i in paid]
        late = [i for i in paid if i.paid_at.date() > i.due_date] + [i for i in invs if i.status != "PAID" and overdue_days(i, today) > 0]
        disputes = db.scalar(select(func.count(func.distinct(Dispute.invoice_id))).where(
            Dispute.invoice_id.in_([i.id for i in invs]))) or 0
        partial = db.scalar(select(func.count(func.distinct(PaymentAllocation.invoice_id))).join(Invoice).where(
            Invoice.customer_id == c.id, Invoice.balance_due > 0, PaymentAllocation.amount > 0)) or 0
        promises = db.scalars(select(PaymentPromise).where(PaymentPromise.invoice_id.in_([i.id for i in invs]),
                                                          PaymentPromise.status.in_(["KEPT", "BROKEN"]))).all()
        delays = [(i.paid_at.date() - i.due_date).days for i in paid]
        out.append({
            "customer_id": str(c.id), "customer": c.name, "invoices": len(invs),
            "outstanding": float(sum((i.balance_due for i in invs), D0)),
            "overdue": float(sum((i.balance_due for i in invs if overdue_days(i, today) > 0), D0)),
            "avg_days_to_pay": round(sum(days_to_pay) / len(days_to_pay), 1) if days_to_pay else None,
            "avg_days_late": round(sum(delays) / len(delays), 1) if delays else None,
            "overdue_frequency_pct": round(len(late) / len(invs) * 100, 1),
            "dispute_frequency_pct": round(disputes / len(invs) * 100, 1),
            "partial_payment_frequency_pct": round(partial / len(invs) * 100, 1),
            "promises_kept": sum(p.status == "KEPT" for p in promises),
            "promises_broken": sum(p.status == "BROKEN" for p in promises),
            "payment_terms_days": c.payment_terms_days, "sample_size": len(paid),
        })
    return sorted(out, key=lambda x: -x["outstanding"])


def cashflow_forecast(db, company_id, weeks=8, today=None) -> dict:
    today = today or today_ist()
    beh = {b["customer_id"]: b for b in customer_behaviour(db, company_id, today)}
    buckets = [{"week_start": (today + timedelta(days=7 * w)).isoformat(), "by_due_date": 0.0, "expected": 0.0}
               for w in range(weeks)]
    overdue_unknown = 0.0
    details = []
    for inv in db.scalars(select(Invoice).where(Invoice.company_id == company_id, Invoice.balance_due > 0,
                                               Invoice.workflow_status.in_(COLLECTIBLE))):
        b = beh.get(str(inv.customer_id), {})
        lag = b.get("avg_days_late") or 0
        promise = db.scalar(select(PaymentPromise).where(PaymentPromise.invoice_id == inv.id, PaymentPromise.status == "OPEN"))
        expected = promise.promised_date if promise else inv.due_date + timedelta(days=max(0, round(lag)))
        basis = "promise" if promise else (f"due date + {round(lag)}d historical lag" if lag else "due date")
        if expected < today:
            expected = today  # already late; assume earliest possible, flagged below
            basis += " (already past – uncertain)"
        amt = float(inv.balance_due)
        wi = (expected - today).days // 7
        wd = (max(inv.due_date, today) - today).days // 7
        if wd < weeks:
            buckets[wd]["by_due_date"] += amt
        if wi < weeks:
            buckets[wi]["expected"] += amt
        else:
            overdue_unknown += amt
        details.append({"invoice_no": inv.invoice_no, "customer": inv.customer.name, "amount": amt,
                        "expected_date": expected.isoformat(), "basis": basis})
    return {"weeks": buckets, "beyond_horizon": overdue_unknown, "invoices": sorted(details, key=lambda d: d["expected_date"]),
            "disclaimer": "Estimate from due dates, open promises and each customer's historical payment lag. "
                          "Not a guarantee of collection."}


def fuel_anomalies(db, company_id) -> list[dict]:
    out = []
    trips = db.scalars(select(Trip).where(Trip.company_id == company_id, Trip.odometer_end.isnot(None),
                                          Trip.odometer_start.isnot(None))).all()
    for t in trips:
        litres = db.scalar(select(func.coalesce(func.sum(FuelRecord.litres), 0)).join(Expense).where(
            FuelRecord.trip_id == t.id, Expense.status != "REJECTED")) or 0
        km = t.odometer_end - t.odometer_start
        if not litres or km <= 0:
            continue
        kmpl = km / float(litres)
        exp = float(t.vehicle.expected_kmpl or 4)
        dev = (kmpl - exp) / exp * 100
        if dev < -15:
            out.append({"trip_id": str(t.id), "trip_no": t.trip_no, "vehicle": t.vehicle.registration_no,
                        "km": km, "litres": float(litres), "kmpl": round(kmpl, 2), "expected_kmpl": exp,
                        "deviation_pct": round(dev, 1),
                        "evidence": f"{km} km on {float(litres):.0f} L = {kmpl:.2f} km/L vs expected {exp} km/L",
                        "severity": "HIGH" if dev < -25 else "MEDIUM"})
    return sorted(out, key=lambda x: x["deviation_pct"])


def exception_summary(db, company_id, today=None) -> dict:
    today = today or today_ist()
    d = dashboard(db, company_id, today=today)
    k = d["kpis"]
    fa = fuel_anomalies(db, company_id)
    held = db.scalar(select(func.count()).select_from(Dispute).where(Dispute.company_id == company_id,
                                                                     Dispute.status.in_(["OPEN", "UNDER_REVIEW"])))
    lines = []
    if k["trips_delayed"]:
        lines.append(f"{k['trips_delayed']} active trip(s) are running past their expected arrival.")
    if k["pods_pending"]:
        lines.append(f"{k['pods_pending']} delivered trip(s) still lack an approved POD, blocking invoicing.")
    if k["uninvoiced_trips"]:
        lines.append(f"{k['uninvoiced_trips']} delivered trip(s) have not been invoiced yet.")
    if k["overdue_count"]:
        lines.append(f"{k['overdue_count']} invoice(s) are overdue, totalling ₹{float(k['overdue_total']):,.0f}.")
    if held:
        lines.append(f"{held} invoice dispute(s) are open; reminders on them are held for review.")
    if fa:
        lines.append(f"{len(fa)} trip(s) show fuel efficiency more than 15% below the vehicle's expected km/L "
                     f"(worst: {fa[0]['trip_no']}, {fa[0]['evidence']}).")
    exp = [e for e in d["expiries"] if e["days_left"] <= 15]
    if exp:
        lines.append(f"{len(exp)} vehicle/driver document(s) expire within 15 days or have expired.")
    return {"generated_at": datetime.now(timezone.utc).isoformat(), "method": "rule-based summary of live records",
            "lines": lines or ["No operational exceptions detected."], "kpis": k}
