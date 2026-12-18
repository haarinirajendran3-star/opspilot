from app.models.remediation import RemediationExecution, RemediationPlan


def register_login(client, email="remediator@example.com"):
    payload = {"email": email, "full_name": "Remediation Engineer", "password": "correct-horse-battery-staple"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    token = client.post("/api/v1/auth/login", json={"email": email, "password": payload["password"]}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def create_incident(client, headers):
    app = client.post("/api/v1/applications", headers=headers, json={"name": "Payments API"})
    assert app.status_code == 201, app.text
    incident = client.post("/api/v1/incidents", headers=headers, json={
        "title": "Elevated HTTP 503 errors", "description": "Payments API returning 503",
        "application_id": app.json()["id"], "severity": "sev2",
    })
    assert incident.status_code == 201, incident.text
    return incident.json()["id"]


def test_remediation_actions_are_allowlisted(client):
    headers = register_login(client)
    response = client.get("/api/v1/remediation/actions", headers=headers)
    assert response.status_code == 200
    assert {row["id"] for row in response.json()} == {
        "inspect_deployment", "check_service_health", "review_error_rate",
        "collect_diagnostics", "prepare_rollback_checklist",
    }
    assert all(row["risk"] in {"read_only", "change_preparation"} for row in response.json())


def test_plan_requires_owned_incident_and_valid_actions(client):
    headers = register_login(client)
    response = client.post("/api/v1/remediation/plans", headers=headers, json={
        "incident_id": 999, "action_ids": ["check_service_health"], "rationale": "Check availability and dependencies"
    })
    assert response.status_code == 404
    incident_id = create_incident(client, headers)
    response = client.post("/api/v1/remediation/plans", headers=headers, json={
        "incident_id": incident_id, "action_ids": ["run_arbitrary_shell"], "rationale": "Try an unsafe operation"
    })
    assert response.status_code == 422


def test_approval_required_before_dry_run_and_live_execution_disabled(client):
    headers = register_login(client)
    incident_id = create_incident(client, headers)
    plan = client.post("/api/v1/remediation/plans", headers=headers, json={
        "incident_id": incident_id,
        "action_ids": ["inspect_deployment", "check_service_health"],
        "rationale": "Validate whether the latest release correlates with elevated errors.",
    })
    assert plan.status_code == 201, plan.text
    plan_id = plan.json()["id"]
    assert client.post(f"/api/v1/remediation/plans/{plan_id}/execute", headers=headers, json={"dry_run": True}).status_code == 409
    assert client.post(f"/api/v1/remediation/plans/{plan_id}/submit", headers=headers).status_code == 200
    approved = client.post(f"/api/v1/remediation/plans/{plan_id}/approve", headers=headers, json={"comment": "Reviewed"})
    assert approved.status_code == 200, approved.text
    live = client.post(f"/api/v1/remediation/plans/{plan_id}/execute", headers=headers, json={"dry_run": False})
    assert live.status_code == 501
    dry_run = client.post(f"/api/v1/remediation/plans/{plan_id}/execute", headers=headers, json={"dry_run": True})
    assert dry_run.status_code == 200, dry_run.text
    body = dry_run.json()
    assert body["status"] == "dry_run_completed"
    assert body["result"]["safety"]["shell_commands_run"] is False
    assert body["result"]["safety"]["cloud_mutations_performed"] is False
    assert len(body["result"]["review_checklist"]) == 2
    history = client.get(f"/api/v1/remediation/plans/{plan_id}/executions", headers=headers)
    assert history.status_code == 200
    assert len(history.json()) == 1


def test_remediation_plan_isolation_between_users(client):
    first = register_login(client, "first-remediate@example.com")
    incident_id = create_incident(client, first)
    plan = client.post("/api/v1/remediation/plans", headers=first, json={
        "incident_id": incident_id, "action_ids": ["collect_diagnostics"],
        "rationale": "Gather traces and logs to identify the affected request path.",
    }).json()
    second = register_login(client, "second-remediate@example.com")
    assert client.get(f"/api/v1/remediation/plans/{plan['id']}", headers=second).status_code == 404


def test_viewer_cannot_create_or_approve_plans(client):
    headers = register_login(client, "viewer-remediate@example.com")
    from sqlalchemy import select
    from app.models.user import User, UserRole
    with client.app.state.test_session_factory() as db:
        user = db.scalar(select(User).where(User.email == "viewer-remediate@example.com"))
        user.role = UserRole.VIEWER
        db.commit()
    token = client.post("/api/v1/auth/login", json={
        "email": "viewer-remediate@example.com", "password": "correct-horse-battery-staple"
    }).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/v1/remediation/plans", headers=headers, json={
        "incident_id": 1, "action_ids": ["check_service_health"], "rationale": "Viewer should not be allowed"
    }).status_code == 403
