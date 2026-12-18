import json
import re
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.api.deps import CurrentUser, DbSession
from app.api.security import require_writer
from app.models.application import Application
from app.models.incident import Incident
from app.models.log_entry import LogEntry
from app.models.service import Service
from app.models.user import User
from app.schemas.log import CorrelationResult, LogBatch, LogIngestResult, LogRead

router = APIRouter(prefix="/logs", tags=["logs"])
SUSPICIOUS = re.compile(r"(?i)(failed login|authentication failure|permission denied|unauthorized|forbidden|sql injection|\bunion\s+select\b|path traversal|command injection|outbound connection|privilege escalation)")
ERROR_HINT = re.compile(r"(?i)(exception|traceback|panic|fatal|segmentation fault|connection refused|timed? out|out of memory)")

def _classify(message: str) -> str:
    if SUSPICIOUS.search(message):
        return "security_signal"
    if ERROR_HINT.search(message):
        return "error_pattern"
    return "normal"

def _read(row: LogEntry) -> dict:
    return {"id": row.id, "application_id": row.application_id, "service_id": row.service_id,
            "incident_id": row.incident_id, "timestamp": row.timestamp, "severity": row.severity,
            "message": row.message, "logger": row.logger, "trace_id": row.trace_id,
            "request_id": row.request_id, "classification": row.classification,
            "attributes": json.loads(row.attributes_json or "{}")}

@router.post("/ingest", response_model=LogIngestResult, status_code=202)
def ingest_logs(payload: LogBatch, db: DbSession, current_user: CurrentUser) -> LogIngestResult:
    require_writer(current_user)
    if current_user.role.value == "viewer":
        raise HTTPException(403, "Viewer role cannot ingest logs")
    accepted, duplicates, ids = 0, 0, []
    for item in payload.entries:
        app = db.scalar(select(Application).where(Application.id == item.application_id, Application.owner_id == current_user.id))
        if app is None:
            raise HTTPException(404, f"Application {item.application_id} not found")
        if item.service_id is not None:
            service = db.scalar(select(Service).where(Service.id == item.service_id, Service.application_id == app.id))
            if service is None:
                raise HTTPException(422, "Service does not belong to the selected application")
        if item.fingerprint:
            existing = db.scalar(select(LogEntry).where(LogEntry.owner_id == current_user.id, LogEntry.fingerprint == item.fingerprint))
            if existing:
                duplicates += 1
                ids.append(existing.id)
                continue
        row = LogEntry(owner_id=current_user.id, application_id=app.id, service_id=item.service_id,
            timestamp=item.timestamp or datetime.now(timezone.utc), severity=item.severity, message=item.message,
            logger=item.logger, trace_id=item.trace_id, request_id=item.request_id, fingerprint=item.fingerprint,
            attributes_json=json.dumps(item.attributes, default=str), classification=_classify(item.message))
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
        except IntegrityError:
            existing = db.scalar(select(LogEntry).where(LogEntry.owner_id == current_user.id, LogEntry.fingerprint == item.fingerprint)) if item.fingerprint else None
            duplicates += 1
            if existing:
                ids.append(existing.id)
            continue
        accepted += 1
        ids.append(row.id)
    db.commit()
    return LogIngestResult(accepted=accepted, duplicates=duplicates, ids=ids)

@router.get("", response_model=list[LogRead])
def list_logs(db: DbSession, current_user: CurrentUser,
              application_id: int | None = Query(default=None, gt=0),
              service_id: int | None = Query(default=None, gt=0),
              incident_id: int | None = Query(default=None, gt=0),
              severity: str | None = None, classification: str | None = None,
              trace_id: str | None = None, q: str | None = Query(default=None, max_length=200),
              since_minutes: int = Query(default=1440, ge=1, le=10080),
              limit: int = Query(default=100, ge=1, le=500)) -> list[dict]:
    stmt = select(LogEntry).where(LogEntry.owner_id == current_user.id,
        LogEntry.timestamp >= datetime.now(timezone.utc) - timedelta(minutes=since_minutes))
    for col, value in ((LogEntry.application_id, application_id), (LogEntry.service_id, service_id),
                       (LogEntry.incident_id, incident_id), (LogEntry.severity, severity),
                       (LogEntry.classification, classification), (LogEntry.trace_id, trace_id)):
        if value is not None:
            stmt = stmt.where(col == value)
    if q:
        stmt = stmt.where(LogEntry.message.ilike(f"%{q}%"))
    rows = db.scalars(stmt.order_by(LogEntry.timestamp.desc()).limit(limit)).all()
    return [_read(row) for row in rows]

@router.post("/correlate/{incident_id}", response_model=CorrelationResult)
def correlate_incident(incident_id: int, db: DbSession, current_user: CurrentUser,
                       window_minutes: int = Query(default=30, ge=1, le=1440)) -> CorrelationResult:
    require_writer(current_user)
    if current_user.role.value == "viewer":
        raise HTTPException(403, "Viewer role cannot correlate logs")
    incident = db.scalar(select(Incident).where(Incident.id == incident_id, Incident.owner_id == current_user.id))
    if incident is None:
        raise HTTPException(404, "Incident not found")
    center = incident.detected_at
    start, end = center - timedelta(minutes=window_minutes), center + timedelta(minutes=window_minutes)
    stmt = select(LogEntry).where(LogEntry.owner_id == current_user.id,
        LogEntry.application_id == incident.application_id,
        LogEntry.timestamp >= start, LogEntry.timestamp <= end)
    if incident.service_id is not None:
        stmt = stmt.where((LogEntry.service_id == incident.service_id) | (LogEntry.service_id.is_(None)))
    rows = db.scalars(stmt.order_by(LogEntry.timestamp.desc()).limit(500)).all()
    for row in rows:
        row.incident_id = incident.id
    db.commit()
    return CorrelationResult(incident_id=incident.id, matched_logs=len(rows), log_ids=[r.id for r in rows])
