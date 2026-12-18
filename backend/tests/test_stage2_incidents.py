from tests.test_stage1_api import login, register


def create_app(client, headers):
    response = client.post("/api/v1/applications", headers=headers, json={"name": "Checkout API", "environment": "production"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def create_incident(client, headers, application_id, **overrides):
    payload = {
        "title": "Elevated checkout API error rate",
        "description": "HTTP 500 rate exceeded the configured threshold.",
        "severity": "sev2",
        "application_id": application_id,
        **overrides,
    }
    response = client.post("/api/v1/incidents", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_incident_lifecycle_timeline_comments_evidence_and_report(client):
    register(client)
    headers = login(client)
    application_id = create_app(client, headers)
    incident = create_incident(client, headers, application_id)
    incident_id = incident["id"]
    assert incident["severity"] == "sev2"
    assert incident["status"] == "open"

    assert client.post(f"/api/v1/incidents/{incident_id}/acknowledge", headers=headers).json()["status"] == "acknowledged"
    assert client.post(f"/api/v1/incidents/{incident_id}/investigate", headers=headers).json()["status"] == "investigating"
    assert client.post(f"/api/v1/incidents/{incident_id}/identify", headers=headers).json()["status"] == "identified"
    assert client.post(f"/api/v1/incidents/{incident_id}/mitigate", headers=headers).json()["status"] == "mitigating"

    comment = client.post(f"/api/v1/incidents/{incident_id}/comments", headers=headers, json={"body": "Investigating the latest deployment."})
    assert comment.status_code == 201, comment.text
    evidence = client.post(f"/api/v1/incidents/{incident_id}/evidence", headers=headers, json={
        "evidence_type": "log", "source": "loki", "title": "HTTP 500 samples", "content": "Observed repeated upstream timeout errors."
    })
    assert evidence.status_code == 201, evidence.text

    resolved = client.post(f"/api/v1/incidents/{incident_id}/resolve", headers=headers, json={
        "root_cause": "Upstream dependency timed out after the deployment.",
        "resolution_summary": "Rolled back the deployment and verified recovery.",
    })
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "resolved"
    closed = client.post(f"/api/v1/incidents/{incident_id}/close", headers=headers)
    assert closed.status_code == 200
    assert closed.json()["status"] == "closed"

    timeline = client.get(f"/api/v1/incidents/{incident_id}/timeline", headers=headers)
    assert timeline.status_code == 200
    assert any(event["event_type"] == "status_changed" for event in timeline.json())
    report = client.get(f"/api/v1/incidents/{incident_id}/report", headers=headers)
    assert report.status_code == 200, report.text
    assert report.json()["incident"]["root_cause"].startswith("Upstream dependency")
    assert len(report.json()["evidence"]) == 1
    assert len(report.json()["comments"]) == 1


def test_incident_filters_and_idempotent_fingerprint(client):
    register(client)
    headers = login(client)
    application_id = create_app(client, headers)
    first = create_incident(client, headers, application_id, fingerprint="prom-alert-abc-123")
    duplicate = client.post("/api/v1/incidents", headers=headers, json={
        "title": "Duplicate alert should not create a second incident",
        "application_id": application_id,
        "severity": "sev1",
        "fingerprint": "prom-alert-abc-123",
    })
    assert duplicate.status_code == 200
    assert duplicate.json()["id"] == first["id"]
    filtered = client.get("/api/v1/incidents?severity=sev2&status=open", headers=headers)
    assert filtered.status_code == 200
    assert [item["id"] for item in filtered.json()] == [first["id"]]


def test_invalid_transitions_and_resource_ownership(client):
    register(client, "owner@example.com")
    owner_headers = login(client, "owner@example.com")
    application_id = create_app(client, owner_headers)
    incident = create_incident(client, owner_headers, application_id)
    incident_id = incident["id"]
    assert client.post(f"/api/v1/incidents/{incident_id}/close", headers=owner_headers).status_code == 409

    register(client, "other@example.com")
    other_headers = login(client, "other@example.com")
    assert client.get(f"/api/v1/incidents/{incident_id}", headers=other_headers).status_code == 404
    assert client.post(f"/api/v1/incidents/{incident_id}/acknowledge", headers=other_headers).status_code == 404


def test_incident_service_must_belong_to_application(client):
    register(client)
    headers = login(client)
    application_id = create_app(client, headers)
    other_app_id = create_app(client, headers)
    service = client.post(f"/api/v1/applications/{other_app_id}/services", headers=headers, json={"name": "other-service"}).json()
    response = client.post("/api/v1/incidents", headers=headers, json={
        "title": "Service ownership validation", "application_id": application_id, "service_id": service["id"]
    })
    assert response.status_code == 422


def test_assignment_and_metadata_update(client):
    register(client)
    headers = login(client)
    application_id = create_app(client, headers)
    incident = create_incident(client, headers, application_id)
    incident_id = incident["id"]
    me = client.get("/api/v1/auth/me", headers=headers).json()

    assigned = client.post(f"/api/v1/incidents/{incident_id}/assign", headers=headers, json={"assignee_id": me["id"]})
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["assignee_id"] == me["id"]

    updated = client.patch(f"/api/v1/incidents/{incident_id}", headers=headers, json={
        "title": "Checkout API elevated error rate", "severity": "sev1"
    })
    assert updated.status_code == 200, updated.text
    assert updated.json()["severity"] == "sev1"


def test_assignee_cannot_cross_user_workspace(client):
    register(client, "owner@example.com")
    owner_headers = login(client, "owner@example.com")
    app_id = create_app(client, owner_headers)
    incident = create_incident(client, owner_headers, app_id)
    register(client, "unrelated@example.com")
    unrelated_id = client.get("/api/v1/auth/me", headers=login(client, "unrelated@example.com")).json()["id"]
    response = client.post(f"/api/v1/incidents/{incident['id']}/assign", headers=owner_headers, json={"assignee_id": unrelated_id})
    assert response.status_code == 404


def test_copilot_analysis_uses_incident_evidence_and_persists_timeline(client):
    register(client)
    headers = login(client)
    application_id = create_app(client, headers)
    incident = create_incident(client, headers, application_id)
    incident_id = incident["id"]
    evidence = client.post(f"/api/v1/incidents/{incident_id}/evidence", headers=headers, json={
        "evidence_type": "log", "source": "application", "title": "Gateway timeout log",
        "content": "Repeated 502 Bad Gateway from upstream; request timeout exceeded.",
    })
    assert evidence.status_code == 201

    response = client.post(f"/api/v1/incidents/{incident_id}/copilot/analyze", headers=headers, json={
        "log_excerpt": "502 gateway error from upstream dependency"
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["incident_id"] == incident_id
    assert body["provider"] == "rules"
    assert body["hypotheses"]
    assert "HTTP 5xx" in body["summary"]
    assert "Gateway timeout log" in body["evidence_used"]
    assert body["limitations"]

    timeline = client.get(f"/api/v1/incidents/{incident_id}/timeline", headers=headers)
    assert any(event["event_type"] == "copilot_analysis" for event in timeline.json())


def test_copilot_analysis_respects_incident_workspace_ownership(client):
    register(client, "owner@example.com")
    owner_headers = login(client, "owner@example.com")
    application_id = create_app(client, owner_headers)
    incident = create_incident(client, owner_headers, application_id)

    register(client, "stranger@example.com")
    stranger_headers = login(client, "stranger@example.com")
    response = client.post(f"/api/v1/incidents/{incident['id']}/copilot/analyze", headers=stranger_headers, json={})
    assert response.status_code == 404


def test_copilot_retrieves_latency_runbook_from_supplied_logs(client):
    register(client)
    headers = login(client)
    application_id = create_app(client, headers)
    incident = create_incident(client, headers, application_id, title="Checkout requests are slow", description="p99 latency and timeout errors are increasing")
    response = client.post(f"/api/v1/incidents/{incident['id']}/copilot/analyze", headers=headers, json={
        "log_excerpt": "request timeout; p95 response time increased"
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert "latency" in body["summary"].lower()
    assert any("p50" in check.lower() or "p95" in check.lower() for check in body["recommended_checks"])
    assert body["provider"] == "rules"


def test_copilot_requires_authentication(client):
    response = client.post("/api/v1/incidents/1/copilot/analyze", json={})
    assert response.status_code == 401
