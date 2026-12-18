from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1.router import api_router
from app.observability import metrics_middleware, metrics_response
from app.core.config import settings
from app.db.session import engine
from app.tracing import trace_context_middleware
from app.security_middleware import security_middleware


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", description="OpsPilot production incident management API", lifespan=lifespan)
app.middleware("http")(metrics_middleware)
app.middleware("http")(trace_context_middleware)
app.middleware("http")(security_middleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)
app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics():
    return metrics_response()


@app.get("/health", tags=["health"])
def health() -> JSONResponse:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return JSONResponse({"status": "healthy", "database": "reachable"})
    except Exception:
        return JSONResponse({"status": "degraded", "database": "unavailable"}, status_code=503)
