from app.core.config import settings


def _account_and_application(client, email="sre@example.com"):
    registered = client.post("/api/v1/auth/register", json={
        "email": email, "full_name": "SRE Engineer", "password": "correct-horse-battery"
    })
    assert registered.status_code == 201, registered.text
    token = client.post("/api/v1/auth/login", json={
        "email": email, "password": "correct-horse-battery"
    }).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    application = client.post("/api/v1/applications", headers=headers, json={"name": "Checkout API"})
    assert application.status_code == 201, application.text
    return headers, application.json()["id"]


def test_metrics_endpoint_exposes_prometheus_format(client):
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]
    assert "opspilot_http_requests_total" in response.text


def test_alertmanager_webhook_requires_configured_secret(client, monkeypatch):
    monkeypatch.setattr(settings, "alertmanager_webhook_token", None)
    response = client.post("/api/v1/integrations/alertmanager/1", json={"alerts": []})
    assert response.status_code == 503


def test_alertmanager_creates_and_deduplicates_incidents(client, monkeypatch):
    _, application_id = _account_and_application(client)
    monkeypatch.setattr(settings, "alertmanager_webhook_token", "test-webhook-secret")
    payload = {
        "receiver": "opspilot",
        "status": "firing",
        "alerts": [{
            "status": "firing",
            "labels": {"alertname": "HighErrorRate", "severity": "critical", "instance": "api-1", "application_id": application_id},
            "annotations": {"summary": "5xx rate is elevated", "description": "Error ratio exceeded threshold"},
            "fingerprint": "alert-fingerprint-001",
        }],
    }
    url = f"/api/v1/integrations/alertmanager/{application_id}"
    assert client.post(url, json=payload).status_code == 401
    headers = {"X-OpsPilot-Webhook-Token": "test-webhook-secret"}
    first = client.post(url, json=payload, headers=headers)
    assert first.status_code == 202, first.text
    assert first.json()["accepted"] == 1
    second = client.post(url, json=payload, headers=headers)
    assert second.status_code == 202, second.text
    assert second.json()["accepted"] == 0
    assert second.json()["deduplicated"] == ["alert-fingerprint-001"]


def test_alertmanager_resolves_matching_incident(client, monkeypatch):
    _, application_id = _account_and_application(client, "resolve@example.com")
    monkeypatch.setattr(settings, "alertmanager_webhook_token", "test-webhook-secret")
    url = f"/api/v1/integrations/alertmanager/{application_id}"
    headers = {"X-OpsPilot-Webhook-Token": "test-webhook-secret"}
    base = {"alerts": [{
        "labels": {"alertname": "DatabaseUnavailable", "severity": "warning"},
        "annotations": {"summary": "Database unavailable"},
        "fingerprint": "db-down-001",
    }]}
    created = client.post(url, json=base, headers=headers)
    assert created.status_code == 202
    incident_id = created.json()["incident_ids"][0]
    resolved = {"alerts": [{
        "status": "resolved",
        "labels": {"alertname": "DatabaseUnavailable", "severity": "warning"},
        "fingerprint": "db-down-001",
    }]}
    assert client.post(url, json=resolved, headers=headers).status_code == 202
    assert client.get(f"/api/v1/incidents/{incident_id}", headers=_login_headers(client, "resolve@example.com")).json()["status"] == "resolved"


def _login_headers(client, email):
    token = client.post("/api/v1/auth/login", json={
        "email": email, "password": "correct-horse-battery"
    }).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
