"""Human-governed incident response workflow orchestration.

Notifications are recorded as an outbox preview only; this module does not send
email, page engineers, execute shell commands, or mutate cloud infrastructure.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.models.incident import Incident, IncidentEvent
from app.api.v1.remediation import ACTION_CATALOG
from app.models.response_workflow import ResponseRun, ResponseWorkflow
from app.schemas.response_workflow import (
    ResponseApproval, ResponseDryRunRequest, ResponseRunRead,
    ResponseWorkflowCreate, ResponseWorkflowRead,
)

router = APIRouter(prefix="/response", tags=["automated incident response"])


def _owned_run(db: DbSession, run_id: int, owner_id: int) -> ResponseRun:
    run = db.scalar(select(ResponseRun).where(
        ResponseRun.id == run_id, ResponseRun.owner_id == owner_id
    ))
    if run is None:
        raise HTTPException(status_code=404, detail="Response run not found")
    return run


def _workflow_read(row: ResponseWorkflow) -> dict:
    return {"id": row.id, "name": row.name, "description": row.description,
            "action_ids": json.loads(row.action_ids_json), "active": row.active,
            "created_at": row.created_at}


def _run_read(row: ResponseRun) -> dict:
    return {"id": row.id, "workflow_id": row.workflow_id,
            "incident_id": row.incident_id, "status": row.status,
            "approved_by_id": row.approved_by_id, "approved_at": row.approved_at,
            "actions": json.loads(row.actions_json),
            "escalation": json.loads(row.escalation_json),
            "result": json.loads(row.result_json) if row.result_json else None,
            "created_at": row.created_at, "updated_at": row.updated_at}


@router.post("/workflows", response_model=ResponseWorkflowRead, status_code=status.HTTP_201_CREATED)
def create_workflow(payload: ResponseWorkflowCreate, db: DbSession, user: CurrentUser):
    if user.role.value == "viewer":
        raise HTTPException(status_code=403, detail="Viewer role cannot create response workflows")
    if len(set(payload.action_ids)) != len(payload.action_ids):
        raise HTTPException(status_code=422, detail="Duplicate action IDs are not allowed")
    row = ResponseWorkflow(owner_id=user.id, name=payload.name,
                           description=payload.description,
                           action_ids_json=json.dumps(payload.action_ids), active=True)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _workflow_read(row)


@router.get("/workflows", response_model=list[ResponseWorkflowRead])
def list_workflows(db: DbSession, user: CurrentUser):
    rows = db.scalars(select(ResponseWorkflow).where(
        ResponseWorkflow.owner_id == user.id
    ).order_by(ResponseWorkflow.created_at.desc())).all()
    return [_workflow_read(row) for row in rows]


@router.post("/incidents/{incident_id}/trigger", response_model=ResponseRunRead,
             status_code=status.HTTP_201_CREATED)
def trigger_workflow(incident_id: int, db: DbSession, user: CurrentUser,
                     workflow_id: int = Query(gt=0)):
    if user.role.value == "viewer":
        raise HTTPException(status_code=403, detail="Viewer role cannot trigger response workflows")
    incident = db.scalar(select(Incident).where(
        Incident.id == incident_id, Incident.owner_id == user.id
    ))
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    workflow = db.scalar(select(ResponseWorkflow).where(
        ResponseWorkflow.id == workflow_id, ResponseWorkflow.owner_id == user.id,
        ResponseWorkflow.active.is_(True)
    ))
    if workflow is None:
        raise HTTPException(status_code=404, detail="Active response workflow not found")
    actions = [{"id": action_id, **ACTION_CATALOG[action_id], "status": "awaiting_approval"}
               for action_id in json.loads(workflow.action_ids_json)]
    severity = incident.severity.value
    escalation = ([{"level": 1, "target": "on_call_engineer", "trigger": "immediate", "delivery": "queued_preview"}]
                  if severity in {"sev1", "sev2"} else
                  [{"level": 1, "target": "service_owner", "trigger": "operator_review", "delivery": "queued_preview"}])
    run = ResponseRun(owner_id=user.id, workflow_id=workflow.id, incident_id=incident.id,
                      status="pending_approval", actions_json=json.dumps(actions),
                      escalation_json=json.dumps(escalation))
    db.add(run)
    db.flush()
    db.add(IncidentEvent(incident_id=incident.id, actor_id=user.id,
        event_type="response_workflow_triggered", message=f"Response workflow #{workflow.id} queued for approval",
        details_json=json.dumps({"workflow_id": workflow.id, "run_id": run.id,
                                 "notification_delivery": "not_sent"})))
    db.commit()
    db.refresh(run)
    return _run_read(run)


@router.get("/runs", response_model=list[ResponseRunRead])
def list_runs(db: DbSession, user: CurrentUser,
              incident_id: int | None = Query(default=None, gt=0),
              limit: int = Query(default=50, ge=1, le=100)):
    query = select(ResponseRun).where(ResponseRun.owner_id == user.id)
    if incident_id:
        query = query.where(ResponseRun.incident_id == incident_id)
    rows = db.scalars(query.order_by(ResponseRun.created_at.desc()).limit(limit)).all()
    return [_run_read(row) for row in rows]


@router.post("/runs/{run_id}/approve", response_model=ResponseRunRead)
def approve_run(run_id: int, payload: ResponseApproval, db: DbSession, user: CurrentUser):
    if user.role.value == "viewer":
        raise HTTPException(status_code=403, detail="Viewer role cannot approve response workflows")
    run = _owned_run(db, run_id, user.id)
    if run.status != "pending_approval":
        raise HTTPException(status_code=409, detail="Response run is not awaiting approval")
    run.status = "approved"
    run.approved_by_id = user.id
    run.approved_at = datetime.now(timezone.utc)
    run.updated_at = run.approved_at
    actions = json.loads(run.actions_json)
    for action in actions:
        action["status"] = "approved_for_dry_run"
    run.actions_json = json.dumps(actions)
    db.add(IncidentEvent(incident_id=run.incident_id, actor_id=user.id,
        event_type="response_workflow_approved", message=f"Response run #{run.id} approved",
        details_json=json.dumps({"run_id": run.id, "comment": payload.comment})))
    db.commit()
    db.refresh(run)
    return _run_read(run)


@router.post("/runs/{run_id}/dry-run", response_model=ResponseRunRead)
def execute_dry_run(run_id: int, payload: ResponseDryRunRequest,
                    db: DbSession, user: CurrentUser):
    if user.role.value == "viewer":
        raise HTTPException(status_code=403, detail="Viewer role cannot execute response workflows")
    run = _owned_run(db, run_id, user.id)
    if run.status != "approved":
        raise HTTPException(status_code=409, detail="Human approval is required before dry-run")
    if not payload.confirm:
        raise HTTPException(status_code=422, detail="Explicit dry-run confirmation is required")
    actions = json.loads(run.actions_json)
    result = {
        "mode": "dry_run", "message": "Workflow simulated; no production changes were made.",
        "checklist": [{"action_id": item["id"], "title": item["title"],
                       "instruction": item["description"], "status": "operator_action_required"}
                      for item in actions],
        "notification_preview": json.loads(run.escalation_json),
        "safety": {"shell_commands_run": False, "cloud_mutations_performed": False,
                   "emails_or_pages_sent": False, "human_approval_recorded": True},
    }
    run.status = "dry_run_completed"
    run.result_json = json.dumps(result)
    run.updated_at = datetime.now(timezone.utc)
    db.add(IncidentEvent(incident_id=run.incident_id, actor_id=user.id,
        event_type="response_workflow_dry_run", message=f"Response run #{run.id} dry-run completed",
        details_json=json.dumps({"run_id": run.id, "mode": "dry_run"})))
    db.commit()
    db.refresh(run)
    return _run_read(run)
