from datetime import datetime, timedelta, timezone


def _account(client, email="trace-owner@example.com"):
    assert client.post("/api/v1/auth/register", json={"email": email, "full_name": "Trace Owner", "password": "correct-horse-battery"}).status_code == 201
    token = client.post("/api/v1/auth/login", json={"email": email, "password": "correct-horse-battery"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    app = client.post("/api/v1/applications", headers=headers, json={"name": "Checkout"}).json()
    service = client.post(f"/api/v1/applications/{app['id']}/services", headers=headers, json={"name": "checkout-api"}).json()
    return headers, app["id"], service["id"]


def _span(app_id, service_id, trace_id, span_id, parent_id, name, start, duration, status="ok"):
    return {"application_id": app_id, "service_id": service_id, "trace_id": trace_id,
            "span_id": span_id, "parent_span_id": parent_id, "name": name,
            "kind": "server", "start_time": start.isoformat(),
            "end_time": (start + timedelta(milliseconds=duration)).isoformat(),
            "status": status, "attributes": {"http.method": "GET"}}


def test_trace_context_propagation_and_request_id(client):
    first = client.get("/health", headers={"x-request-id": "checkout-request-42"})
    assert first.status_code == 200
    assert first.headers["x-request-id"] == "checkout-request-42"
    traceparent = first.headers["traceparent"]
    assert traceparent.startswith("00-")
    assert len(traceparent.split("-")) == 4
    second = client.get("/health", headers={"traceparent": traceparent, "x-request-id": "bad id"})
    assert second.headers["traceparent"].split("-")[1] == traceparent.split("-")[1]
    assert second.headers["traceparent"].split("-")[2] != traceparent.split("-")[2]
    assert second.headers["x-request-id"] != "bad id"


def test_ingest_trace_search_slow_span_and_dedupe(client):
    headers, app_id, service_id = _account(client)
    trace_id = "a" * 32
    now = datetime.now(timezone.utc)
    payload = {"spans": [
        _span(app_id, service_id, trace_id, "b" * 16, None, "GET /checkout", now, 800, "error"),
        _span(app_id, service_id, trace_id, "c" * 16, "b" * 16, "SELECT orders", now + timedelta(milliseconds=10), 720),
    ]}
    result = client.post("/api/v1/traces/spans", headers=headers, json=payload)
    assert result.status_code == 202, result.text
    assert result.json()["accepted"] == 2
    duplicate = client.post("/api/v1/traces/spans", headers=headers, json=payload)
    assert duplicate.json()["duplicates"] == 2
    trace = client.get(f"/api/v1/traces/{trace_id}", headers=headers)
    assert trace.status_code == 200
    assert len(trace.json()) == 2
    assert trace.json()[0]["duration_ms"] == 800
    slow = client.get("/api/v1/traces/analysis/slow?threshold_ms=500", headers=headers)
    assert slow.status_code == 200
    assert len(slow.json()) == 2


def test_correlate_trace_with_incident_and_tenant_isolation(client):
    headers, app_id, service_id = _account(client, "trace-correlate@example.com")
    incident = client.post("/api/v1/incidents", headers=headers, json={
        "title": "Checkout latency", "description": "Requests timing out", "severity": "sev2",
        "application_id": app_id, "service_id": service_id,
    })
    assert incident.status_code == 201, incident.text
    incident_id = incident.json()["id"]
    start = datetime.now(timezone.utc)
    trace_id = "d" * 32
    span = _span(app_id, service_id, trace_id, "e" * 16, None, "POST /checkout", start, 1500, "error")
    assert client.post("/api/v1/traces/spans", headers=headers, json={"spans": [span]}).status_code == 202
    result = client.post(f"/api/v1/traces/correlate/{incident_id}", headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["matched_spans"] == 1
    copilot = client.post(f"/api/v1/incidents/{incident_id}/copilot/analyze", headers=headers, json={})
    assert copilot.status_code == 200, copilot.text
    assert any("Span #" in item for item in copilot.json()["evidence_used"])
    other, _, _ = _account(client, "trace-other@example.com")
    assert client.get(f"/api/v1/traces/{trace_id}", headers=other).json() == []
    assert client.post(f"/api/v1/traces/correlate/{incident_id}", headers=other).status_code == 404


def test_trace_validation_rejects_zero_ids_and_bad_duration(client):
    headers, app_id, service_id = _account(client, "trace-validation@example.com")
    now = datetime.now(timezone.utc)
    invalid = _span(app_id, service_id, "0" * 32, "f" * 16, None, "invalid", now, 10)
    assert client.post("/api/v1/traces/spans", headers=headers, json={"spans": [invalid]}).status_code == 422
    invalid = _span(app_id, service_id, "1" * 32, "2" * 16, None, "invalid", now, 10)
    invalid["end_time"] = (now - timedelta(seconds=1)).isoformat()
    assert client.post("/api/v1/traces/spans", headers=headers, json={"spans": [invalid]}).status_code == 422
