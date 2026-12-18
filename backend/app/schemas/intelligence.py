from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class KnowledgeDocumentCreate(BaseModel):
    title: str = Field(min_length=3, max_length=240)
    content: str = Field(min_length=20, max_length=20000)
    kind: Literal["runbook", "postmortem", "architecture", "note"] = "runbook"
    tags: list[str] = Field(default_factory=list, max_length=20)


class KnowledgeDocumentRead(BaseModel):
    id: int
    source_incident_id: int | None
    title: str
    content: str
    kind: str
    tags: list[str]
    created_at: datetime


class IntelligenceEvaluationCreate(BaseModel):
    query: str = Field(min_length=3, max_length=1000)
    relevant_document_id: int | None = Field(default=None, gt=0)
    top_k: int = Field(default=5, ge=1, le=10)


class SimilarIncidentRead(BaseModel):
    incident_id: int
    title: str
    similarity: float
    root_cause: str | None
    resolution_summary: str | None

