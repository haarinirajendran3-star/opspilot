"""Prometheus instrumentation for the OpsPilot API."""
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.requests import Request
from starlette.responses import Response
import time

HTTP_REQUESTS = Counter(
    "opspilot_http_requests_total", "HTTP requests handled", ["method", "route", "status"]
)
HTTP_LATENCY = Histogram(
    "opspilot_http_request_duration_seconds", "HTTP request latency", ["method", "route"]
)
ALERTS_RECEIVED = Counter("opspilot_alerts_received_total", "Alertmanager alerts received", ["severity"])
ALERTS_DEDUPED = Counter("opspilot_alerts_deduplicated_total", "Duplicate alerts suppressed")


async def metrics_middleware(request: Request, call_next):
    if request.url.path == "/metrics":
        return await call_next(request)
    started = time.perf_counter()
    response = await call_next(request)
    route = request.scope.get("route")
    route_name = getattr(route, "path", request.url.path)
    HTTP_REQUESTS.labels(request.method, route_name, str(response.status_code)).inc()
    HTTP_LATENCY.labels(request.method, route_name).observe(time.perf_counter() - started)
    return response


def metrics_response() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
