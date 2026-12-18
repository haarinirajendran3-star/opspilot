from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


ActionId = Literal[
    "inspect_deployment", "check_service_health", "review_error_rate",
    "collect_diagnostics", "prepare_rollback_checklist",
]


class RemediationPlanCreate(BaseModel):
    incident_id: int = Field(gt=0)
    action_ids: list[ActionId] = Field(min_length=1, max_length=5)
    title: str | None = Field(default=None, max_length=200)
    rationale: str = Field(min_length=8, max_length=4000)


class RemediationPlanRead(BaseModel):
    id: int
    incident_id: int
    title: str
    rationale: str
    status: str
    steps: list[dict]
    created_by_id: int
    approved_by_id: int | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class RemediationApproval(BaseModel):
    comment: str | None = Field(default=None, max_length=1000)


class RemediationExecutionRequest(BaseModel):
    dry_run: bool = True


class RemediationExecutionRead(BaseModel):
    id: int
    plan_id: int
    mode: str
    status: str
    result: dict
    created_at: datetime
