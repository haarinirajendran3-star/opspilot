"""Human-approved, allowlisted remediation planning.

This release intentionally supports dry-run orchestration only. It never executes
shell commands, arbitrary scripts, AWS mutations, or production changes.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.models.incident import Incident, IncidentEvent
from app.models.remediation import RemediationExecution, RemediationPlan
from app.schemas.remediation import (
    RemediationApproval, RemediationExecutionRead, RemediationExecutionRequest,
    RemediationPlanCreate, RemediationPlanRead,
)

router = APIRouter(prefix="/remediation", tags=["remediation"])

# These are review/checklist operations, not infrastructure mutation commands.
ACTION_CATALOG = {
    "inspect_deployment": {
        "title": "Inspect recent deployment",
        "description": "Review release history and identify changes correlated with incident onset.",
        "risk": "read_only",
        "requires_human": True,
    },
    "check_service_health": {
        "title": "Check service health",
        "description": "Verify health endpoint, readiness, and dependency status using trusted telemetry.",
        "risk": "read_only",
        "requires_human": True,
    },
    "review_error_rate": {
        "title": "Review error-rate signals",
        "description": "Compare error rate and latency against the pre-incident baseline and SLO.",
        "risk": "read_only",
        "requires_human": True,
    },
    "collect_diagnostics": {
        "title": "Collect diagnostic evidence",
        "description": "Collect relevant logs, traces, resource metrics, and request identifiers.",
        "risk": "read_only",
        "requires_human": True,
    },
    "prepare_rollback_checklist": {
        "title": "Prepare rollback checklist",
        "description": "Identify the last known-good release, compatibility risks, owner, and verification signals. Does not trigger rollback.",
        "risk": "change_preparation",
        "requires_human": True,
    },
}


def _owned_plan(db: DbSession, plan_id: int, owner_id: int) -> RemediationPlan:
    plan = db.scalar(select(RemediationPlan).where(
        RemediationPlan.id == plan_id, RemediationPlan.owner_id == owner_id
    ))
    if plan is None:
        raise HTTPException(status_code=404, detail="Remediation plan not found")
    return plan


def _read(plan: RemediationPlan) -> dict:
    return {
        "id": plan.id, "incident_id": plan.incident_id, "title": plan.title,
        "rationale": plan.rationale, "status": plan.status,
        "steps": json.loads(plan.steps_json), "created_by_id": plan.created_by_id,
        "approved_by_id": plan.approved_by_id, "approved_at": plan.approved_at,
        "created_at": plan.created_at, "updated_at": plan.updated_at,
    }


@router.get("/actions")
def list_remediation_actions(_: CurrentUser) -> list[dict]:
    return [{"id": key, **value} for key, value in ACTION_CATALOG.items()]


@router.post("/plans", response_model=RemediationPlanRead, status_code=status.HTTP_201_CREATED)
def create_plan(payload: RemediationPlanCreate, db: DbSession, current_user: CurrentUser):
    if current_user.role.value == "viewer":
        raise HTTPException(status_code=403, detail="Viewer role cannot create remediation plans")
    incident = db.scalar(select(Incident).where(
        Incident.id == payload.incident_id, Incident.owner_id == current_user.id
    ))
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    if len(set(payload.action_ids)) != len(payload.action_ids):
        raise HTTPException(status_code=422, detail="Duplicate action IDs are not allowed")
    steps = [
        {"id": action_id, **ACTION_CATALOG[action_id], "status": "pending"}
        for action_id in payload.action_ids
    ]
    plan = RemediationPlan(
        owner_id=current_user.id, incident_id=incident.id,
        title=payload.title or f"Remediation plan for incident #{incident.id}",
        rationale=payload.rationale, status="draft", steps_json=json.dumps(steps),
        created_by_id=current_user.id,
    )
    db.add(plan)
    db.flush()
    db.add(IncidentEvent(
        incident_id=incident.id, actor_id=current_user.id,
        event_type="remediation_plan_created", message=f"Remediation plan #{plan.id} created",
        details_json=json.dumps({"plan_id": plan.id, "actions": payload.action_ids}),
    ))
    db.commit()
    db.refresh(plan)
    return _read(plan)


@router.get("/plans", response_model=list[RemediationPlanRead])
def list_plans(db: DbSession, current_user: CurrentUser,
               incident_id: int | None = Query(default=None, gt=0),
               limit: int = Query(default=50, ge=1, le=100)):
    statement = select(RemediationPlan).where(RemediationPlan.owner_id == current_user.id)
    if incident_id:
        statement = statement.where(RemediationPlan.incident_id == incident_id)
    plans = db.scalars(statement.order_by(RemediationPlan.created_at.desc()).limit(limit)).all()
    return [_read(plan) for plan in plans]


@router.get("/plans/{plan_id}", response_model=RemediationPlanRead)
def get_plan(plan_id: int, db: DbSession, current_user: CurrentUser):
    return _read(_owned_plan(db, plan_id, current_user.id))


@router.post("/plans/{plan_id}/submit", response_model=RemediationPlanRead)
def submit_plan(plan_id: int, db: DbSession, current_user: CurrentUser):
    if current_user.role.value == "viewer":
        raise HTTPException(status_code=403, detail="Viewer role cannot submit remediation plans")
    plan = _owned_plan(db, plan_id, current_user.id)
    if plan.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft plans can be submitted")
    plan.status = "pending_approval"
    plan.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(plan)
    return _read(plan)


@router.post("/plans/{plan_id}/approve", response_model=RemediationPlanRead)
def approve_plan(plan_id: int, payload: RemediationApproval, db: DbSession, current_user: CurrentUser):
    if current_user.role.value == "viewer":
        raise HTTPException(status_code=403, detail="Viewer role cannot approve remediation plans")
    plan = _owned_plan(db, plan_id, current_user.id)
    if plan.status != "pending_approval":
        raise HTTPException(status_code=409, detail="Plan must be submitted before approval")
    plan.status = "approved"
    plan.approved_by_id = current_user.id
    plan.approved_at = datetime.now(timezone.utc)
    plan.updated_at = plan.approved_at
    db.add(IncidentEvent(
        incident_id=plan.incident_id, actor_id=current_user.id,
        event_type="remediation_plan_approved", message=f"Remediation plan #{plan.id} approved",
        details_json=json.dumps({"plan_id": plan.id, "comment": payload.comment}),
    ))
    db.commit()
    db.refresh(plan)
    return _read(plan)


@router.post("/plans/{plan_id}/execute", response_model=RemediationExecutionRead)
def execute_plan(plan_id: int, payload: RemediationExecutionRequest,
                 db: DbSession, current_user: CurrentUser):
    if current_user.role.value == "viewer":
        raise HTTPException(status_code=403, detail="Viewer role cannot execute remediation plans")
    plan = _owned_plan(db, plan_id, current_user.id)
    if plan.status != "approved":
        raise HTTPException(status_code=409, detail="A plan must be approved before execution")
    if not payload.dry_run:
        raise HTTPException(
            status_code=501,
            detail="Live remediation is disabled. Only dry-run execution is supported in this release.",
        )
    steps = json.loads(plan.steps_json)
    result = {
        "message": "Dry run completed. No infrastructure or production state was changed.",
        "executed_actions": [],
        "review_checklist": [
            {"action_id": step["id"], "title": step["title"],
             "instruction": step["description"], "status": "requires_operator"}
            for step in steps
        ],
        "safety": {"dry_run": True, "shell_commands_run": False,
                   "cloud_mutations_performed": False, "human_verification_required": True},
    }
    execution = RemediationExecution(
        plan_id=plan.id, actor_id=current_user.id, mode="dry_run",
        status="dry_run_completed", result_json=json.dumps(result),
    )
    plan.status = "dry_run_completed"
    plan.updated_at = datetime.now(timezone.utc)
    db.add(execution)
    db.add(IncidentEvent(
        incident_id=plan.incident_id, actor_id=current_user.id,
        event_type="remediation_dry_run", message=f"Remediation plan #{plan.id} dry-run completed",
        details_json=json.dumps({"plan_id": plan.id}),
    ))
    db.commit()
    db.refresh(execution)
    return {"id": execution.id, "plan_id": execution.plan_id, "mode": execution.mode,
            "status": execution.status, "result": result, "created_at": execution.created_at}


@router.get("/plans/{plan_id}/executions", response_model=list[RemediationExecutionRead])
def list_executions(plan_id: int, db: DbSession, current_user: CurrentUser):
    _owned_plan(db, plan_id, current_user.id)
    executions = db.scalars(select(RemediationExecution).where(
        RemediationExecution.plan_id == plan_id
    ).order_by(RemediationExecution.created_at.desc())).all()
    return [{"id": row.id, "plan_id": row.plan_id, "mode": row.mode,
             "status": row.status, "result": json.loads(row.result_json),
             "created_at": row.created_at} for row in executions]
