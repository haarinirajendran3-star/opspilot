from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field, field_validator

LEVELS = {"debug", "info", "warning", "error", "critical"}

class LogCreate(BaseModel):
    application_id: int = Field(gt=0)
    service_id: int | None = Field(default=None, gt=0)
    timestamp: datetime | None = None
    severity: str = "info"
    message: str = Field(min_length=1, max_length=10000)
    logger: str | None = Field(default=None, max_length=160)
    trace_id: str | None = Field(default=None, max_length=128)
    request_id: str | None = Field(default=None, max_length=128)
    fingerprint: str | None = Field(default=None, max_length=160)
    attributes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("severity")
    @classmethod
    def valid_severity(cls, value: str) -> str:
        value = value.lower()
        if value not in LEVELS:
            raise ValueError("severity must be debug, info, warning, error, or critical")
        return value

class LogBatch(BaseModel):
    entries: list[LogCreate] = Field(min_length=1, max_length=100)

class LogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    application_id: int
    service_id: int | None
    incident_id: int | None
    timestamp: datetime
    severity: str
    message: str
    logger: str | None
    trace_id: str | None
    request_id: str | None
    classification: str
    attributes: dict[str, Any] = Field(default_factory=dict)

class LogIngestResult(BaseModel):
    accepted: int
    duplicates: int
    ids: list[int]

class CorrelationResult(BaseModel):
    incident_id: int
    matched_logs: int
    log_ids: list[int]
