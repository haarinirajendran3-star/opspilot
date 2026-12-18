from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.api.security import require_writer
from app.models.application import Application
from app.models.service import Service
from app.schemas.application import ApplicationCreate, ApplicationRead, ApplicationUpdate, ServiceCreate, ServiceRead

router = APIRouter(prefix="/applications", tags=["applications"])


def _owned_application(db: DbSession, application_id: int, owner_id: int) -> Application:
    app = db.scalar(select(Application).where(Application.id == application_id, Application.owner_id == owner_id))
    if app is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return app


@router.post("", response_model=ApplicationRead, status_code=status.HTTP_201_CREATED)
def create_application(payload: ApplicationCreate, db: DbSession, current_user: CurrentUser) -> Application:
    require_writer(current_user)
    app = Application(**payload.model_dump(mode="json"), owner_id=current_user.id)
    db.add(app)
    db.commit()
    db.refresh(app)
    return app


@router.get("", response_model=list[ApplicationRead])
def list_applications(db: DbSession, current_user: CurrentUser, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)) -> list[Application]:
    statement = select(Application).where(Application.owner_id == current_user.id).order_by(Application.created_at.desc()).offset(offset).limit(limit)
    return list(db.scalars(statement).all())


@router.get("/{application_id}", response_model=ApplicationRead)
def get_application(application_id: int, db: DbSession, current_user: CurrentUser) -> Application:
    return _owned_application(db, application_id, current_user.id)


@router.patch("/{application_id}", response_model=ApplicationRead)
def update_application(application_id: int, payload: ApplicationUpdate, db: DbSession, current_user: CurrentUser) -> Application:
    require_writer(current_user)
    app = _owned_application(db, application_id, current_user.id)
    for key, value in payload.model_dump(exclude_unset=True, mode="json").items():
        setattr(app, key, value)
    db.commit()
    db.refresh(app)
    return app


@router.delete("/{application_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_application(application_id: int, db: DbSession, current_user: CurrentUser) -> Response:
    require_writer(current_user)
    app = _owned_application(db, application_id, current_user.id)
    db.delete(app)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{application_id}/services", response_model=ServiceRead, status_code=status.HTTP_201_CREATED)
def create_service(application_id: int, payload: ServiceCreate, db: DbSession, current_user: CurrentUser) -> Service:
    require_writer(current_user)
    _owned_application(db, application_id, current_user.id)
    service = Service(**payload.model_dump(mode="json"), application_id=application_id)
    db.add(service)
    db.commit()
    db.refresh(service)
    return service


@router.get("/{application_id}/services", response_model=list[ServiceRead])
def list_services(application_id: int, db: DbSession, current_user: CurrentUser) -> list[Service]:
    _owned_application(db, application_id, current_user.id)
    return list(db.scalars(select(Service).where(Service.application_id == application_id).order_by(Service.name)).all())
