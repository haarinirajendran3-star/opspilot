from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict, model_validator


class SLOCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    application_id: int = Field(gt=0)
    service_id: int = Field(gt=0)
    target_availability: float = Field(default=99.9, gt=0, le=100)
    window_days: int = Field(default=30, ge=1, le=90)
    latency_threshold_ms: float = Field(default=500, gt=0, le=600000)


class SLORead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str | None
    application_id: int
    service_id: int
    target_availability: float
    window_days: int
    latency_threshold_ms: float
    is_active: bool
    created_at: datetime


class MeasurementCreate(BaseModel):
    success: bool
    latency_ms: float = Field(ge=0, le=600000)
    recorded_at: datetime | None = None


class SLOSummary(BaseModel):
    slo: SLORead
    sample_count: int
    successful_samples: int
    availability: float | None
    p95_latency_ms: float | None
    error_budget_total_percent: float
    error_budget_consumed_percent: float | None
    error_budget_remaining_percent: float | None
    burn_rate: float | None
    status: str
    window_start: datetime
    window_end: datetime


class DependencyCreate(BaseModel):
    application_id: int = Field(gt=0)
    upstream_service_id: int = Field(gt=0)
    downstream_service_id: int = Field(gt=0)

    @model_validator(mode="after")
    def distinct_services(self):
        if self.upstream_service_id == self.downstream_service_id:
            raise ValueError("A service cannot depend on itself")
        return self


class DependencyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    application_id: int
    upstream_service_id: int
    downstream_service_id: int
    created_at: datetime
