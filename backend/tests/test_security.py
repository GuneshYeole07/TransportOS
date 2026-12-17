from sqlalchemy import text
import pytest


def test_rbac_enforced_server_side(as_):
    as_("dispatcher").get("/invoices", expect=403)
    as_("driver").get("/trips", expect=403)
    as_("customer").get("/customers", expect=403)
    as_("accountant").post("/reminder-policies", expect=403, json={"name": "x", "rules": []})
    as_("accountant").get("/invoices", expect=200)


def test_tenant_isolation(as_, world):
    cid = world["customer"]
    as_("beta_owner").get(f"/customers/{cid}", expect=404)
    assert all(c["id"] != cid for c in as_("beta_owner").get("/customers", expect=200).json())


def test_cookie_requests_need_csrf_header(client, world):
    r = client.post("/api/v1/auth/login", json={"email": "owner@alpha.test", "password": "Test@123456"})
    assert r.status_code == 200
    r2 = client.post("/api/v1/collections/run", json={})
    assert r2.status_code == 403
    r3 = client.post("/api/v1/collections/run", json={}, headers={"X-Requested-With": "TransportOS"})
    assert r3.status_code == 200
    client.cookies.clear()


def test_bad_login(client):
    assert client.post("/api/v1/auth/login", json={"email": "owner@alpha.test", "password": "wrong"}).status_code == 401


def test_upload_rejects_disguised_files(as_):
    r = as_("dispatcher").post("/documents", files={"file": ("evil.jpg", b"<script>alert(1)</script>", "image/jpeg")},
                               data={"doc_type": "OTHER"})
    assert r.status_code == 422


def test_audit_log_is_append_only(engine):
    with pytest.raises(Exception):
        with engine.begin() as c:
            c.execute(text("UPDATE audit_logs SET action='tampered'"))
