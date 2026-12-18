from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from app.api.deps import CurrentUser, DbSession
from app.api.security import require_writer
from app.models.application import Application
from app.models.service import Service
from app.models.slo import ServiceLevelObjective, SLOMeasurement, ServiceDependency
from app.schemas.slo import SLOCreate, SLORead, MeasurementCreate, SLOSummary, DependencyCreate, DependencyRead

router = APIRouter(tags=["reliability"])


def _require_writer(user):
    require_writer(user)


def _owned_slo(db, slo_id, user_id):
    item = db.scalar(select(ServiceLevelObjective).where(ServiceLevelObjective.id == slo_id, ServiceLevelObjective.owner_id == user_id))
    if item is None:
        raise HTTPException(status_code=404, detail="SLO not found")
    return item


def _summary(db, slo):
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=slo.window_days)
    rows = list(db.scalars(select(SLOMeasurement).where(SLOMeasurement.slo_id == slo.id, SLOMeasurement.recorded_at >= start, SLOMeasurement.recorded_at <= now).order_by(SLOMeasurement.recorded_at)).all())
    count = len(rows)
    good = sum(1 for row in rows if row.success)
    availability = (good / count * 100) if count else None
    allowed_error = max(1e-9, 100 - slo.target_availability)
    consumed = ((100 - availability) / allowed_error * 100) if availability is not None else None
    remaining = max(0.0, 100 - consumed) if consumed is not None else None
    observed_error = 100 - availability if availability is not None else None
    burn = observed_error / allowed_error if observed_error is not None else None
    latencies = sorted(row.latency_ms for row in rows)
    p95 = latencies[min(len(latencies) - 1, max(0, int(0.95 * len(latencies))))] if latencies else None
    if not count:
        status_value = "no_data"
    elif availability < slo.target_availability:
        status_value = "breached"
    elif (burn is not None and burn >= 0.5) or (p95 is not None and p95 > slo.latency_threshold_ms):
        status_value = "at_risk"
    else:
        status_value = "healthy"
    return SLOSummary(slo=SLORead.model_validate(slo), sample_count=count, successful_samples=good, availability=availability, p95_latency_ms=p95, error_budget_total_percent=allowed_error, error_budget_consumed_percent=consumed, error_budget_remaining_percent=remaining, burn_rate=burn, status=status_value, window_start=start, window_end=now)


@router.post("/slos", response_model=SLORead, status_code=status.HTTP_201_CREATED)
def create_slo(payload: SLOCreate, db: DbSession, user: CurrentUser):
    _require_writer(user)
    app = db.scalar(select(Application).where(Application.id == payload.application_id, Application.owner_id == user.id))
    service = db.scalar(select(Service).where(Service.id == payload.service_id, Service.application_id == payload.application_id))
    if app is None or service is None:
        raise HTTPException(status_code=404, detail="Application or service not found in your workspace")
    duplicate = db.scalar(select(ServiceLevelObjective).where(ServiceLevelObjective.owner_id == user.id, ServiceLevelObjective.service_id == payload.service_id, ServiceLevelObjective.name == payload.name))
    if duplicate:
        raise HTTPException(status_code=409, detail="An SLO with this name already exists for the service")
    item = ServiceLevelObjective(**payload.model_dump(), owner_id=user.id)
    db.add(item)
    db.commit(); db.refresh(item)
    return item


@router.get("/slos", response_model=list[SLORead])
def list_slos(db: DbSession, user: CurrentUser, application_id: int | None = Query(default=None, gt=0)):
    q = select(ServiceLevelObjective).where(ServiceLevelObjective.owner_id == user.id)
    if application_id: q = q.where(ServiceLevelObjective.application_id == application_id)
    return list(db.scalars(q.order_by(ServiceLevelObjective.created_at.desc())).all())


@router.get("/slos/{slo_id}/summary", response_model=SLOSummary)
def get_slo_summary(slo_id: int, db: DbSession, user: CurrentUser):
    return _summary(db, _owned_slo(db, slo_id, user.id))


@router.post("/slos/{slo_id}/measurements", status_code=status.HTTP_201_CREATED)
def record_measurement(slo_id: int, payload: MeasurementCreate, db: DbSession, user: CurrentUser):
    _require_writer(user)
    slo = _owned_slo(db, slo_id, user.id)
    recorded_at = payload.recorded_at or datetime.now(timezone.utc)
    if recorded_at.tzinfo is None: recorded_at = recorded_at.replace(tzinfo=timezone.utc)
    if recorded_at > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise HTTPException(status_code=422, detail="Measurement timestamp cannot be in the future")
    row = SLOMeasurement(slo_id=slo.id, success=payload.success, latency_ms=payload.latency_ms, recorded_at=recorded_at)
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "slo_id": row.slo_id, "recorded_at": row.recorded_at}


@router.post("/service-dependencies", response_model=DependencyRead, status_code=status.HTTP_201_CREATED)
def create_dependency(payload: DependencyCreate, db: DbSession, user: CurrentUser):
    _require_writer(user)
    app = db.scalar(select(Application).where(Application.id == payload.application_id, Application.owner_id == user.id))
    if app is None: raise HTTPException(status_code=404, detail="Application not found")
    ids = {payload.upstream_service_id, payload.downstream_service_id}
    services = list(db.scalars(select(Service).where(Service.application_id == app.id, Service.id.in_(ids))).all())
    if len(services) != 2: raise HTTPException(status_code=404, detail="Both services must belong to this application")
    if db.scalar(select(ServiceDependency).where(ServiceDependency.upstream_service_id == payload.upstream_service_id, ServiceDependency.downstream_service_id == payload.downstream_service_id)):
        raise HTTPException(status_code=409, detail="Dependency already exists")
    # Adding A -> B is invalid if B already reaches A; keep the dependency graph acyclic.
    edges = db.scalars(select(ServiceDependency).where(ServiceDependency.application_id == app.id, ServiceDependency.owner_id == user.id)).all()
    graph: dict[int, list[int]] = {}
    for edge in edges:
        graph.setdefault(edge.upstream_service_id, []).append(edge.downstream_service_id)
    pending = [payload.downstream_service_id]
    visited: set[int] = set()
    while pending:
        node = pending.pop()
        if node == payload.upstream_service_id:
            raise HTTPException(status_code=409, detail="Dependency would create a cycle")
        if node not in visited:
            visited.add(node)
            pending.extend(graph.get(node, []))
    edge = ServiceDependency(**payload.model_dump(), owner_id=user.id)
    db.add(edge); db.commit(); db.refresh(edge)
    return edge


@router.get("/service-dependencies", response_model=list[DependencyRead])
def list_dependencies(db: DbSession, user: CurrentUser, application_id: int = Query(gt=0)):
    return list(db.scalars(select(ServiceDependency).where(ServiceDependency.owner_id == user.id, ServiceDependency.application_id == application_id)).all())
