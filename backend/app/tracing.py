"""W3C Trace Context propagation for incoming API requests.

Full span export is delegated to OpenTelemetry SDKs/Collector; this middleware
ensures the API preserves a valid trace context and returns correlation headers.
"""
import re
import secrets
from starlette.requests import Request

_TRACEPARENT = re.compile(r"^(?!ff)([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _nonzero_hex(length: int) -> str:
    while True:
        value = secrets.token_hex(length // 2)
        if value != "0" * length:
            return value


async def trace_context_middleware(request: Request, call_next):
    incoming = request.headers.get("traceparent", "").lower().strip()
    match = _TRACEPARENT.fullmatch(incoming)
    if match and match.group(1) != "ff" and match.group(2) != "0" * 32 and match.group(3) != "0" * 16:
        trace_id, parent_span_id, flags = match.group(2), match.group(3), match.group(4)
    else:
        trace_id, parent_span_id, flags = _nonzero_hex(32), None, "01"
    server_span_id = _nonzero_hex(16)
    candidate_request_id = request.headers.get("x-request-id", "")
    request_id = candidate_request_id if _REQUEST_ID.fullmatch(candidate_request_id) else _nonzero_hex(32)
    request.state.trace_id = trace_id
    request.state.parent_span_id = parent_span_id
    request.state.span_id = server_span_id
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["traceparent"] = f"00-{trace_id}-{server_span_id}-{flags}"
    response.headers["x-request-id"] = request_id
    return response
