import time
from collections import defaultdict
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from .config import get_settings

try:
    import redis
except ImportError:  # pragma: no cover
    redis = None


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Fixed-window limiter in Redis (shared across workers); falls back to in-process counters."""

    def __init__(self, app):
        super().__init__(app)
        s = get_settings()
        self.general = s.rate_limit_per_minute
        self.login = s.login_rate_limit_per_minute
        self.r = None
        if redis:
            try:
                self.r = redis.Redis.from_url(s.redis_url, socket_timeout=0.2)
                self.r.ping()
            except Exception:
                self.r = None
        self.mem = defaultdict(int)

    def _hit(self, key: str) -> int:
        window = int(time.time() // 60)
        k = f"rl:{key}:{window}"
        if self.r:
            try:
                n = self.r.incr(k)
                if n == 1:
                    self.r.expire(k, 70)
                return n
            except Exception:
                pass
        self.mem[k] += 1
        return self.mem[k]

    async def dispatch(self, request: Request, call_next):
        ip = request.client.host if request.client else "unknown"
        is_login = request.url.path.endswith("/auth/login")
        limit = self.login if is_login else self.general
        if self._hit(("login:" if is_login else "api:") + ip) > limit:
            return JSONResponse({"detail": "Too many requests"}, status_code=429, headers={"Retry-After": "60"})
        return await call_next(request)
