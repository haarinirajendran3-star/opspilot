import logging
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.requests import Request

from app.db.session import SessionLocal
from app.core.config import settings
from app.models.audit_log import AuditLog

logger = logging.getLogger(__name__)


class SlidingWindowLimiter:
    """Process-local limiter; use an API gateway/shared Redis limiter for multi-worker fleets."""

    def __init__(self):
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - window_seconds:
                hits.popleft()
            if len(hits) >= limit:
                return False, max(1, int(window_seconds - (now - hits[0])))
            hits.append(now)
            if len(self._hits) > 10000:
                stale = [item for item, timestamps in self._hits.items() if not timestamps or timestamps[-1] <= now - window_seconds]
                for item in stale:
                    self._hits.pop(item, None)
                while len(self._hits) > 10000:
                    self._hits.pop(next(iter(self._hits)))
            return True, 0

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = SlidingWindowLimiter()
MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _apply_security_headers(response, request: Request, path: str) -> None:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    if path in {"/api/v1/auth/login", "/api/v1/auth/token", "/api/v1/auth/refresh"}:
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("Pragma", "no-cache")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.scheme == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")


async def security_middleware(request: Request, call_next):
    path = request.url.path
    ip = request.client.host if request.client else "unknown"
    auth_route = path in {"/api/v1/auth/login", "/api/v1/auth/token", "/api/v1/auth/register"}
    limit = settings.rate_limit_auth_per_minute if auth_route else settings.rate_limit_api_per_minute
    allowed, retry_after = rate_limiter.allow(f"{ip}:{'auth' if auth_route else 'api'}", limit)
    if not allowed:
        response = JSONResponse(
            {"detail": "Rate limit exceeded"}, status_code=429,
            headers={"Retry-After": str(retry_after)},
        )
        _apply_security_headers(response, request, path)
        return response

    response = await call_next(request)
    _apply_security_headers(response, request, path)

    actor_id = getattr(request.state, "actor_id", None)
    if request.method in MUTATING_METHODS and path.startswith("/api/v1/"):
        session_factory = getattr(request.app.state, "test_session_factory", SessionLocal)
        db = session_factory()
        try:
            db.add(AuditLog(
                owner_id=actor_id,
                action=request.method,
                resource=path[:255],
                status_code=response.status_code,
                ip_address=ip[:64],
                user_agent=(request.headers.get("user-agent") or "")[:300] or None,
                created_at=datetime.now(timezone.utc),
            ))
            db.commit()
        except SQLAlchemyError:
            db.rollback()
            logger.exception("Unable to persist API audit event")
        finally:
            db.close()
    return response
