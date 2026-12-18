"""Explainable alert correlation, anomaly detection and service health endpoints."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.ai.alert_intelligence import anomaly_score, health_score, severity_recommendation, similarity
from app.api.deps import CurrentUser, DbSession
from app.models.application import Application
from app.models.incident import Incident, IncidentStatus
from app.models.log_entry import LogEntry
from app.models.service import Service

router = APIRouter(prefix="/alert-intelligence", tags=["alert intelligence"])
ACTIVE = {IncidentStatus.DETECTED, IncidentStatus.OPEN, IncidentStatus.ACKNOWLEDGED,
          IncidentStatus.INVESTIGATING, IncidentStatus.IDENTIFIED, IncidentStatus.MITIGATING}


@router.get("/anomalies")
def detect_log_anomalies(db: DbSession, current_user: CurrentUser,
                         window_minutes: int = Query(default=15, ge=5, le=60)) -> dict:
    now = datetime.now(timezone.utc)
    recent_start = now - timedelta(minutes=window_minutes)
    history_start = recent_start - timedelta(minutes=window_minutes * 8)
    services = db.scalars(select(Service).join(Application).where(
        Application.owner_id == current_user.id)).all()
    results = []
    for service in services:
        recent = db.scalar(select(func.count(LogEntry.id)).where(
            LogEntry.owner_id == current_user.id, LogEntry.service_id == service.id,
            LogEntry.timestamp >= recent_start)) or 0
        history = db.scalars(select(LogEntry.timestamp).where(
            LogEntry.owner_id == current_user.id, LogEntry.service_id == service.id,
            LogEntry.timestamp >= history_start, LogEntry.timestamp < recent_start)).all()
        buckets = [0] * 8
        for stamp in history:
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            age = (recent_start - stamp).total_seconds() / 60
            index = min(7, int(age // window_minutes))
            buckets[7 - index] += 1
        score = anomaly_score(recent, buckets)
        if score["status"] != "normal":
            results.append({"service_id": service.id, "service_name": service.name, **score})
    return {"window_minutes": window_minutes, "anomalies": results,
            "method": "historical fixed-window log-volume baseline; requires four or more observations"}


@router.get("/correlations")
def correlate_open_alerts(db: DbSession, current_user: CurrentUser,
                          similarity_threshold: float = Query(default=0.35, ge=0.1, le=1.0),
                          window_hours: int = Query(default=24, ge=1, le=168)) -> dict:
    since = datetime.now(timezone.utc) - timedelta(hours=window_hours)
    rows = db.scalars(select(Incident).where(
        Incident.owner_id == current_user.id, Incident.status.in_(ACTIVE),
        Incident.detected_at >= since).order_by(Incident.detected_at.desc()).limit(500)).all()
    groups: list[list[Incident]] = []
    for incident in rows:
        placed = False
        for group in groups:
            anchor = group[0]
            same_scope = incident.application_id == anchor.application_id and (
                incident.service_id is None or anchor.service_id is None or incident.service_id == anchor.service_id)
            if same_scope and similarity(incident.title + " " + (incident.description or ""),
                                         anchor.title + " " + (anchor.description or "")) >= similarity_threshold:
                group.append(incident)
                placed = True
                break
        if not placed:
            groups.append([incident])
    correlated = []
    for group in groups:
        if len(group) < 2:
            continue
        correlated.append({"application_id": group[0].application_id,
            "service_id": group[0].service_id, "incident_ids": [x.id for x in group],
            "titles": [x.title for x in group], "count": len(group),
            "highest_severity": min((x.severity.value for x in group), key=lambda x: int(x[-1]))})
    return {"groups": correlated, "examined_incidents": len(rows),
            "similarity_threshold": similarity_threshold,
            "note": "Heuristic title/description similarity within the same application and compatible service scope."}


@router.get("/service-health")
def service_health(db: DbSession, current_user: CurrentUser,
                   window_minutes: int = Query(default=60, ge=5, le=10080)) -> dict:
    since = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
    services = db.scalars(select(Service).join(Application).where(
        Application.owner_id == current_user.id)).all()
    output = []
    for service in services:
        logs = db.scalars(select(LogEntry).where(LogEntry.owner_id == current_user.id,
            LogEntry.service_id == service.id, LogEntry.timestamp >= since)).all()
        active = db.scalar(select(func.count(Incident.id)).where(
            Incident.owner_id == current_user.id, Incident.service_id == service.id,
            Incident.status.in_(ACTIVE))) or 0
        errors = sum(1 for row in logs if row.severity in {"error", "critical"})
        score = health_score(len(logs), errors, active)
        output.append({"service_id": service.id, "service_name": service.name, **score})
    return {"window_minutes": window_minutes, "services": output}


@router.get("/risk-signals")
def incident_risk_signals(db: DbSession, current_user: CurrentUser) -> dict:
    now = datetime.now(timezone.utc)
    incidents = db.scalars(select(Incident).where(
        Incident.owner_id == current_user.id, Incident.status.in_(ACTIVE)).order_by(Incident.detected_at.desc()).limit(200)).all()
    signals = []
    for incident in incidents:
        start = now - timedelta(minutes=60)
        stmt = select(LogEntry).where(LogEntry.owner_id == current_user.id,
            LogEntry.application_id == incident.application_id, LogEntry.timestamp >= start)
        if incident.service_id is not None:
            stmt = stmt.where((LogEntry.service_id == incident.service_id) | (LogEntry.service_id.is_(None)))
        logs = db.scalars(stmt.limit(500)).all()
        errors = sum(1 for row in logs if row.severity in {"error", "critical"})
        ratio = errors / len(logs) if logs else 0.0
        related_count = sum(1 for other in incidents if other.id != incident.id
            and other.application_id == incident.application_id
            and similarity(incident.title, other.title) >= 0.35)
        recommendation = severity_recommendation(incident.severity.value, ratio, related_count)
        signals.append({"incident_id": incident.id, "title": incident.title,
            "error_log_ratio": round(ratio, 4), "related_active_incidents": related_count,
            **recommendation})
    return {"signals": signals,
            "disclaimer": "Risk signals are heuristic triage assistance, not a forecast or an automatic severity change."}
