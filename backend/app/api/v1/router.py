from fastapi import APIRouter

from app.api.v1 import admin, alert_intelligence, applications, auth, incidents, intelligence, logs, monitoring, remediation, response_workflows, services, slo, traces

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(applications.router)
api_router.include_router(services.router)
api_router.include_router(incidents.router)
api_router.include_router(monitoring.router)
api_router.include_router(alert_intelligence.router)
api_router.include_router(slo.router)
api_router.include_router(logs.router)
api_router.include_router(traces.router)
api_router.include_router(remediation.router)
api_router.include_router(response_workflows.router)
api_router.include_router(intelligence.router)
