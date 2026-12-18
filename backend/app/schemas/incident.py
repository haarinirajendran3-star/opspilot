from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.incident import IncidentSeverity, IncidentStatus


class IncidentCreate(BaseModel):
    title: str = Field(min_length=5, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    severity: IncidentSeverity = IncidentSeverity.SEV3
    status: IncidentStatus = IncidentStatus.OPEN
    application_id: int = Field(gt=0)
    service_id: int | None = Field(default=None, gt=0)
    assignee_id: int | None = Field(default=None, gt=0)
    source: str = Field(default="manual", min_length=2, max_length=40)
    fingerprint: str | None = Field(default=None, min_length=8, max_length=160)


class IncidentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=5, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    severity: IncidentSeverity | None = None
    root_cause: str | None = Field(default=None, max_length=10000)
    resolution_summary: str | None = Field(default=None, max_length=10000)


class IncidentAssign(BaseModel):
    assignee_id: int | None = Field(default=None, gt=0)


class IncidentResolve(BaseModel):
    resolution_summary: str = Field(min_length=10, max_length=10000)
    root_cause: str | None = Field(default=None, max_length=10000)


class IncidentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    description: str | None
    severity: IncidentSeverity
    status: IncidentStatus
    source: str
    fingerprint: str | None
    application_id: int
    service_id: int | None
    owner_id: int
    assignee_id: int | None
    root_cause: str | None
    resolution_summary: str | None
    detected_at: datetime
    acknowledged_at: datetime | None
    resolved_at: datetime | None
    closed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class IncidentCommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=10000)


class IncidentCommentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    incident_id: int
    author_id: int
    body: str
    created_at: datetime


class IncidentEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    incident_id: int
    actor_id: int | None
    event_type: str
    message: str
    details_json: str | None
    created_at: datetime


class IncidentEvidenceCreate(BaseModel):
    evidence_type: str = Field(min_length=2, max_length=40)
    source: str = Field(min_length=2, max_length=120)
    title: str = Field(min_length=2, max_length=200)
    content: str = Field(min_length=1, max_length=20000)
    external_ref: str | None = Field(default=None, max_length=500)


class IncidentEvidenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    incident_id: int
    evidence_type: str
    source: str
    title: str
    content: str
    external_ref: str | None
    created_at: datetime


class IncidentReport(BaseModel):
    incident: IncidentRead
    timeline: list[IncidentEventRead]
    comments: list[IncidentCommentRead]
    evidence: list[IncidentEvidenceRead]
    impact: str
    preventive_measures: list[str]


class CopilotAnalyzeRequest(BaseModel):
    log_excerpt: str = Field(default="", max_length=12000)


class CopilotHypothesis(BaseModel):
    hypothesis: str
    reasoning: str
    confidence: str


class CopilotSourceCitation(BaseModel):
    document_id: int
    title: str
    kind: str
    relevance_score: float


class CopilotAnalysis(BaseModel):
    incident_id: int
    summary: str
    hypotheses: list[CopilotHypothesis]
    recommended_checks: list[str]
    remediation_steps: list[str]
    confidence: str
    evidence_used: list[str]
    provider: str
    model: str
    limitations: list[str]
    source_citations: list[CopilotSourceCitation] = []
    created_at: datetime
