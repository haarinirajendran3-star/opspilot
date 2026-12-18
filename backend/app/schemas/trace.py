from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field, field_validator, model_validator

_HEX = set("0123456789abcdef")

class SpanCreate(BaseModel):
    application_id: int = Field(gt=0)
    service_id: int | None = Field(default=None, gt=0)
    trace_id: str = Field(min_length=32, max_length=32)
    span_id: str = Field(min_length=16, max_length=16)
    parent_span_id: str | None = Field(default=None, min_length=16, max_length=16)
    name: str = Field(min_length=1, max_length=200)
    kind: str = Field(default="internal", pattern="^(internal|server|client|producer|consumer)$")
    start_time: datetime
    end_time: datetime
    status: str = Field(default="ok", pattern="^(ok|error|unset)$")
    attributes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("trace_id")
    @classmethod
    def valid_trace_id(cls, value: str) -> str:
        value = value.lower()
        if any(c not in _HEX for c in value) or value == "0" * 32:
            raise ValueError("trace_id must be 32 non-zero hexadecimal characters")
        return value

    @field_validator("span_id", "parent_span_id")
    @classmethod
    def valid_span_id(cls, value: str | None) -> str | None:
        if value is not None:
            value = value.lower()
            if any(c not in _HEX for c in value) or value == "0" * 16:
                raise ValueError("span IDs must be 16 non-zero hexadecimal characters")
        return value

    @model_validator(mode="after")
    def valid_time_range(self):
        if self.end_time < self.start_time:
            raise ValueError("end_time must be at or after start_time")
        if (self.end_time - self.start_time).total_seconds() > 86400:
            raise ValueError("span duration cannot exceed 24 hours")
        return self

class SpanBatch(BaseModel):
    spans: list[SpanCreate] = Field(min_length=1, max_length=100)

class SpanRead(BaseModel):
    id: int
    application_id: int
    service_id: int | None
    incident_id: int | None
    trace_id: str
    span_id: str
    parent_span_id: str | None
    name: str
    kind: str
    start_time: datetime
    end_time: datetime
    duration_ms: float
    status: str
    attributes: dict[str, Any] = Field(default_factory=dict)

class SpanIngestResult(BaseModel):
    accepted: int
    duplicates: int
    ids: list[int]

class TraceCorrelationResult(BaseModel):
    incident_id: int
    matched_spans: int
    trace_ids: list[str]
