from sqlalchemy import select

from app.models.audit_log import AuditLog
from app.models.user import User, UserRole
from app.security_middleware import SlidingWindowLimiter


def register_and_login(client, email):
    response = client.post("/api/v1/auth/register", json={
        "email": email, "full_name": "Security Test", "password": "correct-horse-battery-staple"
    })
    assert response.status_code == 201, response.text
    response = client.post("/api/v1/auth/login", json={
        "email": email, "password": "correct-horse-battery-staple"
    })
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_mutating_api_request_creates_audit_event_and_security_headers(client):
    token = register_and_login(client, "audit@example.com")
    response = client.post("/api/v1/applications", headers=auth(token), json={
        "name": "Audit Test", "description": "Verify security audit trail"
    })
    assert response.status_code == 201, response.text
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    with client.app.state.test_session_factory() as db:
        event = db.scalar(select(AuditLog).where(AuditLog.resource == "/api/v1/applications"))
        assert event is not None
        assert event.owner_id == 1
        assert event.action == "POST"
        assert event.status_code == 201


def test_non_admin_cannot_read_audit_logs(client):
    token = register_and_login(client, "engineer@example.com")
    response = client.get("/api/v1/admin/audit-logs", headers=auth(token))
    assert response.status_code == 403


def test_viewer_is_read_only_for_application_mutations(client):
    token = register_and_login(client, "viewer@example.com")
    with client.app.state.test_session_factory() as db:
        user = db.scalar(select(User).where(User.email == "viewer@example.com"))
        user.role = UserRole.VIEWER
        db.commit()
    token = client.post("/api/v1/auth/login", json={
        "email": "viewer@example.com", "password": "correct-horse-battery-staple"
    }).json()["access_token"]
    response = client.post("/api/v1/applications", headers=auth(token), json={"name": "Forbidden"})
    assert response.status_code == 403


def test_admin_can_list_users_but_cannot_demote_self(client):
    token = register_and_login(client, "admin@example.com")
    with client.app.state.test_session_factory() as db:
        user = db.scalar(select(User).where(User.email == "admin@example.com"))
        user.role = UserRole.ADMIN
        db.commit()
        user_id = user.id
    response = client.get("/api/v1/admin/users", headers=auth(token))
    assert response.status_code == 200
    assert any(row["email"] == "admin@example.com" for row in response.json())
    response = client.patch(f"/api/v1/admin/users/{user_id}", headers=auth(token), json={"role": "engineer"})
    assert response.status_code == 409


def test_sliding_window_limiter_enforces_and_expires_requests():
    limiter = SlidingWindowLimiter()
    assert limiter.allow("client", 2)[0] is True
    assert limiter.allow("client", 2)[0] is True
    allowed, retry_after = limiter.allow("client", 2)
    assert allowed is False
    assert retry_after >= 1
    limiter.clear()
    assert limiter.allow("client", 2)[0] is True


def test_last_active_admin_cannot_be_removed(client):
    token = register_and_login(client, "sole-admin@example.com")
    with client.app.state.test_session_factory() as db:
        user = db.scalar(select(User).where(User.email == "sole-admin@example.com"))
        user.role = UserRole.ADMIN
        db.commit()
        user_id = user.id
    response = client.patch(f"/api/v1/admin/users/{user_id}", headers=auth(token), json={"is_active": False})
    assert response.status_code == 409


def test_authentication_route_is_rate_limited(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "rate_limit_auth_per_minute", 2)
    payload = {"email": "missing@example.com", "password": "not-the-password"}
    assert client.post("/api/v1/auth/login", json=payload).status_code == 401
    assert client.post("/api/v1/auth/login", json=payload).status_code == 401
    response = client.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) >= 1
    assert response.headers["x-content-type-options"] == "nosniff"


def test_failed_login_is_recorded_without_credentials(client):
    response = client.post("/api/v1/auth/login", json={
        "email": "nobody@example.com", "password": "incorrect-password"
    })
    assert response.status_code == 401
    with client.app.state.test_session_factory() as db:
        event = db.scalar(select(AuditLog).where(AuditLog.resource == "/api/v1/auth/login"))
        assert event is not None
        assert event.owner_id is None
        assert event.status_code == 401
        assert not hasattr(event, "password")
