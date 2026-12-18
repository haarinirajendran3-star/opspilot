from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.models.application import Application
from app.models.service import Service
from app.schemas.application import ServiceRead

router = APIRouter(prefix="/services", tags=["services"])


@router.get("/{service_id}", response_model=ServiceRead)
def get_service(service_id: int, db: DbSession, current_user: CurrentUser) -> Service:
    service = db.scalar(select(Service).join(Application).where(Service.id == service_id, Application.owner_id == current_user.id))
    if service is None:
        raise HTTPException(status_code=404, detail="Service not found")
    return service
