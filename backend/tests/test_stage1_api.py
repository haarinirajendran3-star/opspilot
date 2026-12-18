
def register(client, email="engineer@example.com"):
    response = client.post("/api/v1/auth/register", json={"email": email, "full_name": "Test Engineer", "password": "correct-horse-battery"})
    assert response.status_code == 201, response.text
    return response.json()


def login(client, email="engineer@example.com"):
    response = client.post("/api/v1/auth/login", json={"email": email, "password": "correct-horse-battery"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_register_login_and_current_user(client):
    user = register(client)
    assert user["role"] == "engineer"
    headers = login(client)
    current = client.get("/api/v1/auth/me", headers=headers)
    assert current.status_code == 200
    assert current.json()["email"] == "engineer@example.com"
    assert "hashed_password" not in current.json()


def test_duplicate_registration_and_invalid_login(client):
    register(client)
    assert client.post("/api/v1/auth/register", json={"email": "engineer@example.com", "full_name": "Another Engineer", "password": "correct-horse-battery"}).status_code == 409
    assert client.post("/api/v1/auth/login", json={"email": "engineer@example.com", "password": "wrong-password"}).status_code == 401


def test_application_crud_and_service_registration(client):
    register(client)
    headers = login(client)
    created = client.post("/api/v1/applications", headers=headers, json={"name": "Payments API", "environment": "staging", "base_url": "https://payments.example.com"})
    assert created.status_code == 201, created.text
    app_id = created.json()["id"]
    service = client.post(f"/api/v1/applications/{app_id}/services", headers=headers, json={"name": "payments-http", "service_type": "api"})
    assert service.status_code == 201, service.text
    assert len(client.get(f"/api/v1/applications/{app_id}/services", headers=headers).json()) == 1
    updated = client.patch(f"/api/v1/applications/{app_id}", headers=headers, json={"environment": "production"})
    assert updated.status_code == 200
    assert updated.json()["environment"] == "production"
    assert client.delete(f"/api/v1/applications/{app_id}", headers=headers).status_code == 204
    assert client.get(f"/api/v1/applications/{app_id}", headers=headers).status_code == 404


def test_application_isolation_between_users(client):
    register(client, "one@example.com")
    one_headers = login(client, "one@example.com")
    app_response = client.post("/api/v1/applications", headers=one_headers, json={"name": "Private service"})
    app_id = app_response.json()["id"]
    register(client, "two@example.com")
    two_headers = login(client, "two@example.com")
    assert client.get(f"/api/v1/applications/{app_id}", headers=two_headers).status_code == 404


def test_protected_routes_reject_anonymous_users(client):
    assert client.get("/api/v1/applications").status_code == 401


def test_logout_revokes_access_token(client):
    register(client)
    headers = login(client)
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    logged_out = client.post("/api/v1/auth/logout", headers=headers)
    assert logged_out.status_code == 200
    assert "revoked" in logged_out.json()["message"]
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
