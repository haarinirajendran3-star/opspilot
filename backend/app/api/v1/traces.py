import json
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.api.deps import CurrentUser, DbSession
from app.api.security import require_writer
from app.models.application import Application
from app.models.incident import Incident
from app.models.service import Service
from app.models.trace_span import TraceSpan
from app.schemas.trace import SpanBatch, SpanIngestResult, SpanRead, TraceCorrelationResult

router = APIRouter(prefix="/traces", tags=["distributed tracing"])


def _span_read(row: TraceSpan) -> dict:
    return {"id": row.id, "application_id": row.application_id, "service_id": row.service_id,
            "incident_id": row.incident_id, "trace_id": row.trace_id, "span_id": row.span_id,
            "parent_span_id": row.parent_span_id, "name": row.name, "kind": row.kind,
            "start_time": row.start_time, "end_time": row.end_time, "duration_ms": row.duration_ms,
            "status": row.status, "attributes": json.loads(row.attributes_json or "{}")}


@router.post("/spans", response_model=SpanIngestResult, status_code=202)
def ingest_spans(payload: SpanBatch, db: DbSession, current_user: CurrentUser) -> SpanIngestResult:
    require_writer(current_user)
    if current_user.role.value == "viewer":
        raise HTTPException(403, "Viewer role cannot ingest spans")
    accepted, duplicates, ids = 0, 0, []
    for item in payload.spans:
        app = db.scalar(select(Application).where(Application.id == item.application_id, Application.owner_id == current_user.id))
        if app is None:
            raise HTTPException(404, f"Application {item.application_id} not found")
        if item.service_id is not None:
            service = db.scalar(select(Service).where(Service.id == item.service_id, Service.application_id == app.id))
            if service is None:
                raise HTTPException(422, "Service does not belong to the selected application")
        existing = db.scalar(select(TraceSpan).where(TraceSpan.owner_id == current_user.id, TraceSpan.trace_id == item.trace_id, TraceSpan.span_id == item.span_id))
        if existing:
            duplicates += 1
            ids.append(existing.id)
            continue
        start = item.start_time
        end = item.end_time
        duration_ms = max(0.0, (end - start).total_seconds() * 1000)
        row = TraceSpan(owner_id=current_user.id, application_id=app.id, service_id=item.service_id,
            trace_id=item.trace_id, span_id=item.span_id, parent_span_id=item.parent_span_id,
            name=item.name, kind=item.kind, start_time=start, end_time=end, duration_ms=duration_ms,
            status=item.status, attributes_json=json.dumps(item.attributes, default=str))
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
        except IntegrityError:
            existing = db.scalar(select(TraceSpan).where(TraceSpan.owner_id == current_user.id, TraceSpan.trace_id == item.trace_id, TraceSpan.span_id == item.span_id))
            duplicates += 1
            if existing:
                ids.append(existing.id)
            continue
        accepted += 1
        ids.append(row.id)
    db.commit()
    return SpanIngestResult(accepted=accepted, duplicates=duplicates, ids=ids)


@router.get("/{trace_id}", response_model=list[SpanRead])
def get_trace(trace_id: str, db: DbSession, current_user: CurrentUser) -> list[dict]:
    if len(trace_id) != 32 or any(c not in "0123456789abcdefABCDEF" for c in trace_id):
        raise HTTPException(422, "trace_id must be 32 hexadecimal characters")
    rows = db.scalars(select(TraceSpan).where(TraceSpan.owner_id == current_user.id,
        TraceSpan.trace_id == trace_id.lower()).order_by(TraceSpan.start_time.asc()).limit(500)).all()
    return [_span_read(row) for row in rows]


@router.get("/analysis/slow", response_model=list[SpanRead])
def slow_spans(db: DbSession, current_user: CurrentUser,
               threshold_ms: float = Query(default=500, ge=1, le=600000),
               since_minutes: int = Query(default=1440, ge=1, le=10080),
               application_id: int | None = Query(default=None, gt=0),
               limit: int = Query(default=100, ge=1, le=500)) -> list[dict]:
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=since_minutes)
    stmt = select(TraceSpan).where(TraceSpan.owner_id == current_user.id,
        TraceSpan.duration_ms >= threshold_ms, TraceSpan.start_time >= cutoff)
    if application_id is not None:
        stmt = stmt.where(TraceSpan.application_id == application_id)
    rows = db.scalars(stmt.order_by(TraceSpan.duration_ms.desc()).limit(limit)).all()
    return [_span_read(row) for row in rows]


@router.post("/correlate/{incident_id}", response_model=TraceCorrelationResult)
def correlate_trace(incident_id: int, db: DbSession, current_user: CurrentUser,
                    window_minutes: int = Query(default=30, ge=1, le=1440)) -> TraceCorrelationResult:
    require_writer(current_user)
    if current_user.role.value == "viewer":
        raise HTTPException(403, "Viewer role cannot correlate traces")
    incident = db.scalar(select(Incident).where(Incident.id == incident_id, Incident.owner_id == current_user.id))
    if incident is None:
        raise HTTPException(404, "Incident not found")
    center = incident.detected_at
    if center.tzinfo is None:
        center = center.replace(tzinfo=timezone.utc)
    start, end = center - timedelta(minutes=window_minutes), center + timedelta(minutes=window_minutes)
    stmt = select(TraceSpan).where(TraceSpan.owner_id == current_user.id,
        TraceSpan.application_id == incident.application_id,
        TraceSpan.start_time >= start, TraceSpan.start_time <= end)
    if incident.service_id is not None:
        stmt = stmt.where((TraceSpan.service_id == incident.service_id) | TraceSpan.service_id.is_(None))
    rows = db.scalars(stmt.order_by(TraceSpan.start_time.desc()).limit(500)).all()
    for row in rows:
        row.incident_id = incident.id
    db.commit()
    return TraceCorrelationResult(incident_id=incident.id, matched_spans=len(rows),
                                  trace_ids=sorted({row.trace_id for row in rows}))
