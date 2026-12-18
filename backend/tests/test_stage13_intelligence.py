from sqlalchemy import select

from app.models.intelligence import IntelligenceEvaluation, KnowledgeDocument


def register_login(client, email="intel@example.com"):
    payload = {"email": email, "full_name": "Intelligence Engineer", "password": "correct-horse-battery-staple"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    token = client.post("/api/v1/auth/login", json={"email": email, "password": payload["password"]}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def make_incident(client, headers, title="Payments API elevated 503 errors"):
    app = client.post("/api/v1/applications", headers=headers, json={"name": "Payments Intelligence"})
    assert app.status_code == 201, app.text
    incident = client.post("/api/v1/incidents", headers=headers, json={
        "title": title, "description": "PostgreSQL connection pool saturation caused request timeouts",
        "application_id": app.json()["id"], "severity": "sev2",
    })
    assert incident.status_code == 201, incident.text
    return incident.json()["id"]


def test_knowledge_create_search_and_tenant_isolation(client):
    first = register_login(client)
    created = client.post("/api/v1/intelligence/knowledge", headers=first, json={
        "title": "PostgreSQL pool saturation runbook",
        "content": "Check connection pool utilization, database max connections, slow queries, and lock contention before restarting services.",
        "kind": "runbook", "tags": ["Database", "postgres", "Database"],
    })
    assert created.status_code == 201, created.text
    assert created.json()["tags"] == ["database", "postgres"]
    search = client.get("/api/v1/intelligence/search", headers=first, params={"q": "postgres connection pool saturation"})
    assert search.status_code == 200
    assert search.json()["results"][0]["id"] == created.json()["id"]
    assert search.json()["retrieval"] == "lexical_fallback"
    second = register_login(client, "another-intel@example.com")
    assert client.get("/api/v1/intelligence/search", headers=second, params={"q": "postgres connection pool"}).json()["results"] == []


def test_capture_resolved_incident_as_postmortem(client):
    headers = register_login(client)
    incident_id = make_incident(client, headers)
    assert client.post(f"/api/v1/incidents/{incident_id}/investigate", headers=headers).status_code == 200
    assert client.post(f"/api/v1/incidents/{incident_id}/identify", headers=headers).status_code == 200
    assert client.post(f"/api/v1/incidents/{incident_id}/mitigate", headers=headers).status_code == 200
    resolved = client.post(f"/api/v1/incidents/{incident_id}/resolve", headers=headers, json={
        "root_cause": "Database connection pool was exhausted by leaked connections",
        "resolution_summary": "Recycled leaked connections and corrected pool lifecycle handling.",
    })
    assert resolved.status_code == 200, resolved.text
    captured = client.post(f"/api/v1/intelligence/knowledge/from-incident/{incident_id}", headers=headers)
    assert captured.status_code == 201, captured.text
    assert captured.json()["source_incident_id"] == incident_id
    assert captured.json()["kind"] == "postmortem"
    assert client.post(f"/api/v1/intelligence/knowledge/from-incident/{incident_id}", headers=headers).status_code == 409


def test_similar_incidents_and_root_cause_hypotheses_are_cautious(client):
    headers = register_login(client)
    old_id = make_incident(client, headers, "Database connection pool exhausted")
    assert client.post(f"/api/v1/incidents/{old_id}/investigate", headers=headers).status_code == 200
    assert client.post(f"/api/v1/incidents/{old_id}/identify", headers=headers).status_code == 200
    assert client.post(f"/api/v1/incidents/{old_id}/mitigate", headers=headers).status_code == 200
    resolved = client.post(f"/api/v1/incidents/{old_id}/resolve", headers=headers, json={
        "root_cause": "Database connection pool exhaustion caused request timeouts",
        "resolution_summary": "Corrected pool sizing and closed leaked connections.",
    })
    assert resolved.status_code == 200, resolved.text
    new_id = make_incident(client, headers, "Payments API database pool timeout")
    similar = client.get(f"/api/v1/intelligence/incidents/{new_id}/similar", headers=headers)
    assert similar.status_code == 200
    assert similar.json()["matches"][0]["incident_id"] == old_id
    hypotheses = client.get(f"/api/v1/intelligence/incidents/{new_id}/hypotheses", headers=headers)
    assert hypotheses.status_code == 200
    assert hypotheses.json()["hypotheses"][0]["confidence"] == "low"
    assert "does not establish" in similar.json()["notice"]


def test_retrieval_evaluation_and_summary(client):
    headers = register_login(client)
    doc = client.post("/api/v1/intelligence/knowledge", headers=headers, json={
        "title": "Redis cache latency guide",
        "content": "Inspect Redis latency, eviction rate, memory pressure, cache hit ratio, and network saturation.",
        "kind": "runbook",
    }).json()
    result = client.post("/api/v1/intelligence/evaluations", headers=headers, json={
        "query": "Redis cache latency and eviction rate", "relevant_document_id": doc["id"], "top_k": 3,
    })
    assert result.status_code == 201, result.text
    assert result.json()["relevant_document_retrieved"] is True
    summary = client.get("/api/v1/intelligence/evaluations/summary", headers=headers)
    assert summary.json()["evaluations"] == 1
    assert summary.json()["hit_rate_at_k"] == 1.0
    with client.app.state.test_session_factory() as db:
        assert db.scalar(select(IntelligenceEvaluation)) is not None
        assert db.scalar(select(KnowledgeDocument)) is not None


def test_viewer_cannot_add_knowledge_or_evaluations(client):
    headers = register_login(client, "viewer-intel@example.com")
    from app.models.user import User, UserRole
    with client.app.state.test_session_factory() as db:
        user = db.scalar(select(User).where(User.email == "viewer-intel@example.com"))
        user.role = UserRole.VIEWER
        db.commit()
    token = client.post("/api/v1/auth/login", json={
        "email": "viewer-intel@example.com", "password": "correct-horse-battery-staple"
    }).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/v1/intelligence/knowledge", headers=headers, json={
        "title": "Viewer document", "content": "This content should not be accepted by a viewer account."
    }).status_code == 403
    assert client.post("/api/v1/intelligence/evaluations", headers=headers, json={"query": "database incident"}).status_code == 403


def test_knowledge_document_is_not_visible_across_workspaces(client):
    first = register_login(client, "knowledge-owner@example.com")
    document = client.post("/api/v1/intelligence/knowledge", headers=first, json={
        "title": "Private incident runbook", "content": "Private service diagnostics and mitigation instructions for this workspace only."
    }).json()
    second = register_login(client, "knowledge-reader@example.com")
    evaluation = client.post("/api/v1/intelligence/evaluations", headers=second, json={
        "query": "private service diagnostics", "relevant_document_id": document["id"]
    })
    assert evaluation.status_code == 404
