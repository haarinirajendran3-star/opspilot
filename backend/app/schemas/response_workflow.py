from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


ResponseActionId = Literal[
    "inspect_deployment", "check_service_health", "review_error_rate",
    "collect_diagnostics", "prepare_rollback_checklist",
]


class ResponseWorkflowCreate(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=8, max_length=1000)
    action_ids: list[ResponseActionId] = Field(min_length=1, max_length=5)


class ResponseWorkflowRead(BaseModel):
    id: int
    name: str
    description: str
    action_ids: list[str]
    active: bool
    created_at: datetime


class ResponseRunRead(BaseModel):
    id: int
    workflow_id: int
    incident_id: int
    status: str
    approved_by_id: int | None
    approved_at: datetime | None
    actions: list[dict]
    escalation: list[dict]
    result: dict | None
    created_at: datetime
    updated_at: datetime


class ResponseApproval(BaseModel):
    comment: str | None = Field(default=None, max_length=1000)


class ResponseDryRunRequest(BaseModel):
    confirm: bool = True
