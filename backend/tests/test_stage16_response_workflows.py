from app.models.user import User, UserRole
from sqlalchemy import select


def register(client, email):
    password = "correct-horse-battery-staple"
    assert client.post("/api/v1/auth/register", json={
        "email": email, "full_name": "Response Operator", "password": password,
    }).status_code == 201
    token = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def incident(client, headers):
    app = client.post("/api/v1/applications", headers=headers, json={"name": "Checkout"})
    assert app.status_code == 201, app.text
    response = client.post("/api/v1/incidents", headers=headers, json={
        "title": "Checkout errors elevated", "description": "HTTP 503 errors from checkout API",
        "application_id": app.json()["id"], "severity": "sev1",
    })
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_workflow_requires_approval_and_only_simulates_actions(client):
    headers = register(client, "workflow-operator@example.com")
    incident_id = incident(client, headers)
    workflow = client.post("/api/v1/response/workflows", headers=headers, json={
        "name": "SEV1 first response", "description": "Collect evidence and inspect service health.",
        "action_ids": ["check_service_health", "collect_diagnostics"],
    })
    assert workflow.status_code == 201, workflow.text
    triggered = client.post(f"/api/v1/response/incidents/{incident_id}/trigger?workflow_id={workflow.json()['id']}", headers=headers)
    assert triggered.status_code == 201, triggered.text
    run = triggered.json()
    assert run["status"] == "pending_approval"
    assert run["escalation"][0]["target"] == "on_call_engineer"
    assert client.post(f"/api/v1/response/runs/{run['id']}/dry-run", headers=headers, json={"confirm": True}).status_code == 409
    approved = client.post(f"/api/v1/response/runs/{run['id']}/approve", headers=headers, json={"comment": "Reviewed response steps"})
    assert approved.status_code == 200, approved.text
    simulated = client.post(f"/api/v1/response/runs/{run['id']}/dry-run", headers=headers, json={"confirm": True})
    assert simulated.status_code == 200, simulated.text
    result = simulated.json()["result"]
    assert result["safety"] == {
        "shell_commands_run": False, "cloud_mutations_performed": False,
        "emails_or_pages_sent": False, "human_approval_recorded": True,
    }
    assert len(result["checklist"]) == 2
    assert client.get("/api/v1/response/runs", headers=headers).json()[0]["status"] == "dry_run_completed"


def test_response_workflows_are_workspace_isolated(client):
    first = register(client, "workflow-first@example.com")
    second = register(client, "workflow-second@example.com")
    workflow = client.post("/api/v1/response/workflows", headers=first, json={
        "name": "Standard response", "description": "Inspect service and collect diagnostics.",
        "action_ids": ["collect_diagnostics"],
    })
    assert workflow.status_code == 201
    assert client.get("/api/v1/response/workflows", headers=second).json() == []
    other_incident_id = incident(client, second)
    assert client.post(f"/api/v1/response/incidents/{other_incident_id}/trigger?workflow_id={workflow.json()['id']}", headers=second).status_code == 404


def test_viewer_cannot_create_or_trigger_response_workflows(client):
    headers = register(client, "workflow-viewer@example.com")
    with client.app.state.test_session_factory() as db:
        user = db.scalar(select(User).where(User.email == "workflow-viewer@example.com"))
        user.role = UserRole.VIEWER
        db.commit()
    token = client.post("/api/v1/auth/login", json={
        "email": "workflow-viewer@example.com", "password": "correct-horse-battery-staple",
    }).json()["access_token"]
    viewer = {"Authorization": f"Bearer {token}"}
    response = client.post("/api/v1/response/workflows", headers=viewer, json={
        "name": "Viewer workflow", "description": "Should not be allowed to create this.",
        "action_ids": ["check_service_health"],
    })
    assert response.status_code == 403


def test_workflow_rejects_duplicate_or_unknown_actions(client):
    headers = register(client, "workflow-validation@example.com")
    duplicate = client.post("/api/v1/response/workflows", headers=headers, json={
        "name": "Duplicate action", "description": "Testing duplicate action validation.",
        "action_ids": ["check_service_health", "check_service_health"],
    })
    assert duplicate.status_code == 422
    unknown = client.post("/api/v1/response/workflows", headers=headers, json={
        "name": "Unknown action", "description": "Testing unknown action validation.",
        "action_ids": ["restart_production_database"],
    })
    assert unknown.status_code == 422
