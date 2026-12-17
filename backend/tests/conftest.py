import os
os.environ["TOS_DATABASE_URL"] = os.environ.get(
    "TOS_TEST_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/transportos_test")
os.environ["TOS_RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["TOS_LOGIN_RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["TOS_STORAGE_DIR"] = "/tmp/tos-test-storage"

import io
import subprocess
import sys
from datetime import date, timedelta
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

PW = "Test@123456"


@pytest.fixture(scope="session")
def engine():
    from app.core.db import engine
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, cwd=os.path.dirname(os.path.dirname(__file__)),
                   env=os.environ.copy(), capture_output=True)
    return engine


@pytest.fixture(scope="session")
def world(engine):
    """Two tenants with users for every role, a customer, vehicles and drivers."""
    from app.core.db import SessionLocal
    from app.core.security import hash_password
    from app.models import Company, Branch, User, Customer, CustomerBillingRequirement, Vehicle, Driver
    from app.seed import seed_platform
    from app.services.collections import ensure_defaults
    db = SessionLocal()
    roles, plans = seed_platform(db)
    a = Company(name="Alpha Logistics", code="ALP", state_code="27", gstin="27AAACA1111A1Z1", plan_id=plans["growth"].id,
                bank_name="Test Bank", bank_account="123", bank_ifsc="TEST0000001")
    b = Company(name="Beta Carriers", code="BET", state_code="27", plan_id=plans["starter"].id)
    db.add_all([a, b])
    db.flush()
    br = Branch(company_id=a.id, name="Pune", code="PUN")
    db.add(br)
    cust = Customer(company_id=a.id, code="C1", name="Acme Industries", state_code="27", payment_terms_days=30,
                    contact_email="ap@acme.test", whatsapp_number="919800000001", contact_phone="9800000001")
    cust.billing_requirements += [CustomerBillingRequirement(doc_type="LR"), CustomerBillingRequirement(doc_type="POD")]
    gcust = Customer(company_id=a.id, code="C2", name="Gujarat Pharma", state_code="24", payment_terms_days=30)
    rcust = Customer(company_id=a.id, code="C3", name="RCM Steel", state_code="27", reverse_charge=True)
    db.add_all([cust, gcust, rcust])
    vs = [Vehicle(company_id=a.id, registration_no=f"MH12AB{1000 + i}", capacity_tonnes=20, odometer_km=1000,
                  expected_kmpl=Decimal("4")) for i in range(6)]
    ds = [Driver(company_id=a.id, full_name=f"Driver {i}", phone=f"98000000{10 + i}", licence_no=f"MH12LIC{1000 + i}",
                 licence_expiry=date.today() + timedelta(days=400)) for i in range(6)]
    db.add_all(vs + ds)
    db.flush()
    hp = hash_password(PW)
    users = {}
    for code in ["owner", "operations_manager", "dispatcher", "accounts_manager", "accountant", "driver", "customer"]:
        u = User(company_id=a.id, email=f"{code}@alpha.test", full_name=code.title(), role_id=roles[code].id,
                 password_hash=hp, driver_id=ds[0].id if code == "driver" else None,
                 customer_id=cust.id if code == "customer" else None)
        db.add(u)
        users[code] = u
    db.add(User(company_id=b.id, email="owner@beta.test", full_name="Beta Owner", role_id=roles["owner"].id, password_hash=hp))
    ensure_defaults(db, a.id)
    ensure_defaults(db, b.id)
    db.commit()
    w = {"company": a.id, "customer": str(cust.id), "gcustomer": str(gcust.id), "rcustomer": str(rcust.id),
         "vehicles": [str(v.id) for v in vs], "drivers": [str(d.id) for d in ds], "pool": 0}
    db.close()
    return w


class Api:
    def __init__(self, client, email):
        r = client.post("/api/v1/auth/login", json={"email": email, "password": PW})
        assert r.status_code == 200, r.text
        self.c, self.h = client, {"Authorization": f"Bearer {r.json()['token']}"}

    def __getattr__(self, m):
        def call(path, expect=None, **kw):
            hdr = {**self.h, **kw.pop("headers", {})}
            r = getattr(self.c, m)(f"/api/v1{path}", headers=hdr, **kw)
            if expect is not None:
                assert r.status_code == expect, f"{m.upper()} {path} -> {r.status_code}: {r.text}"
            return r
        return call


@pytest.fixture(scope="session")
def client(world):
    from app.main import app
    return TestClient(app)


@pytest.fixture(scope="session")
def as_(client):
    cache = {}

    def get(role):
        email = "owner@beta.test" if role == "beta_owner" else f"{role}@alpha.test"
        if email not in cache:
            cache[email] = Api(client, email)
        return cache[email]
    return get


def jpg():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), "gray").save(buf, "JPEG")
    return buf.getvalue()


@pytest.fixture
def delivered_trip(as_, world):
    """Runs order → trip → dispatch → driver POD submit, returns ids. Each call uses a fresh vehicle/driver."""
    def make(customer_key="customer", freight=30000, approve_pod=False):
        i = world["pool"] % 6
        world["pool"] += 1
        disp, ops = as_("dispatcher"), as_("operations_manager")
        o = disp.post("/orders", expect=201, json={
            "customer_id": world[customer_key], "pickup_address": "MIDC Chakan", "pickup_city": "Pune",
            "delivery_address": "Bhiwandi", "delivery_city": "Mumbai", "goods_description": "Auto parts",
            "weight_kg": "15000", "rate": str(freight), "distance_km": 160, "status": "CONFIRMED"}).json()
        t = disp.post("/trips", expect=201, json={"order_id": o["id"], "vehicle_id": world["vehicles"][i],
                                                    "driver_id": world["drivers"][i]}).json()
        assert t["status"] == "VEHICLE_ASSIGNED"
        t = disp.post(f"/trips/{t['id']}/dispatch", expect=200, json={"odometer_start": 2000 + world["pool"] * 500}).json()
        assert t["status"] == "DISPATCHED" and t["lr_number"]
        files = [("photos", ("p.jpg", jpg(), "image/jpeg"))]
        disp.post(f"/trips/{t['id']}/pod", expect=201, files=files,
                  data={"receiver_name": "Store Keeper", "client_ref": f"ref-{t['id']}"})
        t = disp.get(f"/trips/{t['id']}", expect=200).json()
        assert t["status"] == "DELIVERED" and t["pod_status"] == "SUBMITTED"
        if approve_pod:
            pod = [p for p in ops.get("/pods", expect=200).json() if p["trip_id"] == t["id"]][0]
            ops.post(f"/pods/{pod['id']}/review", expect=200, json={"decision": "APPROVED"})
        return t
    return make
