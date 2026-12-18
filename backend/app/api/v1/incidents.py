import json
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.api.deps import CurrentUser, DbSession
from app.ai.copilot import analyze_incident
from app.ai.retrieval import hybrid_rank
from app.models.intelligence import KnowledgeDocument
from app.models.application import Application
from app.models.incident import (
    Incident, IncidentComment, IncidentEvidence, IncidentEvent,
    IncidentSeverity, IncidentStatus,
)
from app.models.service import Service
from app.models.log_entry import LogEntry
from app.models.trace_span import TraceSpan
from app.models.user import User
from app.schemas.incident import (
    IncidentAssign, IncidentCommentCreate, IncidentCommentRead, IncidentCreate,
    IncidentEvidenceCreate, IncidentEvidenceRead, IncidentEventRead, IncidentRead,
    IncidentReport, IncidentResolve, IncidentUpdate, CopilotAnalyzeRequest, CopilotAnalysis,
)

router = APIRouter(prefix="/incidents", tags=["incidents"])

TRANSITIONS = {
    IncidentStatus.DETECTED: {IncidentStatus.OPEN, IncidentStatus.ACKNOWLEDGED},
    IncidentStatus.OPEN: {IncidentStatus.ACKNOWLEDGED, IncidentStatus.INVESTIGATING},
    IncidentStatus.ACKNOWLEDGED: {IncidentStatus.INVESTIGATING, IncidentStatus.MITIGATING},
    IncidentStatus.INVESTIGATING: {IncidentStatus.IDENTIFIED, IncidentStatus.MITIGATING},
    IncidentStatus.IDENTIFIED: {IncidentStatus.INVESTIGATING, IncidentStatus.MITIGATING},
    IncidentStatus.MITIGATING: {IncidentStatus.INVESTIGATING, IncidentStatus.RESOLVED},
    IncidentStatus.RESOLVED: {IncidentStatus.CLOSED, IncidentStatus.INVESTIGATING},
    IncidentStatus.CLOSED: set(),
}


def _can_write(user: User) -> None:
    if user.role.value == "viewer":
        raise HTTPException(status_code=403, detail="Viewer role cannot modify incidents")


def _get_incident(db: DbSession, incident_id: int, user: User) -> Incident:
    incident = db.scalar(select(Incident).where(Incident.id == incident_id, Incident.owner_id == user.id))
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident


def _event(db: DbSession, incident: Incident, actor: User | None, event_type: str, message: str, details: dict | None = None) -> None:
    db.add(IncidentEvent(
        incident_id=incident.id,
        actor_id=actor.id if actor else None,
        event_type=event_type,
        message=message,
        details_json=json.dumps(details, default=str) if details else None,
    ))


def _validate_assignment(db: DbSession, assignee_id: int | None, owner_id: int) -> None:
    if assignee_id is not None:
        assignee = db.get(User, assignee_id)
        if assignee is None or assignee.id != owner_id:
            raise HTTPException(status_code=404, detail="Assignee not found in this workspace")


def _transition(db: DbSession, incident: Incident, target: IncidentStatus, actor: User, message: str | None = None) -> Incident:
    if target == incident.status:
        return incident
    if target not in TRANSITIONS[incident.status]:
        raise HTTPException(status_code=409, detail=f"Cannot transition incident from {incident.status.value} to {target.value}")
    previous = incident.status
    incident.status = target
    now = datetime.now(timezone.utc)
    if target == IncidentStatus.ACKNOWLEDGED:
        incident.acknowledged_at = now
    elif target == IncidentStatus.RESOLVED:
        incident.resolved_at = now
    elif target == IncidentStatus.CLOSED:
        incident.closed_at = now
    _event(db, incident, actor, "status_changed", message or f"Status changed from {previous.value} to {target.value}", {"from": previous.value, "to": target.value})
    return incident


@router.post("", response_model=IncidentRead, status_code=status.HTTP_201_CREATED)
def create_incident(payload: IncidentCreate, db: DbSession, current_user: CurrentUser, response: Response) -> Incident:
    _can_write(current_user)
    application = db.scalar(select(Application).where(Application.id == payload.application_id, Application.owner_id == current_user.id))
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if payload.service_id is not None:
        service = db.scalar(select(Service).where(Service.id == payload.service_id, Service.application_id == application.id))
        if service is None:
            raise HTTPException(status_code=422, detail="Service does not belong to the selected application")
    _validate_assignment(db, payload.assignee_id, current_user.id)
    if payload.fingerprint:
        existing = db.scalar(select(Incident).where(Incident.owner_id == current_user.id, Incident.fingerprint == payload.fingerprint))
        if existing:
            response.status_code = status.HTTP_200_OK
            return existing
    incident = Incident(**payload.model_dump(), owner_id=current_user.id)
    db.add(incident)
    try:
        db.flush()
        _event(db, incident, current_user, "created", f"Incident created from {incident.source} source", {"severity": incident.severity.value})
        db.commit()
    except IntegrityError:
        db.rollback()
        if payload.fingerprint:
            existing = db.scalar(select(Incident).where(Incident.owner_id == current_user.id, Incident.fingerprint == payload.fingerprint))
            if existing:
                response.status_code = status.HTTP_200_OK
                return existing
        raise HTTPException(status_code=409, detail="Incident conflicts with an existing record") from None
    db.refresh(incident)
    return incident


@router.get("", response_model=list[IncidentRead])
def list_incidents(
    db: DbSession, current_user: CurrentUser,
    severity: IncidentSeverity | None = None,
    incident_status: IncidentStatus | None = Query(default=None, alias="status"),
    application_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[Incident]:
    statement = select(Incident).where(Incident.owner_id == current_user.id)
    if severity:
        statement = statement.where(Incident.severity == severity)
    if incident_status:
        statement = statement.where(Incident.status == incident_status)
    if application_id:
        statement = statement.where(Incident.application_id == application_id)
    return list(db.scalars(statement.order_by(Incident.created_at.desc()).offset(offset).limit(limit)).all())


@router.get("/{incident_id}", response_model=IncidentRead)
def get_incident(incident_id: int, db: DbSession, current_user: CurrentUser) -> Incident:
    return _get_incident(db, incident_id, current_user)


@router.patch("/{incident_id}", response_model=IncidentRead)
def update_incident(incident_id: int, payload: IncidentUpdate, db: DbSession, current_user: CurrentUser) -> Incident:
    _can_write(current_user)
    incident = _get_incident(db, incident_id, current_user)
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(incident, key, value)
    if changes:
        _event(db, incident, current_user, "updated", "Incident details updated", changes)
    db.commit()
    db.refresh(incident)
    return incident


@router.post("/{incident_id}/acknowledge", response_model=IncidentRead)
def acknowledge_incident(incident_id: int, db: DbSession, current_user: CurrentUser) -> Incident:
    _can_write(current_user)
    incident = _get_incident(db, incident_id, current_user)
    _transition(db, incident, IncidentStatus.ACKNOWLEDGED, current_user)
    db.commit()
    db.refresh(incident)
    return incident


@router.post("/{incident_id}/assign", response_model=IncidentRead)
def assign_incident(incident_id: int, payload: IncidentAssign, db: DbSession, current_user: CurrentUser) -> Incident:
    _can_write(current_user)
    incident = _get_incident(db, incident_id, current_user)
    _validate_assignment(db, payload.assignee_id, current_user.id)
    previous = incident.assignee_id
    incident.assignee_id = payload.assignee_id
    assignee = db.get(User, payload.assignee_id) if payload.assignee_id else None
    _event(db, incident, current_user, "assigned", f"Incident assigned to {assignee.full_name}" if assignee else "Incident unassigned", {"from": previous, "to": payload.assignee_id})
    db.commit()
    db.refresh(incident)
    return incident


@router.post("/{incident_id}/investigate", response_model=IncidentRead)
def start_investigation(incident_id: int, db: DbSession, current_user: CurrentUser) -> Incident:
    _can_write(current_user)
    incident = _get_incident(db, incident_id, current_user)
    _transition(db, incident, IncidentStatus.INVESTIGATING, current_user)
    db.commit()
    db.refresh(incident)
    return incident


@router.post("/{incident_id}/identify", response_model=IncidentRead)
def identify_incident(incident_id: int, db: DbSession, current_user: CurrentUser) -> Incident:
    _can_write(current_user)
    incident = _get_incident(db, incident_id, current_user)
    _transition(db, incident, IncidentStatus.IDENTIFIED, current_user)
    db.commit()
    db.refresh(incident)
    return incident


@router.post("/{incident_id}/mitigate", response_model=IncidentRead)
def mitigate_incident(incident_id: int, db: DbSession, current_user: CurrentUser) -> Incident:
    _can_write(current_user)
    incident = _get_incident(db, incident_id, current_user)
    _transition(db, incident, IncidentStatus.MITIGATING, current_user)
    db.commit()
    db.refresh(incident)
    return incident


@router.post("/{incident_id}/resolve", response_model=IncidentRead)
def resolve_incident(incident_id: int, payload: IncidentResolve, db: DbSession, current_user: CurrentUser) -> Incident:
    _can_write(current_user)
    incident = _get_incident(db, incident_id, current_user)
    if incident.status not in {IncidentStatus.MITIGATING, IncidentStatus.INVESTIGATING, IncidentStatus.IDENTIFIED}:
        raise HTTPException(status_code=409, detail="Incident must be under investigation or mitigation before resolution")
    incident.root_cause = payload.root_cause or incident.root_cause
    incident.resolution_summary = payload.resolution_summary
    _transition(db, incident, IncidentStatus.RESOLVED, current_user)
    db.commit()
    db.refresh(incident)
    return incident


@router.post("/{incident_id}/close", response_model=IncidentRead)
def close_incident(incident_id: int, db: DbSession, current_user: CurrentUser) -> Incident:
    _can_write(current_user)
    incident = _get_incident(db, incident_id, current_user)
    _transition(db, incident, IncidentStatus.CLOSED, current_user)
    db.commit()
    db.refresh(incident)
    return incident


@router.post("/{incident_id}/comments", response_model=IncidentCommentRead, status_code=status.HTTP_201_CREATED)
def add_comment(incident_id: int, payload: IncidentCommentCreate, db: DbSession, current_user: CurrentUser) -> IncidentComment:
    _can_write(current_user)
    incident = _get_incident(db, incident_id, current_user)
    comment = IncidentComment(incident_id=incident.id, author_id=current_user.id, body=payload.body.strip())
    db.add(comment)
    _event(db, incident, current_user, "comment_added", "Comment added to incident")
    db.commit()
    db.refresh(comment)
    return comment


@router.get("/{incident_id}/comments", response_model=list[IncidentCommentRead])
def list_comments(incident_id: int, db: DbSession, current_user: CurrentUser) -> list[IncidentComment]:
    _get_incident(db, incident_id, current_user)
    return list(db.scalars(select(IncidentComment).where(IncidentComment.incident_id == incident_id).order_by(IncidentComment.created_at)).all())


@router.post("/{incident_id}/evidence", response_model=IncidentEvidenceRead, status_code=status.HTTP_201_CREATED)
def add_evidence(incident_id: int, payload: IncidentEvidenceCreate, db: DbSession, current_user: CurrentUser) -> IncidentEvidence:
    _can_write(current_user)
    incident = _get_incident(db, incident_id, current_user)
    evidence = IncidentEvidence(incident_id=incident.id, **payload.model_dump())
    db.add(evidence)
    _event(db, incident, current_user, "evidence_added", f"Evidence added: {payload.title}", {"type": payload.evidence_type, "source": payload.source})
    db.commit()
    db.refresh(evidence)
    return evidence


@router.get("/{incident_id}/evidence", response_model=list[IncidentEvidenceRead])
def list_evidence(incident_id: int, db: DbSession, current_user: CurrentUser) -> list[IncidentEvidence]:
    _get_incident(db, incident_id, current_user)
    return list(db.scalars(select(IncidentEvidence).where(IncidentEvidence.incident_id == incident_id).order_by(IncidentEvidence.created_at)).all())


@router.get("/{incident_id}/timeline", response_model=list[IncidentEventRead])
def get_timeline(incident_id: int, db: DbSession, current_user: CurrentUser) -> list[IncidentEvent]:
    _get_incident(db, incident_id, current_user)
    return list(db.scalars(select(IncidentEvent).where(IncidentEvent.incident_id == incident_id).order_by(IncidentEvent.created_at, IncidentEvent.id)).all())


@router.get("/{incident_id}/report", response_model=IncidentReport)
def get_report(incident_id: int, db: DbSession, current_user: CurrentUser) -> IncidentReport:
    incident = _get_incident(db, incident_id, current_user)
    timeline = list(db.scalars(select(IncidentEvent).where(IncidentEvent.incident_id == incident_id).order_by(IncidentEvent.created_at)).all())
    comments = list(db.scalars(select(IncidentComment).where(IncidentComment.incident_id == incident_id).order_by(IncidentComment.created_at)).all())
    evidence = list(db.scalars(select(IncidentEvidence).where(IncidentEvidence.incident_id == incident_id).order_by(IncidentEvidence.created_at)).all())
    return IncidentReport(
        incident=incident, timeline=timeline, comments=comments, evidence=evidence,
        impact=f"Affected application: {incident.application.name}; severity: {incident.severity.value}.",
        preventive_measures=["Review the incident evidence and contributing conditions.", "Add or update monitoring alerts and the relevant runbook."],
    )


@router.post("/{incident_id}/copilot/analyze", response_model=CopilotAnalysis)
def analyze_with_copilot(incident_id: int, payload: CopilotAnalyzeRequest, db: DbSession, current_user: CurrentUser) -> CopilotAnalysis:
    """Generate evidence-grounded investigation guidance; never executes remediation."""
    _can_write(current_user)
    incident = _get_incident(db, incident_id, current_user)
    evidence_rows = list(db.scalars(
        select(IncidentEvidence).where(IncidentEvidence.incident_id == incident_id)
        .order_by(IncidentEvidence.created_at.desc()).limit(10)
    ).all())
    evidence = [{"title": item.title, "source": item.source, "content": item.content[:2000]} for item in reversed(evidence_rows)]
    correlated_logs = list(db.scalars(
        select(LogEntry).where(LogEntry.owner_id == current_user.id, LogEntry.incident_id == incident.id)
        .order_by(LogEntry.timestamp.desc()).limit(20)
    ).all())
    for log in reversed(correlated_logs):
        evidence.append({"title": f"Log #{log.id} [{log.severity}]", "source": "correlated_log", "content": log.message[:2000]})
    correlated_spans = list(db.scalars(
        select(TraceSpan).where(TraceSpan.owner_id == current_user.id, TraceSpan.incident_id == incident.id)
        .order_by(TraceSpan.duration_ms.desc()).limit(20)
    ).all())
    for span in reversed(correlated_spans):
        evidence.append({"title": f"Span #{span.id} [{span.status}] {span.name}", "source": "correlated_trace",
                         "content": f"trace_id={span.trace_id}; span_id={span.span_id}; parent_span_id={span.parent_span_id or 'root'}; duration_ms={span.duration_ms:.2f}; service_id={span.service_id}"})
    knowledge_rows = db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.owner_id == current_user.id)).all()
    knowledge_docs = [{"id": doc.id, "title": doc.title, "content": doc.content, "kind": doc.kind,
                       "tags": json.loads(doc.tags_json)} for doc in knowledge_rows]
    knowledge, retrieval_mode, retrieval_warnings = hybrid_rank(
        f"{incident.title} {incident.description or ''} {payload.log_excerpt} " + " ".join(item["content"] for item in evidence),
        knowledge_docs, settings.rag_top_k, current_user.id
    ) if settings.rag_enabled else ([], "disabled", ["RAG retrieval is disabled by configuration."])
    result = analyze_incident(incident, evidence, payload.log_excerpt, knowledge, retrieval_warnings)
    result.limitations.append(f"Knowledge retrieval mode: {retrieval_mode}.")
    created_at = datetime.now(timezone.utc)
    response_data = {
        "incident_id": incident.id, "summary": result.summary,
        "hypotheses": result.hypotheses, "recommended_checks": result.recommended_checks,
        "remediation_steps": result.remediation_steps, "confidence": result.confidence,
        "evidence_used": result.evidence_used, "provider": result.provider,
        "model": result.model, "limitations": result.limitations, "source_citations": result.source_citations, "created_at": created_at,
    }
    _event(db, incident, current_user, "copilot_analysis", "AI copilot generated investigation guidance", {
        "provider": result.provider, "model": result.model, "confidence": result.confidence,
        "summary": result.summary[:1000],
    })
    db.commit()
    return CopilotAnalysis(**response_data)
