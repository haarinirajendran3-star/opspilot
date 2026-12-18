def _account(client, email="logs@example.com"):
    assert client.post("/api/v1/auth/register", json={"email": email, "full_name": "Log Owner", "password": "correct-horse-battery"}).status_code == 201
    token = client.post("/api/v1/auth/login", json={"email": email, "password": "correct-horse-battery"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    app = client.post("/api/v1/applications", headers=headers, json={"name": "Orders"}).json()
    service = client.post(f"/api/v1/applications/{app['id']}/services", headers=headers, json={"name": "orders-api"}).json()
    return headers, app["id"], service["id"]


def test_ingest_search_classify_and_dedupe_logs(client):
    headers, app_id, service_id = _account(client)
    payload = {"entries": [
        {"application_id": app_id, "service_id": service_id, "severity": "error", "message": "Database connection refused", "trace_id": "trace-123", "fingerprint": "log-1", "attributes": {"region": "ap-south-1"}},
        {"application_id": app_id, "service_id": service_id, "severity": "warning", "message": "Failed login from unknown address", "fingerprint": "log-2"},
    ]}
    ingested = client.post("/api/v1/logs/ingest", headers=headers, json=payload)
    assert ingested.status_code == 202, ingested.text
    assert ingested.json()["accepted"] == 2
    duplicate = client.post("/api/v1/logs/ingest", headers=headers, json=payload)
    assert duplicate.status_code == 202
    assert duplicate.json()["duplicates"] == 2
    rows = client.get("/api/v1/logs?application_id=%s" % app_id, headers=headers)
    assert rows.status_code == 200
    assert len(rows.json()) == 2
    assert {row["classification"] for row in rows.json()} == {"error_pattern", "security_signal"}
    trace = client.get("/api/v1/logs?trace_id=trace-123", headers=headers)
    assert len(trace.json()) == 1
    assert trace.json()[0]["attributes"]["region"] == "ap-south-1"


def test_correlate_logs_to_owned_incident(client):
    headers, app_id, service_id = _account(client, "correlate@example.com")
    created = client.post("/api/v1/incidents", headers=headers, json={
        "title": "Orders database outage", "description": "Database connection refused", "severity": "sev2",
        "application_id": app_id, "service_id": service_id,
    })
    assert created.status_code == 201, created.text
    incident_id = created.json()["id"]
    ingest = client.post("/api/v1/logs/ingest", headers=headers, json={"entries": [{
        "application_id": app_id, "service_id": service_id, "severity": "error",
        "message": "connection refused while opening database pool"
    }]})
    assert ingest.status_code == 202
    result = client.post(f"/api/v1/logs/correlate/{incident_id}", headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["matched_logs"] == 1
    linked = client.get(f"/api/v1/logs?incident_id={incident_id}", headers=headers)
    assert len(linked.json()) == 1
    copilot = client.post(f"/api/v1/incidents/{incident_id}/copilot/analyze", headers=headers, json={})
    assert copilot.status_code == 200, copilot.text
    assert any("Log #" in item for item in copilot.json()["evidence_used"])


def test_log_tenant_isolation_and_validation(client):
    owner, app_id, _ = _account(client, "log-owner@example.com")
    other, _, _ = _account(client, "log-other@example.com")
    assert client.post("/api/v1/logs/ingest", headers=owner, json={"entries": [{"application_id": app_id, "message": "secret log", "severity": "error"}]}).status_code == 202
    assert client.get("/api/v1/logs", headers=other).json() == []
    assert client.post("/api/v1/logs/ingest", headers=other, json={"entries": [{"application_id": app_id, "message": "cross tenant", "severity": "info"}]}).status_code == 404
    assert client.post("/api/v1/logs/ingest", headers=owner, json={"entries": [{"application_id": app_id, "message": "bad", "severity": "verbose"}]}).status_code == 422
