import re
import uuid
from datetime import date, timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.db import get_db
from app.core.deps import require, Ctx
from app.services import analytics as an
from app.services.fmt import today_ist, inr

router = APIRouter(tags=["analytics"])


@router.get("/dashboard")
def dashboard(ctx: Ctx = Depends(require("dashboard.view")), db: Session = Depends(get_db)):
    d = an.dashboard(db, ctx.company_id, ctx.branch_id)
    if "profitability.view" not in ctx.perms:
        d["profitability"] = []
    if "invoices.read" not in ctx.perms:  # dispatcher etc. see operations only
        for k in ("receivable_total", "overdue_total", "received_this_month"):
            d["kpis"][k] = None
        d["aging"], d["customer_payments"] = [], []
    return d


@router.get("/analytics/profitability")
def profitability(group_by: str | None = None, date_from: date | None = None, date_to: date | None = None,
                  ctx: Ctx = Depends(require("profitability.view")), db: Session = Depends(get_db)):
    rows = an.trip_profitability(db, ctx.company_id, group_by=group_by, branch_id=ctx.branch_id,
                                 date_from=date_from, date_to=date_to)
    return {"rows": rows, "definitions": {
        "revenue": "Accrued freight revenue for delivered/in-progress trips (invoiced or not).",
        "collected": "Cash actually received: verified payments allocated to the trip's invoice, pro-rata.",
        "contribution": "Revenue minus approved direct trip expenses, hire cost and a maintenance allocation "
                        "(vehicle's last-180-day maintenance cost per km × trip km). This is a management "
                        "contribution figure, not recognised accounting profit (no depreciation, EMI, salaries, "
                        "overheads or tax).",
    }}


@router.get("/analytics/customers")
def customers(ctx: Ctx = Depends(require("collections.read")), db: Session = Depends(get_db)):
    return {"rows": an.customer_behaviour(db, ctx.company_id),
            "disclaimer": "Historical behaviour from recorded invoices and payments. It is not a prediction or guarantee "
                          "of future payment."}


@router.get("/analytics/cashflow")
def cashflow(ctx: Ctx = Depends(require("collections.read")), db: Session = Depends(get_db)):
    return an.cashflow_forecast(db, ctx.company_id)


@router.get("/analytics/fuel")
def fuel(ctx: Ctx = Depends(require("expenses.read")), db: Session = Depends(get_db)):
    return an.fuel_anomalies(db, ctx.company_id)


@router.get("/ai/exceptions")
def exceptions(ctx: Ctx = Depends(require("ai.use")), db: Session = Depends(get_db)):
    return an.exception_summary(db, ctx.company_id)


class AskIn(BaseModel):
    question: str


INTENTS = [
    (r"(overdue|outstanding|owe|receivable).*(customer|who)|top.*(debtor|overdue)", "top_overdue"),
    (r"(profit|margin|contribution).*(route|lane)", "profit_route"),
    (r"(profit|margin|contribution).*(vehicle|truck)", "profit_vehicle"),
    (r"(profit|margin|contribution).*(customer|client)", "profit_customer"),
    (r"(fuel|diesel|mileage|kmpl)", "fuel"),
    (r"(cash ?flow|expect.*(collect|receive)|forecast)", "cashflow"),
    (r"(delay|late).*(trip)|trip.*(delay|late)", "delays"),
    (r"(expir|insurance|fitness|permit|puc|licen)", "expiry"),
]


@router.post("/ai/ask")
def ask(body: AskIn, ctx: Ctx = Depends(require("ai.use")), db: Session = Depends(get_db)):
    """Natural-language analytics. Deterministic intent matching over live data; every answer carries its data.
    An LLM adapter can replace the intent parser (server-side key only); it never writes records."""
    q = body.question.lower()
    intent = next((name for pat, name in INTENTS if re.search(pat, q)), None)
    if not intent:
        return {"intent": None, "answer": "I can answer questions about overdue customers, profitability by route/"
                "vehicle/customer, fuel efficiency, cash-flow forecast, delayed trips and document expiries.",
                "data": []}
    cid = ctx.company_id
    if intent == "top_overdue":
        rows = [r for r in an.customer_behaviour(db, cid) if r["overdue"] > 0][:5]
        ans = "; ".join(f"{r['customer']} {inr(r['overdue'])} overdue" for r in rows) or "No overdue customers."
        return {"intent": intent, "answer": ans, "data": rows}
    if intent.startswith("profit_"):
        if "profitability.view" not in ctx.perms:
            raise HTTPException(403, "Missing permission: profitability.view")
        g = intent.split("_")[1]
        rows = an.trip_profitability(db, cid, group_by=g)
        top = rows[:3]
        ans = "Highest contribution: " + "; ".join(f"{r['key']} {inr(r['contribution'])} ({r['margin_pct']}%)" for r in top)
        return {"intent": intent, "answer": ans, "data": rows, "note": "Contribution, not accounting profit."}
    if intent == "fuel":
        rows = an.fuel_anomalies(db, cid)
        ans = f"{len(rows)} trip(s) below expected fuel efficiency." + (f" Worst: {rows[0]['trip_no']} – {rows[0]['evidence']}." if rows else "")
        return {"intent": intent, "answer": ans, "data": rows}
    if intent == "cashflow":
        f = an.cashflow_forecast(db, cid)
        nxt = sum(w["expected"] for w in f["weeks"][:4])
        return {"intent": intent, "answer": f"About {inr(nxt)} is expected in the next 4 weeks. {f['disclaimer']}",
                "data": f["weeks"]}
    if intent == "delays":
        from app.models import Trip
        rows = db.scalars(select(Trip).where(Trip.company_id == cid, Trip.is_delayed.is_(True),
                                            Trip.status.in_(an.ACTIVE_TRIP))).all()
        return {"intent": intent, "answer": f"{len(rows)} active trip(s) delayed.",
                "data": [{"trip_no": t.trip_no, "route": f"{t.origin} → {t.destination}",
                          "expected_arrival": t.expected_arrival.isoformat() if t.expected_arrival else None} for t in rows]}
    rows = an.expiries(db, cid, today_ist(), 30)
    return {"intent": intent, "answer": f"{len(rows)} document(s) expire within 30 days or have expired.", "data": rows}
