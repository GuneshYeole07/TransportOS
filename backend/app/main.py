import logging
import time
import uuid
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from app.core.config import get_settings
from app.core.ratelimit import RateLimitMiddleware
from app.modules import auth, master, ops, documents, finance, insights, admin, channels_ext

logging.basicConfig(level=logging.INFO, format='{"t":"%(asctime)s","lvl":"%(levelname)s","log":"%(name)s","msg":"%(message)s"}')
log = logging.getLogger("transportos")

app = FastAPI(title="TransportOS API", version="0.1.0",
              description="Transport operations & paper-to-payment platform. All endpoints are tenant-scoped.")
app.add_middleware(RateLimitMiddleware)


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    t0 = time.perf_counter()
    try:
        resp = await call_next(request)
    except Exception:
        log.exception("unhandled rid=%s path=%s", rid, request.url.path)
        return JSONResponse({"detail": "Internal error", "request_id": rid}, status_code=500)
    resp.headers["X-Request-ID"] = rid
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    log.info("rid=%s %s %s %s %.0fms", rid, request.method, request.url.path, resp.status_code,
             (time.perf_counter() - t0) * 1000)
    return resp


@app.exception_handler(IntegrityError)
async def integrity(_, exc: IntegrityError):
    return JSONResponse({"detail": "Conflicts with an existing record (duplicate or invalid reference)."}, status_code=409)


API = "/api/v1"
for r in (auth.router, master.router, ops.router, documents.router, finance.router, insights.router, admin.router,
          channels_ext.router):
    app.include_router(r, prefix=API)


@app.get("/healthz")
def health():
    from sqlalchemy import text
    from app.core.db import engine
    with engine.connect() as c:
        c.execute(text("select 1"))
    return {"ok": True, "env": get_settings().env}
