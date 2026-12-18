from app.ai.retrieval import hybrid_rank


def test_hybrid_retrieval_degrades_to_lexical_without_optional_stack(monkeypatch):
    docs = [{"id": 7, "title": "PostgreSQL pool runbook", "content": "Inspect connection pool saturation and database locks", "tags": ["database"]}]
    ranked, mode, warnings = hybrid_rank("postgres connection pool saturation", docs, 3, owner_id=42)
    assert ranked[0]["id"] == 7
    assert mode == "lexical_fallback"
    assert warnings


def test_copilot_uses_owner_scoped_knowledge_and_returns_source_citations(client):
    email = "rag-engineer@example.com"
    password = "correct-horse-battery-staple"
    assert client.post("/api/v1/auth/register", json={"email": email, "full_name": "RAG Engineer", "password": password}).status_code == 201
    token = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    app = client.post("/api/v1/applications", headers=headers, json={"name": "RAG Payments"}).json()
    incident = client.post("/api/v1/incidents", headers=headers, json={
        "title": "Payments database connection pool timeout", "description": "PostgreSQL pool saturation and request timeouts",
        "application_id": app["id"], "severity": "sev2",
    }).json()
    doc = client.post("/api/v1/intelligence/knowledge", headers=headers, json={
        "title": "PostgreSQL pool saturation postmortem", "content": "Inspect pool utilization, leaked connections, max connections, and slow queries.",
        "kind": "postmortem", "tags": ["postgres", "pool"],
    }).json()
    result = client.post(f"/api/v1/incidents/{incident['id']}/copilot/analyze", headers=headers, json={}).json()
    assert result["source_citations"]
    assert result["source_citations"][0]["document_id"] == doc["id"]
    assert any("Knowledge source" in item for item in result["evidence_used"])
    assert any("lexical_fallback" in item for item in result["limitations"])


def test_hybrid_search_supports_explicit_lexical_mode(client):
    email = "rag-search@example.com"
    password = "correct-horse-battery-staple"
    client.post("/api/v1/auth/register", json={"email": email, "full_name": "RAG Search", "password": password})
    token = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    client.post("/api/v1/intelligence/knowledge", headers=headers, json={
        "title": "Redis latency guide", "content": "Inspect Redis latency and cache eviction pressure.", "kind": "runbook"
    })
    response = client.get("/api/v1/intelligence/search", headers=headers, params={"q": "Redis latency", "mode": "lexical"})
    assert response.status_code == 200
    assert response.json()["retrieval"] == "transparent_lexical_bm25_like"


def test_hybrid_rank_combines_lexical_and_semantic_scores(monkeypatch):
    from app.ai import vector_store
    monkeypatch.setattr(vector_store, "semantic_scores", lambda query, docs, owner_id: {2: 0.95})
    docs = [
        {"id": 1, "title": "Redis latency guide", "content": "Inspect Redis latency and cache eviction", "tags": []},
        {"id": 2, "title": "Cache performance handbook", "content": "Investigate cache performance under traffic", "tags": []},
    ]
    ranked, mode, warnings = hybrid_rank("Redis latency", docs, 2, owner_id=8)
    assert mode == "hybrid_bm25_vector"
    assert not warnings
    assert ranked[0]["id"] == 2
    assert ranked[0]["vector_score"] == 0.95


def test_retrieval_evaluation_summary_includes_rank_metrics(client):
    email = "rag-metrics@example.com"
    password = "correct-horse-battery-staple"
    client.post("/api/v1/auth/register", json={"email": email, "full_name": "RAG Metrics", "password": password})
    token = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    doc = client.post("/api/v1/intelligence/knowledge", headers=headers, json={
        "title": "Database pool saturation guide", "content": "Inspect database connection pool and leaked sessions", "kind": "runbook"
    }).json()
    response = client.post("/api/v1/intelligence/evaluations", headers=headers, json={
        "query": "database connection pool saturation", "relevant_document_id": doc["id"], "top_k": 3
    })
    assert response.status_code == 201
    assert response.json()["reciprocal_rank"] == 1.0
    summary = client.get("/api/v1/intelligence/evaluations/summary", headers=headers).json()
    assert summary["mean_reciprocal_rank"] == 1.0
    assert summary["mean_precision_at_k_single_label"] == 1.0
