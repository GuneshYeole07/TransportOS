# TransportOS

Transport operations and paper-to-payment platform for Indian FTL road freight operators.

**Core flow (all connected):** Transport Order → Vehicle Assignment → Dispatch (auto LR with QR) → Trip Execution → Digital Documents → Driver POD (mobile, offline-capable) → POD verification → Invoice readiness → GST invoice → Customer acknowledgement/approval → Automated reminders → Bank reconciliation → Paid.

---

## Quick start (local, without Docker)

Needs: Python 3.12+, Node 20+, PostgreSQL 16 + PostGIS 3, Redis, Tesseract OCR.

```bash
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # then set TOS_SECRET_KEY
createdb transportos && psql -d transportos -c "CREATE EXTENSION postgis"
alembic upgrade head
python -m app.seed              # wipes & loads fictional demo data
uvicorn app.main:app --port 8000
```

```bash
cd frontend
npm ci
npm run build && npm start      # http://localhost:3000  (dev: npm run dev)
```

Background jobs (daily reminder engine 10:00 IST, expiry scan, delay scan):

```bash
cd backend && celery -A app.workers.celery_app worker -l info
```

```bash
cd backend && celery -A app.workers.celery_app beat -l info
```

The reminder engine can also be run on demand from **Payment Recovery → Run reminder engine** (with an "as of" date to preview future schedule behaviour).

## Quick start (Docker)

```bash
docker compose up --build
```

```bash
docker compose exec api python -m app.seed
```

## Deploy to a server

Step-by-step guide for a free, always-on Oracle Cloud server (works on ARM and x86), with optional HTTPS via Cloudflare Tunnel: [deploy/oracle/README.md](deploy/oracle/README.md).

## Demo accounts (password `Demo@12345`)

| Email | Role |
|---|---|
| owner@demo.transportos.in | Company Owner |
| ops@demo.transportos.in | Operations Manager |
| dispatch@demo.transportos.in | Dispatcher |
| accounts.manager@demo.transportos.in | Accounts Manager |
| accountant@demo.transportos.in | Accountant |
| branch.mumbai@demo.transportos.in | Branch Manager (Mumbai-scoped) |
| driver@demo.transportos.in | Driver → mobile app at `/driver` |
| customer@demo.transportos.in | Customer → portal at `/portal` |
| superadmin@transportos.in | Super Administrator (company switcher) |
| owner@konkan-demo.in | Owner of a second tenant (isolation check) |

All companies, people, GSTINs and phone numbers are fictional.

## Tests

```bash
cd backend && .venv/bin/python -m pytest -q
```

15 tests against a real PostgreSQL database (`transportos_test`): RBAC, tenant isolation, CSRF, upload content sniffing, append-only audit log, the full paper-to-payment flow, dispute-held reminders, policy-driven rescheduling, GST (CGST/SGST, IGST, RCM), double-billing prevention, partial payments and over-allocation, reversal, bank import + reconciliation, vehicle double-booking, driver scoping.

A browser end-to-end run (Playwright) was also done: driver POD on a 360 px phone → ops approval → invoice → payment → verification by a second user → Paid.

---

## Architecture decisions

| Decision | Why |
|---|---|
| **Modular monolith** (FastAPI): `modules/` (HTTP) → `services/` (business rules) → `models/` | One deployable, clean seams. `services/collections.py`, `payments.py`, `documents.py` can become services later without touching the UI. |
| **Next.js frontend proxies `/api/v1` to FastAPI** | Same-origin httpOnly session cookie, no CORS, no secrets in browser code. Native apps can use `Authorization: Bearer`. |
| **Server-side sessions behind JWT** (`user_sessions`) | Logout/deactivation revokes immediately. |
| **CSRF**: cookie-authenticated writes must send `X-Requested-With: TransportOS` | Plus `SameSite=Lax`. |
| **RBAC in the database** (roles ↔ permissions), enforced by `require()` on every endpoint | Menus are hidden for convenience only. Custom per-company roles supported. Branch managers get branch-scoped queries; drivers/customers get self-scoped endpoints. |
| **Tenant isolation**: every tenant table has `company_id`; all reads go through `scoped()`/`tenant_get()` | Cross-tenant IDs return 404. Next step for defence-in-depth: Postgres row-level security. |
| **Invoice `workflow_status` vs `status`** | Workflow (Draft → … → Approved) is set by people/readiness; displayed status overlays payment facts (Paid, Partially paid, Overdue, Disputed) and is always recomputed, never typed in. |
| **Only verified money counts** | Allocations from `PENDING` payments don't reduce balances. Manual entries need a second user (maker–checker); bank-statement matches are verified by source. Customer "I paid" claims only pause reminders 3 days and notify accounts. |
| **Append-only finance** | `audit_logs` and `payment_allocations` have DB triggers that reject UPDATE/DELETE. Corrections are reversal rows. |
| **Idempotency** | `POST /payments` requires `Idempotency-Key`; bank lines and statement files are hashed; offline POD uploads carry `client_ref`. |
| **Reminder engine** | Policy rules = offset days from due date. Dedupe key (invoice, rule, due date). Guards: paid/cancelled stop; disputes → `HELD_FOR_REVIEW`; open promise pauses overdue stages; once-per-day contact; Sunday skip; late planning sends only the latest missed stage. Saving a policy reschedules all open invoices. |
| **Channels are adapters; sandbox by default** | Sandbox records the message as `SANDBOX_RECORDED (not delivered)`. Live SMTP and Meta WhatsApp adapters exist; secrets are env-var references, never stored in the DB. WhatsApp delivery receipts need a signed webhook (HMAC verified). |
| **OCR = suggestions** | Tesseract (local) + extraction rules; values only touch an expense after a person approves them. |
| **Documents** | Versioned, SHA-256 fingerprinted (duplicate detection), file type checked from bytes, served through short-lived HMAC-signed URLs (S3 presigned URLs when `TOS_STORAGE_BACKEND=s3`). Each LR/invoice PDF has a QR → `/verify/<token>`. |
| **Gap-free numbering** per company and Indian financial year (row-locked) | GST requires sequential invoice numbers. |
| **Profitability is "contribution"** | Revenue − approved trip expenses − hire cost − maintenance allocation (180-day cost/km). Accrued revenue, cash collected and contribution are shown separately; it is not accounting profit. |
| **Commercial layer** | `plans` + `plan_entitlements` (features & limits as data). Vehicle limit enforced; `deployment` = hosted / private_cloud / self_hosted. |
| **Driver app = mobile web, not Expo (yet)** | Works on any Android/iPhone browser now (Tailwind v3, old-browser targets, downscaled photos, IndexedDB offline queue, touch signature pad, geolocation when permitted). A React Native app can call the same `/driver/*` API. |
| **PostGIS** | Geography points on orders, stops, events, PODs and vehicle last location. No GPS feed is connected and positions are never simulated. |

## Status: real vs not yet built

**Working end to end:** everything in the flow above, plus fleet & compliance expiries, maintenance, drivers & advance settlement, expenses with approval and fuel anomaly detection, document engine, POD workflow, GST invoicing & PDFs, disputes, deductions (TDS etc.), promises, customer portal and public pay/verify links, bank CSV import with match suggestions, receivables aging, customer behaviour, cash-flow outlook, profitability by trip/vehicle/driver/customer/route, rule-based NL analytics and exception summary, notifications, audit trail, integrations screen.

**Not done / honest gaps:**
- Live delivery for WhatsApp/email only works once real credentials are configured; SMS provider adapter and GPS/telematics are interfaces only.
- Natural-language analytics uses deterministic intent rules; the LLM adapter is a hook, not implemented.
- Bank feeds are CSV import only (no Account Aggregator/bank API).
- E-way bill, e-invoice (IRN), GSTR exports, and credit notes are not built.
- No React Native app; no password reset/2FA/SSO; WebSockets not used (notifications poll every 60 s).
- Postgres row-level security, encryption-at-rest config, backups, monitoring/alerting and a security review must be done before production. **This is not production-ready until deployed, security-tested and operationally validated.**
