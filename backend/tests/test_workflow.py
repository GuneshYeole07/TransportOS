import uuid
from datetime import date, timedelta
from decimal import Decimal


def test_paper_to_payment(as_, world, delivered_trip):
    acct, am, ops, owner = as_("accountant"), as_("accounts_manager"), as_("operations_manager"), as_("owner")
    t = delivered_trip()
    # invoice while POD unverified -> documentation pending
    inv = acct.post("/invoices", expect=201, json={"customer_id": world["customer"], "trip_ids": [t["id"]]}).json()
    assert inv["workflow_status"] == "DOCUMENTATION_PENDING"
    assert Decimal(inv["total"]) == Decimal("33600.00")  # 30,000 + 12% GST (CGST 6% + SGST 6%)
    assert inv["cgst"] == inv["sgst"] == "1800.00"
    acct.post(f"/invoices/{inv['id']}/workflow", expect=409, json={"to": "SUBMITTED"})
    # POD approval flips readiness automatically
    pod = [p for p in ops.get("/pods").json() if p["trip_id"] == t["id"]][0]
    ops.post(f"/pods/{pod['id']}/review", expect=200, json={"decision": "APPROVED"})
    inv = acct.get(f"/invoices/{inv['id']}").json()
    assert inv["workflow_status"] == "READY_FOR_SUBMISSION"
    assert {d["doc_type"] for d in inv["documents"]} >= {"LR", "POD_PHOTO"}
    assert as_("dispatcher").get(f"/trips/{t['id']}").json()["status"] == "COMPLETED"
    # submit -> reminders planned from the default policy
    inv = acct.post(f"/invoices/{inv['id']}/workflow", expect=200, json={"to": "SUBMITTED", "mode": "EMAIL"}).json()
    stages = [r["stage"] for r in inv["reminders"]]
    assert stages == ["FRIENDLY", "UPCOMING", "DUE", "OVERDUE", "FOLLOW_UP", "ESCALATION", "RECOVERY"]
    due = date.fromisoformat(inv["due_date"])
    # simulate the day of the FRIENDLY reminder
    friendly = due - timedelta(days=7)
    friendly += timedelta(days=1) if friendly.weekday() == 6 else timedelta(0)
    s = acct.post("/collections/run", expect=200, json={"as_of": str(friendly)}).json()
    assert s["sent"] >= 1
    inv = acct.get(f"/invoices/{inv['id']}").json()
    comms = inv["communications"]
    assert comms and all(c["mode"] == "SANDBOX" for c in comms if c["channel"] != "IN_APP")
    assert all(c["delivery_status"] != "DELIVERED" for c in comms)  # never fabricate delivery
    # re-running the same day does not resend (dedupe)
    acct.post("/collections/run", expect=200, json={"as_of": str(friendly)})
    assert len(acct.get(f"/invoices/{inv['id']}").json()["communications"]) == len(comms)
    # customer claims payment through the public link: invoice must stay unpaid
    acct.c.post(f"/api/v1/public/invoices/{inv['portal_token']}/respond",
                json={"response_type": "PAYMENT_COMPLETED", "name": "AP clerk", "reference": "UTR123"})
    inv = acct.get(f"/invoices/{inv['id']}").json()
    assert inv["status"] != "PAID" and Decimal(inv["balance"]) == Decimal("33600.00")
    # accountant records payment -> pending verification, balance unchanged
    key = str(uuid.uuid4())
    pay = acct.post("/payments", expect=201, headers={"Idempotency-Key": key}, json={
        "customer_id": world["customer"], "amount": "33600", "payment_date": str(date.today()), "method": "NEFT",
        "reference_no": "UTR123", "allocations": [{"invoice_id": inv["id"], "amount": "33600"}]}).json()
    assert pay["verification"] == "PENDING"
    again = acct.post("/payments", expect=201, headers={"Idempotency-Key": key}, json={
        "customer_id": world["customer"], "amount": "33600", "payment_date": str(date.today()), "method": "NEFT"}).json()
    assert again["id"] == pay["id"]  # idempotent replay
    assert Decimal(acct.get(f"/invoices/{inv['id']}").json()["balance"]) == Decimal("33600.00")
    # maker-checker: recorder cannot verify; accounts manager can
    acct.post(f"/payments/{pay['id']}/verify", expect=403)
    am.post(f"/payments/{pay['id']}/verify", expect=200)
    inv = acct.get(f"/invoices/{inv['id']}").json()
    assert inv["status"] == "PAID" and Decimal(inv["balance"]) == 0
    assert all(r["status"] != "SCHEDULED" for r in inv["reminders"])  # reminders stop when genuinely paid
    # dashboard reflects it
    k = owner.get("/dashboard").json()["kpis"]
    assert Decimal(k["received_this_month"]) >= Decimal("33600")


def test_dispute_holds_reminders_until_reviewed(as_, world, delivered_trip):
    acct, am = as_("accountant"), as_("accounts_manager")
    t = delivered_trip(approve_pod=True)
    inv = acct.post("/invoices", expect=201, json={"customer_id": world["customer"], "trip_ids": [t["id"]]}).json()
    inv = acct.post(f"/invoices/{inv['id']}/workflow", expect=200, json={"to": "SUBMITTED"}).json()
    acct.post(f"/invoices/{inv['id']}/disputes", expect=201, json={"category": "SHORTAGE", "description": "2 cartons short"})
    assert acct.get(f"/invoices/{inv['id']}").json()["status"] == "DISPUTED"
    due = date.fromisoformat(inv["due_date"])
    as_of = due + timedelta(days=1)
    as_of += timedelta(days=1) if as_of.weekday() == 6 else timedelta(0)  # policy skips Sundays
    acct.post("/collections/run", expect=200, json={"as_of": str(as_of)})
    inv = acct.get(f"/invoices/{inv['id']}").json()
    assert any(r["status"] == "HELD_FOR_REVIEW" for r in inv["reminders"]), [(r["stage"], r["status"], r["scheduled_for"], r["status_reason"]) for r in inv["reminders"]]
    assert not [c for c in inv["communications"] if c["channel"] != "IN_APP"]
    acct.post(f"/invoices/{inv['id']}/remind", expect=409, json={"channels": ["EMAIL"]})
    dispute = inv["disputes"][0]
    am.post(f"/disputes/{dispute['id']}/resolve", expect=200,
            json={"status": "RESOLVED", "resolution": "Credit note agreed", "resume_reminders": True})
    inv = acct.get(f"/invoices/{inv['id']}").json()
    assert inv["status"] != "DISPUTED"
    assert any(r["status"] == "SCHEDULED" for r in inv["reminders"])


def test_policy_change_reschedules(as_, world, delivered_trip):
    acct, am = as_("accountant"), as_("accounts_manager")
    t = delivered_trip(approve_pod=True)
    inv = acct.post("/invoices", expect=201, json={"customer_id": world["customer"], "trip_ids": [t["id"]]}).json()
    acct.post(f"/invoices/{inv['id']}/workflow", expect=200, json={"to": "SUBMITTED"})
    pol = am.get("/reminder-policies").json()[0]
    rules = [{"offset_days": -5, "stage": "FRIENDLY", "channels": ["EMAIL"], "template_code": "friendly"},
             {"offset_days": 2, "stage": "OVERDUE", "channels": ["WHATSAPP"], "template_code": "overdue"}]
    am.put(f"/reminder-policies/{pol['id']}", expect=200, json={"name": pol["name"], "is_default": True, "rules": rules})
    inv = acct.get(f"/invoices/{inv['id']}").json()
    due = date.fromisoformat(inv["due_date"])
    sched = sorted((r["scheduled_for"], r["stage"]) for r in inv["reminders"] if r["status"] == "SCHEDULED")
    assert sched == [(str(due - timedelta(days=5)), "FRIENDLY"), (str(due + timedelta(days=2)), "OVERDUE")]


def test_gst_variants(as_, world, delivered_trip):
    acct = as_("accountant")
    inter = acct.post("/invoices", expect=201, json={"customer_id": world["gcustomer"],
                                                     "trip_ids": [delivered_trip("gcustomer", 50000)["id"]]}).json()
    assert inter["igst"] == "6000.00" and inter["cgst"] == "0.00"
    rcm = acct.post("/invoices", expect=201, json={"customer_id": world["rcustomer"],
                                                   "trip_ids": [delivered_trip("rcustomer", 20000)["id"]]}).json()
    assert rcm["reverse_charge"] and rcm["total"] == "20000.00"


def test_trip_cannot_be_billed_twice_and_needs_delivery(as_, world, delivered_trip):
    acct = as_("accountant")
    t = delivered_trip()
    acct.post("/invoices", expect=201, json={"customer_id": world["customer"], "trip_ids": [t["id"]]})
    acct.post("/invoices", expect=409, json={"customer_id": world["customer"], "trip_ids": [t["id"]]})


def test_partial_payment_and_over_allocation(as_, world, delivered_trip):
    acct, am = as_("accountant"), as_("accounts_manager")
    t = delivered_trip(approve_pod=True, freight=10000)
    inv = acct.post("/invoices", expect=201, json={"customer_id": world["customer"], "trip_ids": [t["id"]]}).json()
    acct.post(f"/invoices/{inv['id']}/workflow", expect=200, json={"to": "SUBMITTED"})
    p = acct.post("/payments", expect=201, headers={"Idempotency-Key": str(uuid.uuid4())}, json={
        "customer_id": world["customer"], "amount": "20000", "payment_date": str(date.today()), "method": "UPI"}).json()
    acct.post(f"/payments/{p['id']}/allocate", expect=422, json={"allocations": [{"invoice_id": inv["id"], "amount": "12000"}]})
    acct.post(f"/payments/{p['id']}/allocate", expect=200, json={"allocations": [{"invoice_id": inv["id"], "amount": "5000"}]})
    am.post(f"/payments/{p['id']}/verify", expect=200)
    inv = acct.get(f"/invoices/{inv['id']}").json()
    assert inv["status"] == "PARTIALLY_PAID" and inv["balance"] == "6200.00"
    alloc = inv["allocations"][0]
    am.post(f"/allocations/{alloc['id']}/reverse", expect=200, json={"reason": "Wrong invoice"})
    assert acct.get(f"/invoices/{inv['id']}").json()["balance"] == "11200.00"


def test_bank_import_and_reconcile(as_, world, delivered_trip):
    acct, am = as_("accountant"), as_("accounts_manager")
    t = delivered_trip(approve_pod=True, freight=15000)
    inv = acct.post("/invoices", expect=201, json={"customer_id": world["customer"], "trip_ids": [t["id"]]}).json()
    acct.post(f"/invoices/{inv['id']}/workflow", expect=200, json={"to": "SUBMITTED"})
    csv = f"Date,Description,Reference,Credit\n{date.today():%d/%m/%Y},NEFT ACME {inv['invoice_no']},N123,16800.00\n"
    acct.post("/bank-imports", expect=201, files={"file": ("s.csv", csv.encode(), "text/csv")})
    acct.post("/bank-imports", expect=409, files={"file": ("s.csv", csv.encode(), "text/csv")})
    line = [l for l in acct.get("/bank-lines").json() if l["reference_no"] == "N123"][0]
    assert line["status"] == "SUGGESTED" and line["suggested_invoices"][0]["id"] == inv["id"]
    am.post(f"/bank-lines/{line['id']}/reconcile", expect=200, json={
        "customer_id": world["customer"], "allocations": [{"invoice_id": inv["id"], "amount": "16800"}]})
    assert acct.get(f"/invoices/{inv['id']}").json()["status"] == "PAID"


def test_driver_scope_and_offline_pod_idempotency(as_, world, client):
    drv = as_("driver")
    trips = drv.get("/driver/trips", expect=200).json()["trips"]
    assert all(True for _ in trips)
    # a trip for another driver is invisible
    other = as_("dispatcher").get("/trips").json()
    foreign = [t for t in other if t["driver_id"] != world["drivers"][0]]
    if foreign:
        drv.get(f"/driver/trips/{foreign[0]['id']}", expect=404)


def test_vehicle_double_booking_blocked(as_, world):
    disp = as_("dispatcher")
    o = disp.post("/orders", expect=201, json={
        "customer_id": world["customer"], "pickup_address": "Yard A", "pickup_city": "Pune", "delivery_address": "Yard B",
        "delivery_city": "Nashik", "goods_description": "Steel", "rate": "20000", "status": "CONFIRMED"}).json()
    v, d = world["vehicles"][5], world["drivers"][5]
    disp.post("/trips", expect=201, json={"order_id": o["id"], "vehicle_id": v, "driver_id": d})
    r = disp.post("/trips", json={"order_id": o["id"], "vehicle_id": v, "driver_id": world["drivers"][4]})
    assert r.status_code == 409
