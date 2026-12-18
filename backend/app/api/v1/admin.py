from datetime import datetime

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession
from app.api.security import require_admin
from app.models.audit_log import AuditLog
from app.models.user import User, UserRole

router = APIRouter(prefix="/admin", tags=["administration"])


class UserAdminUpdate(BaseModel):
    role: UserRole | None = None
    is_active: bool | None = None


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    owner_id: int | None
    action: str
    resource: str
    status_code: int
    ip_address: str | None
    user_agent: str | None
    created_at: datetime


@router.get("/users")
def list_users(db: DbSession, actor: CurrentUser, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    require_admin(actor)
    users = db.scalars(select(User).order_by(User.created_at.desc()).offset(offset).limit(limit)).all()
    return [{"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role, "is_active": u.is_active, "created_at": u.created_at} for u in users]


@router.patch("/users/{user_id}")
def update_user(user_id: int, payload: UserAdminUpdate, db: DbSession, actor: CurrentUser):
    require_admin(actor)
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    updates = payload.model_dump(exclude_unset=True)
    if any(value is None for value in updates.values()):
        raise HTTPException(status_code=422, detail="Role and is_active cannot be null")
    if not updates:
        raise HTTPException(status_code=422, detail="Provide role or is_active")
    demoting_or_disabling = updates.get("is_active") is False or updates.get("role", target.role) != UserRole.ADMIN
    if target.id == actor.id and demoting_or_disabling:
        raise HTTPException(status_code=409, detail="You cannot deactivate or demote your own administrator account")
    if demoting_or_disabling and target.role == UserRole.ADMIN and target.is_active:
        active_admins = db.scalar(select(func.count()).select_from(User).where(User.role == UserRole.ADMIN, User.is_active.is_(True))) or 0
        if active_admins <= 1:
            raise HTTPException(status_code=409, detail="Cannot remove the last active administrator")
    for key, value in updates.items():
        setattr(target, key, value)
    db.commit()
    db.refresh(target)
    return {"id": target.id, "email": target.email, "full_name": target.full_name, "role": target.role, "is_active": target.is_active}


@router.get("/audit-logs", response_model=list[AuditLogRead])
def list_audit_logs(db: DbSession, actor: CurrentUser, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    require_admin(actor)
    return list(db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).offset(offset).limit(limit)).all())
