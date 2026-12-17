"""Seed realistic *fictional* demo data by driving the real services (so every balance and status is consistent).

Usage:  python -m app.seed            (wipes and reseeds the configured database)
All companies, people, GSTINs and phone numbers below are invented for demonstration.
"""
import asyncio
import io
import random
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from PIL import Image, ImageDraw
from sqlalchemy import select, text
from starlette.datastructures import UploadFile
from app.core.db import SessionLocal, engine
from app.core.deps import Ctx
from app.core.permissions import PERMISSIONS, ROLES
from app.core.security import hash_password
from app.models import *  # noqa
from app.services import trips as tripsvc, invoicing as invsvc, collections as col, payments as pay
from app.services.documents import generate_lr, create_document
from app.services.fmt import today_ist, IST
from app.modules.documents import submit_pod_core, review_pod, PodReviewIn

PASSWORD = "Demo@12345"
rnd = random.Random(42)


def png(lines: list[str], size=(640, 420), bg="white", font_size=18) -> bytes:
    from PIL import ImageFont
    font = ImageFont.load_default(size=font_size)
    img = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(img)
    y = 20
    for ln in lines:
        d.text((24, y), ln, fill="black", font=font)
        y += int(font_size * 1.5)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def jpeg_photo(label: str) -> bytes:
    img = Image.new("RGB", (800, 600), (rnd.randint(90, 160), rnd.randint(90, 140), rnd.randint(80, 120)))
    d = ImageDraw.Draw(img)
    d.rectangle([150, 180, 650, 470], fill=(200, 170, 120), outline=(60, 40, 20), width=4)
    d.text((170, 200), label, fill="black")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    return buf.getvalue()


def ctx_for(db, user: User) -> Ctx:
    perms = {p.code for p in user.role.permissions}
    return Ctx(user=user, company_id=user.company_id, perms=perms, role=user.role.code, scope=user.role.scope,
               branch_id=None, ip="seed")


def dt(d: date, hour=9, minute=0) -> datetime:
    return datetime(d.year, d.month, d.day, hour, minute, tzinfo=IST).astimezone(timezone.utc)


def reset():
    with engine.begin() as c:
        c.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER audit_logs_immutable"))
        c.execute(text("ALTER TABLE payment_allocations DISABLE TRIGGER payment_allocations_immutable"))
        tables = [t for t in Base.metadata.sorted_tables]
        c.execute(text("TRUNCATE " + ", ".join(f'"{t.name}"' for t in tables) + " RESTART IDENTITY CASCADE"))
        c.execute(text("ALTER TABLE audit_logs ENABLE TRIGGER audit_logs_immutable"))
        c.execute(text("ALTER TABLE payment_allocations ENABLE TRIGGER payment_allocations_immutable"))


def seed_platform(db):
    perms = {}
    for code, desc in PERMISSIONS.items():
        p = Permission(code=code, description=desc)
        db.add(p)
        perms[code] = p
    roles = {}
    for code, (name, scope, ps) in ROLES.items():
        r = Role(code=code, name=name, scope=scope, permissions=[perms[x] for x in sorted(ps)])
        db.add(r)
        roles[code] = r
    plans = {}
    for code, name, model, dep, feats in [
        ("starter", "Starter", "per_vehicle", "hosted", {"max_vehicles": 25, "ocr": False, "whatsapp": False, "advanced_analytics": False}),
        ("growth", "Growth", "per_vehicle", "hosted", {"max_vehicles": 150, "ocr": True, "whatsapp": True, "advanced_analytics": True}),
        ("enterprise", "Enterprise (private cloud)", "annual_license", "private_cloud",
         {"max_vehicles": None, "ocr": True, "whatsapp": True, "advanced_analytics": True, "sso": True}),
    ]:
        p = Plan(code=code, name=name, pricing_model=model, deployment=dep)
        for f, v in feats.items():
            p.entitlements.append(PlanEntitlement(feature=f, enabled=v is not False,
                                                  limit_value=v if isinstance(v, int) and not isinstance(v, bool) else None))
        db.add(p)
        plans[code] = p
    db.flush()
    return roles, plans


def main():
    reset()
    db = SessionLocal()
    today = today_ist()
    roles, plans = seed_platform(db)
    co = Company(name="Sahyadri Roadlines Pvt. Ltd.", code="SRL", gstin="27AAKCS4821M1Z6", pan="AAKCS4821M",
                 state_code="27", address="Gat No. 412, Chakan-Talegaon Road, Chakan, Pune 410501",
                 phone="020-27650000", email="accounts@demo.transportos.in", bank_name="HDFC Bank, Chakan",
                 bank_account="50200012345678", bank_ifsc="HDFC0001234", upi_id="sahyadriroadlines@hdfcbank",
                 plan_id=plans["growth"].id)
    co2 = Company(name="Konkan Freight Carriers", code="KFC", gstin="27AAPFK7731R1Z2", state_code="27",
                  address="Bhiwandi, Thane", plan_id=plans["starter"].id)
    db.add_all([co, co2])
    db.flush()
    pune = Branch(company_id=co.id, name="Pune (Chakan)", code="PUN", city="Pune")
    mum = Branch(company_id=co.id, name="Mumbai (Bhiwandi)", code="MUM", city="Bhiwandi")
    db.add_all([pune, mum])
    db.flush()

    # ---------------- drivers ----------------
    driver_data = [
        ("Ramesh Pawar", "9822011223", "MH1420110012345", 900), ("Suresh Jadhav", "9890122334", "MH1220090054321", 400),
        ("Baban Shinde", "9765433221", "MH1220150067890", 20), ("Iqbal Shaikh", "9881234567", "MH0420120011122", 600),
        ("Gurpreet Singh", "9814567890", "PB1020080033445", 1200), ("Vitthal Kale", "9970011223", "MH1720130055667", 300),
        ("Anil Yadav", "9935512345", "UP3220110077889", -5), ("Santosh More", "9850123456", "MH1220140099001", 750),
        ("Raju Gaikwad", "9922334455", "MH4220160022113", 1500), ("Mahesh Patil", "9763344556", "MH0920100044332", 980),
    ]
    drivers = []
    for i, (n, ph, lic, days) in enumerate(driver_data):
        d = Driver(company_id=co.id, branch_id=pune.id if i % 3 else mum.id, full_name=n, phone=ph, licence_no=lic,
                   licence_expiry=today + timedelta(days=days), emergency_contact_name=f"{n.split()[1]} family",
                   emergency_contact_phone="98" + str(rnd.randint(10000000, 99999999)),
                   joined_on=today - timedelta(days=rnd.randint(200, 2000)), address="Pune district")
        db.add(d)
        drivers.append(d)
    db.flush()

    # ---------------- vehicles ----------------
    vdata = [("MH12RN4521", "HCV", "Open Body", "Tata Signa 3518", 25, "OWNED", 4.0),
             ("MH14HG7788", "HCV", "Container (32 ft SXL)", "Ashok Leyland 3520", 16, "OWNED", 4.2),
             ("MH12TV3390", "HCV", "Open Body", "BharatBenz 2823R", 18, "OWNED", 4.5),
             ("MH04KF1256", "MCV", "Container (20 ft)", "Eicher Pro 3015", 9, "OWNED", 6.5),
             ("MH43BX9012", "HCV", "Trailer (40 ft)", "Tata Signa 4825.TK", 32, "OWNED", 3.2),
             ("MH12SQ6060", "HCV", "Container (32 ft MXL)", "Tata Prima 3530", 20, "OWNED", 4.0),
             ("MH14JL2210", "MCV", "Open Body", "Eicher Pro 2110", 7, "OWNED", 7.0),
             ("MH46AR5003", "HCV", "Open Body", "Ashok Leyland 2820", 16, "ATTACHED", 4.3),
             ("GJ05BV8841", "HCV", "Container (32 ft SXL)", "Tata Signa 2823", 15, "HIRED", 4.4),
             ("MH12PW1144", "LCV", "Closed Body", "Tata Ultra 1918", 5, "OWNED", 8.5),
             ("MH14KT9090", "HCV", "Open Body", "BharatBenz 3523R", 25, "OWNED", 3.8),
             ("MH04LM4477", "HCV", "Container (32 ft SXL)", "Ashok Leyland 3520", 16, "OWNED", 4.1)]
    tr = Transporter(company_id=co.id, name="Shiv Shakti Fleet Owners", phone="9823456789", pan="ABQPS1234K")
    db.add(tr)
    db.flush()
    vehicles = []
    for i, (reg, cat, typ, mm, cap, own, kmpl) in enumerate(vdata):
        v = Vehicle(company_id=co.id, branch_id=pune.id if i % 4 else mum.id, registration_no=reg, category=cat,
                    vehicle_type=typ, make_model=mm, capacity_tonnes=cap, ownership=own,
                    transporter_id=tr.id if own != "OWNED" else None,
                    owner_name="Shiv Shakti Fleet Owners" if own != "OWNED" else "Sahyadri Roadlines Pvt. Ltd.",
                    rc_number=f"RC{reg}", registration_date=today - timedelta(days=rnd.randint(400, 2500)),
                    insurance_expiry=today + timedelta(days=[12, 200, 340, 45, -3, 160, 25, 300, 90, 210, 6, 120][i]),
                    fitness_expiry=today + timedelta(days=[150, 28, 300, 200, 90, 260, 400, 80, 120, 330, 60, 9][i]),
                    permit_expiry=today + timedelta(days=[280, 300, 19, 180, 220, 140, 360, 200, 300, 250, 170, 230][i]),
                    puc_expiry=today + timedelta(days=[40, 70, 100, 2, 130, 55, 85, 30, 160, 20, 110, 75][i]),
                    expected_kmpl=Decimal(str(kmpl)), odometer_km=rnd.randint(80000, 420000))
        db.add(v)
        vehicles.append(v)
    db.flush()
    vehicles[9].availability = "MAINTENANCE"
    for v in vehicles[:8]:
        for k in range(2):
            db.add(VehicleMaintenance(company_id=co.id, vehicle_id=v.id, kind=rnd.choice(["SERVICE", "TYRE", "REPAIR"]),
                                      description=rnd.choice(["Periodic service – oil & filters", "2 rear tyres replaced",
                                                              "Clutch plate replacement", "Brake liner & adjustment"]),
                                      scheduled_date=today - timedelta(days=30 + 60 * k),
                                      completed_date=today - timedelta(days=30 + 60 * k), status="DONE",
                                      cost=Decimal(rnd.choice([8500, 14000, 22000, 36000])), vendor="Chakan Motors"))
    db.add(VehicleMaintenance(company_id=co.id, vehicle_id=vehicles[9].id, kind="REPAIR", status="SCHEDULED",
                              description="Gearbox overhaul", scheduled_date=today + timedelta(days=2),
                              cost=Decimal(48000), vendor="Tata Motors Service, Bhosari"))
    db.add(VehicleMaintenance(company_id=co.id, vehicle_id=vehicles[2].id, kind="SERVICE", status="SCHEDULED",
                              description="60,000 km service", scheduled_date=today + timedelta(days=6), cost=Decimal(12000)))

    # ---------------- customers ----------------
    cdata = [
        ("DAC", "Deccan Auto Components Pvt. Ltd.", "27AADCD4821K1Z3", "27", 45, False, ["LR", "POD"],
         "Plot B-14, MIDC Chakan Phase II, Pune 410501", "Neha Kulkarni", "ap@deccanauto-demo.in", "9823100001"),
        ("SAF", "Sahyadri Agro Foods Ltd.", "27AAECS7712P1Z9", "27", 30, False, ["LR", "POD", "WEIGHBRIDGE"],
         "Gat 88, Narayangaon, Junnar, Pune 410504", "Prakash Deshmukh", "payables@sahyadriagro-demo.in", "9823100002"),
        ("IST", "Indrayani Steel Traders", "27AAGFI3390D1Z4", "27", 30, True, ["LR", "POD"],
         "Shop 21, Bhosari Steel Market, Pune 411026", "Amit Agarwal", "accounts@indrayanisteel-demo.in", "9823100003"),
        ("WPD", "Westline Pharma Distributors", "24AACCW5521F1Z8", "24", 60, False, ["LR", "POD"],
         "B-302, Sola Business Park, Ahmedabad 380060", "Hetal Shah", "finance@westlinepharma-demo.in", "9823100004"),
        ("MPI", "Mula Packaging Industries", "27AAMFM8812Q1Z1", "27", 15, False, ["LR", "POD"],
         "MIDC Ranjangaon, Shirur, Pune 412220", "Sachin Bhosale", "accounts@mulapack-demo.in", "9823100005"),
        ("GCA", "Godavari Cement Agencies", "27AAHFG2201C1Z7", "27", 30, False, ["LR", "POD", "WEIGHBRIDGE"],
         "Station Road, Aurangabad 431001", "Rahul Joshi", "accounts@godavaricement-demo.in", "9823100006"),
    ]
    customers = []
    for code, name, gst, st, terms, rcm, reqs, addr, cn, em, ph in cdata:
        c = Customer(company_id=co.id, code=code, name=name, gstin=gst, state_code=st, payment_terms_days=terms,
                     reverse_charge=rcm, billing_address=addr, contact_name=cn, contact_email=em, accounts_email=em,
                     contact_phone=ph, whatsapp_number="91" + ph, gst_rate=Decimal("12.00"),
                     credit_limit=Decimal(1500000))
        for r in reqs:
            c.billing_requirements.append(CustomerBillingRequirement(doc_type=r))
        db.add(c)
        customers.append(c)
    db.flush()

    # ---------------- users ----------------
    def mk(email, name, role, branch=None, **kw):
        u = User(company_id=kw.pop("company_id", co.id), email=email, full_name=name, role_id=roles[role].id,
                 password_hash=hash_password(PASSWORD), branch_id=branch.id if branch else None, **kw)
        db.add(u)
        return u
    hpw = hash_password(PASSWORD)
    import app.core.security as sec
    sec_hash = sec.hash_password
    sec.hash_password = lambda pw: hpw  # speed up seeding: reuse one bcrypt hash
    globals()["hash_password"] = sec.hash_password
    su = mk("superadmin@transportos.in", "Platform Admin", "super_admin", company_id=None)
    owner = mk("owner@demo.transportos.in", "Vikram Deshpande", "owner")
    bm = mk("branch.mumbai@demo.transportos.in", "Farhan Qureshi", "branch_manager", mum)
    ops = mk("ops@demo.transportos.in", "Sneha Patwardhan", "operations_manager")
    disp = mk("dispatch@demo.transportos.in", "Rohit Kamble", "dispatcher", pune)
    am = mk("accounts.manager@demo.transportos.in", "Meera Iyer", "accounts_manager")
    acct = mk("accountant@demo.transportos.in", "Kiran Sawant", "accountant")
    drv_user = mk("driver@demo.transportos.in", "Ramesh Pawar", "driver", driver_id=drivers[0].id, phone=drivers[0].phone)
    cust_user = mk("customer@demo.transportos.in", "Neha Kulkarni (Deccan Auto)", "customer", customer_id=customers[0].id)
    mk("owner@konkan-demo.in", "Konkan Owner", "owner", company_id=co2.id)
    db.flush()
    for u in (owner, ops, disp, am, acct, drv_user):
        db.refresh(u)
    C_owner, C_ops, C_disp, C_am, C_acct, C_drv = (ctx_for(db, u) for u in (owner, ops, disp, am, acct, drv_user))
    col.ensure_defaults(db, co.id)
    db.add(IntegrationConfig(company_id=co.id, kind="EMAIL", provider="smtp", mode="SANDBOX",
                             sender_identity="Sahyadri Roadlines Accounts <accounts@demo.transportos.in>",
                             settings={"host": "smtp.example.com", "port": 587, "username": "accounts"},
                             secret_ref="TOS_SMTP_PASSWORD"))
    db.add(IntegrationConfig(company_id=co.id, kind="WHATSAPP", provider="meta_cloud", mode="SANDBOX",
                             sender_identity="+91 20 2765 0000", settings={"phone_number_id": "", "app_secret_ref": "TOS_WA_APP_SECRET"},
                             secret_ref="TOS_WA_TOKEN"))
    db.commit()

    # ---------------- lanes & trips ----------------
    lanes = [  # (origin, pickup addr, dest, delivery addr, km, base freight, goods)
        ("Pune", "Deccan Auto, MIDC Chakan", "Mumbai", "Mahindra Vendor Park, Bhiwandi", 165, 24000, "Auto components (crated)"),
        ("Pune", "Narayangaon processing unit", "Navi Mumbai", "APMC Vashi cold store", 175, 26000, "Packaged food products"),
        ("Pune", "Bhosari Steel Market", "Nashik", "Satpur MIDC, Nashik", 215, 28500, "MS coils & angles"),
        ("Pune", "Chakan warehouse", "Ahmedabad", "Changodar Industrial Estate", 660, 72000, "Pharma cartons"),
        ("Pune", "MIDC Ranjangaon", "Mumbai", "Taloja MIDC", 190, 21000, "Corrugated boxes"),
        ("Aurangabad", "Waluj MIDC", "Pune", "Hadapsar, Pune", 235, 30000, "Cement bags (OPC 53)"),
        ("Mumbai", "JNPT CFS, Uran", "Pune", "Chakan MIDC", 140, 19500, "Imported machinery (container)"),
        ("Pune", "Chakan MIDC", "Kolhapur", "Shiroli MIDC", 235, 27000, "Auto components"),
    ]
    lane_for_customer = {0: [0, 7], 1: [1], 2: [2], 3: [3], 4: [4], 5: [5]}

    state = {"vi": 0, "di": 0}

    def next_vd():
        # pick free vehicle/driver in round-robin
        for _ in range(30):
            v = vehicles[state["vi"] % 11 if state["vi"] % 11 != 9 else 10]
            d = drivers[state["di"] % len(drivers)]
            state["vi"] += 1
            state["di"] += 1
            if v.availability == "AVAILABLE" and d.status == "AVAILABLE" and d.licence_expiry >= today:
                return v, d
        raise RuntimeError("no free resources")

    def make_order(ci, lane_idx, day, status="CONFIRMED", trucks=1):
        L = lanes[lane_idx]
        c = customers[ci]
        weight = Decimal(rnd.choice([8000, 12000, 15000, 18000, 21000]))
        freight = Decimal(int(L[5] * rnd.uniform(0.92, 1.12) / 100) * 100)
        from app.core.numbering import next_number
        o = Order(company_id=co.id, branch_id=pune.id if L[0] != "Mumbai" else mum.id,
                  order_no=next_number(db, co.id, "ORDER", day), customer_id=c.id,
                  customer_ref=f"PO/{day:%y%m}/{rnd.randint(1000, 9999)}", consignor_name=c.name,
                  consignee_name=L[3].split(",")[0], pickup_address=L[1], pickup_city=L[0], delivery_address=L[3],
                  delivery_city=L[2], distance_km=L[4], goods_description=L[6], packages=rnd.randint(20, 400),
                  weight_kg=weight, rate_type="FIXED", rate=freight * trucks, freight_amount=freight * trucks,
                  expected_pickup=day, expected_delivery=day + timedelta(days=max(1, L[4] // 350 + 1)), status=status)
        db.add(o)
        db.flush()
        o.created_at = dt(day - timedelta(days=1), 15)
        return o, freight

    def make_trip(o, freight, day, v, d):
        from app.core.numbering import next_number
        t = Trip(company_id=co.id, branch_id=o.branch_id, trip_no=next_number(db, co.id, "TRIP", day), order_id=o.id,
                 customer_id=o.customer_id, vehicle_id=v.id, driver_id=d.id, origin=o.pickup_city,
                 destination=o.delivery_city, planned_distance_km=o.distance_km, planned_start=dt(day, 7),
                 freight_amount=freight, vehicle_hire_cost=Decimal(int(freight * Decimal("0.7"))) if v.ownership == "HIRED" else 0,
                 route_description="Via NH48 / Mumbai–Pune Expressway" if "Mumbai" in (o.pickup_city + o.delivery_city) else None)
        t.planned_hours = tripsvc.estimate_hours(t.planned_distance_km)
        db.add(t)
        db.flush()
        t.stops.append(TripStop(sequence=1, kind="PICKUP", name=o.pickup_address))
        t.stops.append(TripStop(sequence=2, kind="DROP", name=o.delivery_address))
        tripsvc.add_event(db, t, C_disp, "STATUS", None, "PLANNED", "Trip created", at=dt(day - timedelta(days=1), 16))
        db.flush()
        db.refresh(t)
        tripsvc.transition(db, t, "VEHICLE_ASSIGNED", C_disp, at=dt(day - timedelta(days=1), 17))
        return t

    def run_trip(t, day, v, *, until="COMPLETED", pod_decision="APPROVED", delay=False, fuel_bad=False):
        odo = v.odometer_km + rnd.randint(5, 40)
        tripsvc.dispatch(db, t, C_disp, odo, Decimal(rnd.choice([12000, 15000, 18000])), f"SL{rnd.randint(10000, 99999)}",
                         Decimal(rnd.choice([3000, 4000, 5000])), None, at=dt(day, 8, rnd.randint(0, 59)))
        generate_lr(db, C_disp, t)
        db.flush()
        km = t.planned_distance_km + rnd.randint(-5, 25)
        litres = Decimal(round(km / float(v.expected_kmpl) * (1.32 if fuel_bad else rnd.uniform(0.95, 1.07)), 1))
        rate = Decimal(str(round(rnd.uniform(89.5, 93.8), 2)))
        expenses = [("DIESEL", (litres * rate).quantize(Decimal("1")), "FUEL_CARD", "HP Petrol Pump, Talegaon"),
                    ("TOLL", Decimal(int(km * 4.2 / 10) * 10), "FASTAG", "NHAI FASTag"),
                    ("DRIVER_ALLOWANCE", Decimal(max(800, km // 200 * 600)), "ADVANCE", None),
                    ("LOADING", Decimal(rnd.choice([500, 800, 1200])), "CASH", "Hamali union")]
        if rnd.random() < 0.3:
            expenses.append(("PARKING", Decimal(200), "CASH", "Truck terminal"))
        if until in ("DISPATCHED", "IN_TRANSIT"):
            expenses = expenses[:2]
        for cat, amt, mode, vendor in expenses:
            e = Expense(company_id=co.id, trip_id=t.id, vehicle_id=v.id, driver_id=t.driver_id, category=cat, amount=amt,
                        expense_date=day, vendor=vendor, payment_mode=mode, submitted_by=drv_user.id,
                        reference_no=f"{cat[:3]}{rnd.randint(100000, 999999)}", status="APPROVED" if until not in ("DISPATCHED", "IN_TRANSIT") else "PENDING",
                        approved_by=ops.id if until not in ("DISPATCHED", "IN_TRANSIT") else None)
            db.add(e)
            db.flush()
            if cat == "DIESEL":
                db.add(FuelRecord(company_id=co.id, expense_id=e.id, vehicle_id=v.id, trip_id=t.id, litres=litres,
                                  rate_per_litre=rate, odometer_km=odo, station=vendor))
        if until == "DISPATCHED":
            return
        tripsvc.transition(db, t, "IN_TRANSIT", C_disp, at=dt(day, 9))
        if delay:
            t.expected_arrival = datetime.now(timezone.utc) - timedelta(hours=3)
            tripsvc.add_event(db, t, C_disp, "DELAY", reason="Traffic jam at Khandala ghat", delay=180, at=dt(day, 13))
            tripsvc.refresh_delay(t)
        if until == "IN_TRANSIT":
            return
        arr = t.dispatched_at + timedelta(hours=float(t.planned_hours or 6) + rnd.uniform(-0.5, 2.5))
        t.odometer_end = odo + km
        v.odometer_km = t.odometer_end
        if fuel_bad or until in ("POD_SUBMITTED", "POD_REJECTED", "ARRIVED"):
            pass
        tripsvc.transition(db, t, "ARRIVED", C_disp, at=arr)
        if until == "ARRIVED":
            return
        # weighbridge slip where required
        cust = db.get(Customer, t.customer_id)
        if "WEIGHBRIDGE" in [r.doc_type for r in cust.billing_requirements]:
            w = create_document(db, C_disp, doc_type="WEIGHBRIDGE", title=f"Weighbridge slip – {t.trip_no}",
                                data=png([f"WEIGHBRIDGE SLIP No WB{rnd.randint(1000, 9999)}", f"Vehicle {v.registration_no}",
                                          f"Gross Wt: {int(t.loaded_weight_kg) + 11000} kg", "Tare Wt: 11000 kg",
                                          f"Net Wt: {int(t.loaded_weight_kg)} kg", f"Date {day:%d/%m/%Y}"]),
                                filename="weighbridge.png", run_ocr=False, trip_id=t.id)
            w.status = "VERIFIED"
            w.verified_by = ops.id
        db.flush()
        photos = [UploadFile(io.BytesIO(jpeg_photo(f"Delivered {t.trip_no}")), filename="pod1.jpg")]
        sig = UploadFile(io.BytesIO(png(["Received in good condition", "Sd/-"], (400, 160))), filename="sign.png")
        shortage = 2 if pod_decision == "REJECTED" else 0
        pod = asyncio.run(submit_pod_core(db, C_drv, t, receiver_name=rnd.choice(["S. Kulkarni", "R. Patil", "Store Incharge", "M. Shaikh"]),
                                          receiver_phone="98" + str(rnd.randint(10000000, 99999999)), receiver_designation="Stores",
                                          delivered_at=arr + timedelta(hours=1), delivered_packages=None, shortage_qty=shortage,
                                          damage_qty=0, damage_notes="2 cartons short" if shortage else None, lat=18.75, lng=73.85,
                                          accuracy=25, offline=False, client_ref=str(uuid.uuid4()), photos=photos, signature=sig))
        db.flush()
        if until == "POD_SUBMITTED":
            return
        if pod_decision == "REJECTED":
            review_pod(pod.id, PodReviewIn(decision="RESUBMISSION_REQUIRED", notes="Receiver stamp not visible; retake photo of signed LR"), C_ops, db)
            return
        review_pod(pod.id, PodReviewIn(decision="APPROVED"), C_ops, db)
        t.completed_at = arr + timedelta(days=1)

    # historical, completed trips over ~150 days
    completed = []  # (trip, customer_idx, day)
    plan = []
    for back in range(150, 9, -1):
        if rnd.random() < 0.33:
            ci = rnd.choices(range(6), weights=[5, 3, 3, 2, 2, 2])[0]
            plan.append((ci, today - timedelta(days=back)))
    for i, (ci, day) in enumerate(plan):
        o, fr = make_order(ci, rnd.choice(lane_for_customer[ci]), day)
        v, d = next_vd()
        t = make_trip(o, fr, day, v, d)
        run_trip(t, day, v, fuel_bad=(i in (7, 23)))
        completed.append((t, ci, day))
        db.commit()
    print(f"completed trips: {len(completed)}")

    # ---------------- invoices for completed trips ----------------
    by_cust = {}
    for t, ci, day in completed:
        by_cust.setdefault(ci, []).append((t, day))
    invoices = []
    for ci, lst in by_cust.items():
        lst.sort(key=lambda x: x[1])
        batch = []
        for t, day in lst:
            batch.append((t, day))
            if len(batch) >= rnd.choice([1, 2, 3]) or (t, day) == lst[-1]:
                inv_date = batch[-1][1] + timedelta(days=rnd.randint(2, 5))
                if inv_date > today - timedelta(days=3):
                    batch = []
                    continue  # leave the newest trips un-invoiced (shows "uninvoiced trips")
                inv = invsvc.create_invoice(db, C_acct, customers[ci].id, [x[0].id for x in batch], inv_date)
                invsvc.move_workflow(db, C_acct, inv, "SUBMITTED", mode=rnd.choice(["EMAIL", "COURIER", "PORTAL"]))
                inv.submitted_at = dt(inv_date + timedelta(days=1), 11)
                if rnd.random() < 0.7:
                    invsvc.move_workflow(db, C_acct, inv, "ACKNOWLEDGED", by_name=customers[ci].contact_name)
                    inv.acknowledged_at = dt(inv_date + timedelta(days=3), 12)
                if rnd.random() < 0.5 and inv.workflow_status == "ACKNOWLEDGED":
                    invsvc.move_workflow(db, C_acct, inv, "APPROVED")
                    inv.approved_at = dt(inv_date + timedelta(days=8), 12)
                invoices.append(inv)
                db.commit()
                batch = []
    print(f"invoices: {len(invoices)}")

    # ---------------- payments (historical behaviour per customer) ----------------
    lag = {0: 12, 1: 3, 2: 25, 3: 35, 4: -2, 5: 8}  # typical days after due date
    ik = 0
    for inv in sorted(invoices, key=lambda i: i.invoice_date):
        ci = next(i for i, c in enumerate(customers) if c.id == inv.customer_id)
        pay_day = inv.due_date + timedelta(days=lag[ci] + rnd.randint(-4, 6))
        if pay_day >= today - timedelta(days=2):
            continue  # not yet paid
        ik += 1
        partial = rnd.random() < 0.15
        amt = (inv.balance_due * Decimal("0.6")).quantize(Decimal("1")) if partial else inv.balance_due
        tds = Decimal(0)
        if ci == 0 and not partial:  # Deccan Auto deducts 1% TDS u/s 194C
            tds = (inv.subtotal * Decimal("0.01")).quantize(Decimal("1"))
            ded = InvoiceDeduction(company_id=co.id, invoice_id=inv.id, kind="TDS", amount=tds, reason="TDS u/s 194C @1%",
                                   status="APPROVED", approved_by=am.id)
            db.add(ded)
            db.flush()
            amt = inv.balance_due - tds
        p, _ = pay.record_payment(db, C_acct, customer_id=inv.customer_id, amount=amt, payment_date=pay_day,
                                  method=rnd.choice(["NEFT", "RTGS", "IMPS"]), reference_no=f"UTR{rnd.randint(10**11, 10**12)}",
                                  idempotency_key=f"seed-{ik}")
        pay.allocate(db, C_acct, p, [(inv.id, amt)])
        pay.verify(db, C_am, p)
        if inv.status == "PAID":
            inv.paid_at = dt(pay_day, 15)
        db.commit()

    # ---------------- collections situations ----------------
    open_invs = [i for i in invoices if i.balance_due > 0]
    for i in open_invs:
        invsvc.refresh_status(db, i)
    # a dispute on an overdue Sahyadri Agro invoice
    agro = [i for i in open_invs if i.customer_id == customers[1].id]
    if agro:
        col.record_response(db, agro[0], "DISPUTED", channel="EMAIL", name="Prakash Deshmukh", amount=Decimal(2600),
                            message="2 cartons short on delivery per GRN; please issue credit note before we release payment.")
    # a promise from Indrayani Steel
    ist = [i for i in open_invs if i.customer_id == customers[2].id]
    if ist:
        col.record_response(db, ist[0], "PAYMENT_PROMISED", channel="PHONE", name="Amit Agarwal",
                            promised_date=today + timedelta(days=4), message="Cheque will be deposited after month-end collections.",
                            ctx=C_am)
    if len(ist) > 1:
        # an earlier promise that was broken
        pp = PaymentPromise(company_id=co.id, invoice_id=ist[1].id, promised_date=today - timedelta(days=6), status="OPEN",
                            promised_amount=ist[1].balance_due)
        db.add(pp)
    # a customer claim (not verified) from Westline
    wp = [i for i in open_invs if i.customer_id == customers[3].id]
    if wp:
        col.record_response(db, wp[-1], "PAYMENT_COMPLETED", name="Hetal Shah", amount=wp[-1].balance_due,
                            reference=f"UTR{rnd.randint(10**11, 10**12)}", message="Paid via RTGS yesterday.")
    db.commit()

    # ---------------- current operations ----------------
    # active trips
    for k, (ci, until, delay) in enumerate([(0, "IN_TRANSIT", False), (3, "IN_TRANSIT", True), (4, "DISPATCHED", False),
                                            (1, "IN_TRANSIT", False)]):
        day = today - timedelta(days=1 if k != 1 else 2)
        o, fr = make_order(ci, lane_for_customer[ci][0], day)
        v, d = next_vd()
        if k == 0:
            d = drivers[0] if drivers[0].status == "AVAILABLE" else d
        t = make_trip(o, fr, day, v, d)
        run_trip(t, day, v, until=until, delay=delay)
        db.commit()
    # delivered, POD awaiting verification (blocks invoicing)
    for ci in (0, 5, 2):
        day = today - timedelta(days=rnd.randint(3, 6))
        o, fr = make_order(ci, lane_for_customer[ci][0], day)
        v, d = next_vd()
        t = make_trip(o, fr, day, v, d)
        run_trip(t, day, v, until="POD_SUBMITTED")
        db.commit()
    # POD sent back for resubmission
    day = today - timedelta(days=5)
    o, fr = make_order(1, 1, day)
    v, d = next_vd()
    t = make_trip(o, fr, day, v, d)
    run_trip(t, day, v, until="POD_REJECTED", pod_decision="REJECTED")
    db.commit()
    # an invoice created while POD still pending -> Documentation Pending
    pending_trip = db.scalars(select(Trip).where(Trip.company_id == co.id, Trip.status == "DELIVERED")).first()
    if pending_trip:
        invsvc.create_invoice(db, C_acct, pending_trip.customer_id, [pending_trip.id], today - timedelta(days=1))
    # planned trips for tomorrow (vehicle assigned) + open orders
    for ci in (0, 4):
        day = today + timedelta(days=1)
        o, fr = make_order(ci, lane_for_customer[ci][0], day)
        v, d = next_vd()
        make_trip(o, fr, day, v, d)
    make_order(5, 5, today + timedelta(days=2), status="CONFIRMED")
    make_order(3, 3, today + timedelta(days=3), status="DRAFT")
    db.commit()

    # a pending-verification manual payment (maker-checker demo)
    target = next((i for i in open_invs if i.customer_id == customers[4].id and i.balance_due > 0), None)
    if target:
        p, _ = pay.record_payment(db, C_acct, customer_id=target.customer_id, amount=target.balance_due,
                                  payment_date=today - timedelta(days=1), method="UPI", reference_no=f"UPI{rnd.randint(10**11, 10**12)}",
                                  idempotency_key="seed-pending-1", notes="Customer shared UPI screenshot on WhatsApp")
        pay.allocate(db, C_acct, p, [(target.id, target.balance_due)])
    db.commit()

    # bank statement with lines to reconcile
    lines = ["Date,Description,Reference,Credit"]
    opens = [i for i in invoices if i.balance_due > 0 and i.status not in ("DISPUTED",)]
    pick = opens[:3]
    for i in pick[:1]:
        lines.append(f"{(today - timedelta(days=1)):%d/%m/%Y},NEFT-{i.customer.name.split()[0].upper()} - {i.invoice_no},"
                     f"N{rnd.randint(10**9, 10**10)},{i.balance_due}")
    if len(pick) > 1:
        i = pick[1]
        lines.append(f"{(today - timedelta(days=1)):%d/%m/%Y},RTGS {i.customer.name.upper()[:24]},R{rnd.randint(10**9, 10**10)},{i.balance_due}")
    lines.append(f"{(today - timedelta(days=2)):%d/%m/%Y},IMPS-UNKNOWN REMITTER,I{rnd.randint(10**9, 10**10)},18500.00")
    lines.append(f"{(today - timedelta(days=2)):%d/%m/%Y},INTEREST CREDIT,,412.00")
    csv_bytes = ("\n".join(lines) + "\n").encode()
    open("sample_bank_statement.csv", "wb").write(csv_bytes)
    pay.import_statement(db, C_acct, "HDFC-statement-demo.csv", csv_bytes)
    db.commit()

    # a few OCR'd receipts on active trip expenses (tesseract runs for real)
    active = db.scalars(select(Trip).where(Trip.company_id == co.id, Trip.status == "IN_TRANSIT")).all()
    for t in active[:2]:
        img = png(["HINDUSTAN PETROLEUM", "Shree Sai Fuels, Talegaon Dabhade", "GSTIN 27ABCPS1234F1Z5",
                   f"Bill No: HP{rnd.randint(10000, 99999)}  Date {today:%d/%m/%Y}", f"Vehicle No: {t.vehicle.registration_no}",
                   "Product: HSD (Diesel)", "Qty: 152.40 Ltr  Rate: 91.85", "Amount Rs. 13,998.00"], (1100, 520), font_size=30)
        e = Expense(company_id=co.id, trip_id=t.id, vehicle_id=t.vehicle_id, driver_id=t.driver_id, category="DIESEL",
                    amount=Decimal("13998.00"), expense_date=today, vendor="Shree Sai Fuels", payment_mode="CASH",
                    submitted_by=drv_user.id)
        db.add(e)
        db.flush()
        db.add(FuelRecord(company_id=co.id, expense_id=e.id, vehicle_id=t.vehicle_id, trip_id=t.id,
                          litres=Decimal("152.40"), rate_per_litre=Decimal("91.85")))
        d = create_document(db, C_drv, doc_type="FUEL_RECEIPT", title="Diesel bill", data=img, filename="diesel.png",
                            source="DRIVER_APP", trip_id=t.id, expense_id=e.id)
        e.receipt_document_id = d.id
    db.commit()

    # reminder engine for today (sandbox channels)
    s = col.run_engine(db, co.id, today)
    db.commit()
    print("reminder engine:", s)
    sec.hash_password = sec_hash
    print("\nDemo users (password for all: %s)" % PASSWORD)
    for u in db.scalars(select(User).order_by(User.email)):
        print(f"  {u.email:45s} {u.role.name}")
    db.close()


if __name__ == "__main__":
    main()
