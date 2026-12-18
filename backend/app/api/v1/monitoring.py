"""Prometheus scrape endpoint and Alertmanager webhook receiver."""
import hashlib
import json
import secrets
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import DbSession
from app.core.config import settings
from app.models.application import Application
from app.models.service import Service
from app.models.incident import Incident, IncidentEvent, IncidentSeverity, IncidentStatus
from app.observability import ALERTS_DEDUPED, ALERTS_RECEIVED, metrics_response

router = APIRouter(tags=["monitoring and alert ingestion"])


class AlertLabels(BaseModel):
    alertname: str = Field(default="PrometheusAlert", max_length=160)
    severity: str = "warning"
    application_id: int | None = None
    service_id: int | None = None
    fingerprint: str | None = Field(default=None, max_length=160)
    instance: str | None = None
    job: str | None = None


class AlertAnnotations(BaseModel):
    summary: str | None = Field(default=None, max_length=1000)
    description: str | None = Field(default=None, max_length=4000)


class AlertmanagerAlert(BaseModel):
    status: str = "firing"
    labels: AlertLabels
    annotations: AlertAnnotations = Field(default_factory=AlertAnnotations)
    startsAt: datetime | None = None
    endsAt: datetime | None = None
    fingerprint: str | None = Field(default=None, max_length=160)
    generatorURL: str | None = Field(default=None, max_length=500)


class AlertmanagerPayload(BaseModel):
    receiver: str | None = None
    status: str = "firing"
    alerts: list[AlertmanagerAlert] = Field(default_factory=list, max_length=100)
    commonLabels: dict[str, str] = Field(default_factory=dict)
    commonAnnotations: dict[str, str] = Field(default_factory=dict)


def _severity(raw: str) -> IncidentSeverity:
    normalized = raw.lower()
    if normalized in {"critical", "page", "sev1", "emergency"}:
        return IncidentSeverity.SEV1
    if normalized in {"high", "error", "sev2"}:
        return IncidentSeverity.SEV2
    if normalized in {"warning", "warn", "sev3"}:
        return IncidentSeverity.SEV3
    return IncidentSeverity.SEV4


@router.get("/metrics", include_in_schema=False)
def prometheus_metrics():
    return metrics_response()


@router.post("/integrations/alertmanager/{application_id}", status_code=status.HTTP_202_ACCEPTED)
def receive_alertmanager(
    application_id: int,
    payload: AlertmanagerPayload,
    db: DbSession,
    request: Request,
    x_opspilot_webhook_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    expected = settings.alertmanager_webhook_token
    if not expected:
        raise HTTPException(status_code=503, detail="Alertmanager webhook is not configured")
    supplied_token = x_opspilot_webhook_token
    if supplied_token is None and authorization and authorization.lower().startswith("bearer "):
        supplied_token = authorization[7:].strip()
    if not supplied_token or not secrets.compare_digest(supplied_token, expected):
        raise HTTPException(status_code=401, detail="Invalid webhook token")

    application = db.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")

    created: list[int] = []
    deduplicated: list[str] = []
    for alert in payload.alerts:
        labels = alert.labels
        if labels.application_id is not None and labels.application_id != application_id:
            raise HTTPException(status_code=422, detail="Alert application_id does not match webhook route")
        raw_fingerprint = alert.fingerprint or labels.fingerprint
        fingerprint = raw_fingerprint or hashlib.sha256(
            f"{application_id}:{labels.alertname}:{labels.instance or ''}:{labels.job or ''}".encode()
        ).hexdigest()
        existing = db.scalar(select(Incident).where(
            Incident.owner_id == application.owner_id, Incident.fingerprint == fingerprint
        ))
        severity = _severity(labels.severity)
        ALERTS_RECEIVED.labels(severity.value).inc()
        if labels.service_id is not None:
            service = db.scalar(select(Service).where(
                Service.id == labels.service_id, Service.application_id == application_id
            ))
            if service is None:
                raise HTTPException(status_code=422, detail="Alert service_id does not belong to this application")
        if alert.status.lower() in {"resolved", "ok"}:
            if existing and existing.status not in {IncidentStatus.RESOLVED, IncidentStatus.CLOSED}:
                previous = existing.status
                existing.status = IncidentStatus.RESOLVED
                existing.resolved_at = alert.endsAt or datetime.now(timezone.utc)
                db.add(IncidentEvent(
                    incident_id=existing.id, actor_id=None, event_type="alert_resolved",
                    message=f"Alert '{existing.title}' resolved by Alertmanager",
                    details_json=json.dumps({"from": previous.value, "to": "resolved"}),
                ))
            continue
        if existing:
            ALERTS_DEDUPED.inc()
            deduplicated.append(fingerprint)
            continue

        title = labels.alertname[:200]
        description = alert.annotations.description or alert.annotations.summary or "Alert received from Alertmanager."
        if labels.instance:
            description += f"\nInstance: {labels.instance}"
        if labels.job:
            description += f"\nJob: {labels.job}"
        incident = Incident(
            title=title,
            description=description[:4000],
            severity=severity,
            status=IncidentStatus.OPEN,
            source="alertmanager",
            fingerprint=fingerprint,
            application_id=application_id,
            service_id=labels.service_id,
            owner_id=application.owner_id,
            detected_at=alert.startsAt or datetime.now(timezone.utc),
        )
        db.add(incident)
        db.flush()
        db.add(IncidentEvent(
            incident_id=incident.id,
            actor_id=None,
            event_type="alert_received",
            message=f"Alert '{title}' received from Alertmanager",
            details_json=json.dumps({"receiver": payload.receiver, "generator_url": alert.generatorURL}),
        ))
        created.append(incident.id)
    db.commit()
    return {"accepted": len(created), "incident_ids": created, "deduplicated": deduplicated}
