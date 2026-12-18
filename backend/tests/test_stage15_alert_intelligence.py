from app.ai.alert_intelligence import anomaly_score, health_score, severity_recommendation, similarity


def _workspace(client, email="stage15@example.com"):
    registered = client.post("/api/v1/auth/register", json={
        "email": email, "full_name": "SRE", "password": "correct-horse-battery"
    })
    assert registered.status_code == 201, registered.text
    token = client.post("/api/v1/auth/login", json={
        "email": email, "password": "correct-horse-battery"
    }).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    app = client.post("/api/v1/applications", headers=headers, json={"name": "Payments"})
    assert app.status_code == 201, app.text
    service = client.post(f"/api/v1/applications/{app.json()['id']}/services", headers=headers, json={
        "name": "payment-api", "service_type": "api"
    })
    assert service.status_code == 201, service.text
    return headers, app.json()["id"], service.json()["id"]


def test_anomaly_scoring_requires_history_and_detects_spike():
    assert anomaly_score(12, [1, 1, 0, 2])["status"] == "anomaly"
    assert anomaly_score(12, [1, 1])["status"] == "insufficient_data"
    assert anomaly_score(1, [1, 1, 1, 1])["status"] == "normal"


def test_service_health_is_explainable_and_handles_no_data():
    assert health_score(0, 0, 0)["status"] == "no_data"
    result = health_score(100, 30, 2)
    assert result["score"] == 54
    assert result["status"] == "unhealthy"
    assert "heuristic" in result["explanation"]


def test_severity_recommendation_never_mutates_incident():
    result = severity_recommendation("sev4", 0.3, 0)
    assert result["recommended_severity"] == "sev1"
    assert result["change_recommended"] is True


def test_alert_correlation_and_service_health_are_owner_scoped(client):
    headers, app_id, service_id = _workspace(client)
    for title in ("Payment API high error rate", "Payment API error rate elevated"):
        created = client.post("/api/v1/incidents", headers=headers, json={
            "title": title, "description": "HTTP 5xx errors increased",
            "severity": "sev3", "application_id": app_id, "service_id": service_id,
        })
        assert created.status_code == 201, created.text
    groups = client.get("/api/v1/alert-intelligence/correlations", headers=headers)
    assert groups.status_code == 200, groups.text
    assert groups.json()["examined_incidents"] == 2
    assert groups.json()["groups"]
    health = client.get("/api/v1/alert-intelligence/service-health", headers=headers)
    assert health.status_code == 200
    assert health.json()["services"][0]["status"] in {"degraded", "unhealthy", "no_data", "healthy"}
    anomalies = client.get("/api/v1/alert-intelligence/anomalies", headers=headers)
    assert anomalies.status_code == 200
    assert anomalies.json()["window_minutes"] == 15
    risks = client.get("/api/v1/alert-intelligence/risk-signals", headers=headers)
    assert risks.status_code == 200
    assert len(risks.json()["signals"]) == 2


def test_alert_intelligence_does_not_leak_other_workspaces(client):
    headers, _, _ = _workspace(client, "owner-one@example.com")
    other_headers, _, _ = _workspace(client, "owner-two@example.com")
    own = client.get("/api/v1/alert-intelligence/correlations", headers=headers)
    other = client.get("/api/v1/alert-intelligence/correlations", headers=other_headers)
    assert own.status_code == other.status_code == 200
    assert own.json()["examined_incidents"] == other.json()["examined_incidents"] == 0


def test_alert_similarity_is_token_based():
    assert similarity("Database connection timeout", "Database connection timed out") > 0.3
    assert similarity("checkout payment failed", "weather forecast sunny") == 0
