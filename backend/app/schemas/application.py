from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from app.models.application import ApplicationStatus
from app.models.service import ServiceStatus


class ApplicationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    environment: str = Field(default="development", min_length=2, max_length=40)
    base_url: HttpUrl | None = None


class ApplicationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    environment: str | None = Field(default=None, min_length=2, max_length=40)
    base_url: HttpUrl | None = None
    status: ApplicationStatus | None = None


class ApplicationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str | None
    environment: str
    base_url: str | None
    status: ApplicationStatus
    owner_id: int
    created_at: datetime
    updated_at: datetime


class ServiceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    service_type: str = Field(default="api", min_length=2, max_length=60)
    endpoint: HttpUrl | None = None


class ServiceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    service_type: str
    endpoint: str | None
    status: ServiceStatus
    application_id: int
    created_at: datetime
