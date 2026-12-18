def _setup(client, email="slo@example.com"):
    reg = client.post("/api/v1/auth/register", json={"email": email, "full_name": "Reliability Owner", "password": "correct-horse-battery"})
    assert reg.status_code == 201, reg.text
    token = client.post("/api/v1/auth/login", json={"email": email, "password": "correct-horse-battery"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    app = client.post("/api/v1/applications", headers=headers, json={"name": "Payments"}).json()
    service = client.post(f"/api/v1/applications/{app['id']}/services", headers=headers, json={"name": "payments-api"})
    assert service.status_code == 201, service.text
    return headers, app["id"], service.json()["id"]


def test_slo_budget_and_latency_summary(client):
    headers, app_id, service_id = _setup(client)
    created = client.post("/api/v1/slos", headers=headers, json={"name": "Checkout availability", "application_id": app_id, "service_id": service_id, "target_availability": 99.0, "window_days": 30, "latency_threshold_ms": 400})
    assert created.status_code == 201, created.text
    slo_id = created.json()["id"]
    for success, latency in [(True, 100), (True, 200), (False, 900), (True, 300)]:
        result = client.post(f"/api/v1/slos/{slo_id}/measurements", headers=headers, json={"success": success, "latency_ms": latency})
        assert result.status_code == 201, result.text
    summary = client.get(f"/api/v1/slos/{slo_id}/summary", headers=headers)
    assert summary.status_code == 200, summary.text
    data = summary.json()
    assert data["sample_count"] == 4
    assert data["successful_samples"] == 3
    assert data["availability"] == 75.0
    assert data["error_budget_total_percent"] == 1.0
    assert data["error_budget_consumed_percent"] == 2500.0
    assert data["status"] == "breached"
    assert data["p95_latency_ms"] == 900


def test_slo_empty_window_reports_no_data(client):
    headers, app_id, service_id = _setup(client, "empty-slo@example.com")
    slo = client.post("/api/v1/slos", headers=headers, json={"name": "Availability", "application_id": app_id, "service_id": service_id}).json()
    result = client.get(f"/api/v1/slos/{slo['id']}/summary", headers=headers)
    assert result.status_code == 200
    assert result.json()["status"] == "no_data"
    assert result.json()["availability"] is None


def test_slo_isolation_and_validation(client):
    headers, app_id, service_id = _setup(client, "owner-slo@example.com")
    slo = client.post("/api/v1/slos", headers=headers, json={"name": "Availability", "application_id": app_id, "service_id": service_id}).json()
    other, _, _ = _setup(client, "other-slo@example.com")
    assert client.get(f"/api/v1/slos/{slo['id']}/summary", headers=other).status_code == 404
    assert client.post(f"/api/v1/slos/{slo['id']}/measurements", headers=other, json={"success": True, "latency_ms": 1}).status_code == 404
    assert client.post("/api/v1/slos", headers=headers, json={"name": "Bad target", "application_id": app_id, "service_id": service_id, "target_availability": 100.1}).status_code == 422


def test_service_dependency_graph_and_scope(client):
    headers, app_id, service_id = _setup(client, "deps@example.com")
    service2 = client.post(f"/api/v1/applications/{app_id}/services", headers=headers, json={"name": "database"})
    assert service2.status_code == 201, service2.text
    payload = {"application_id": app_id, "upstream_service_id": service_id, "downstream_service_id": service2.json()["id"]}
    created = client.post("/api/v1/service-dependencies", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    assert len(client.get(f"/api/v1/service-dependencies?application_id={app_id}", headers=headers).json()) == 1
    assert client.post("/api/v1/service-dependencies", headers=headers, json=payload).status_code == 409
    reverse = {"application_id": app_id, "upstream_service_id": service2.json()["id"], "downstream_service_id": service_id}
    assert client.post("/api/v1/service-dependencies", headers=headers, json=reverse).status_code == 409
    assert client.post("/api/v1/service-dependencies", headers=headers, json={**payload, "downstream_service_id": service_id}).status_code == 422
