"""
Real integration tests for the API (register, login, resume CRUD, ATS score, job tracker).
Requires: PostgreSQL running (Docker Compose).

Run with: pytest tests/test_api.py -v
Start services first: docker compose up db -d
"""

import bcrypt
import pytest
from httpx import AsyncClient

# ---------- AUTH TESTS ----------


@pytest.mark.asyncio
async def test_register_new_user(client: AsyncClient):
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "test@example.com",
            "full_name": "Test User",
            "password": "Testpassword1!",
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["email"] == "test@example.com"
    assert "id" in data


@pytest.mark.asyncio
@pytest.mark.parametrize("unit,count", [("x", 70), ("é", 35)])
async def test_registration_checks_utf8_bytes(client: AsyncClient, unit: str, count: int):
    email = f"boundary-{count}@example.com"
    password = "A1" + unit * count
    assert len(password.encode()) == 72
    rejected = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": password + "x"}
    )
    assert rejected.status_code == 422
    assert "72 UTF-8 bytes" in rejected.json()["detail"]
    assert password not in rejected.text

    registered = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": password}
    )
    assert registered.status_code == 201
    login = await client.post("/api/v1/auth/login", data={"username": email, "password": password})
    assert login.status_code == 200


@pytest.mark.asyncio
async def test_login_with_legacy_long_password(client: AsyncClient, monkeypatch):
    # Simulate a bcrypt 4 account whose stored input ended partway through "é".
    password = "A1" + "x" * 69 + "é"
    legacy = bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt()).decode()
    email = "legacy-long@example.com"
    with monkeypatch.context() as patch:
        patch.setattr("app.api.v1.endpoints.auth.get_password_hash", lambda _: legacy)
        created = await client.post(
            "/api/v1/auth/register", json={"email": email, "password": "InitialTest1!"}
        )
    assert created.status_code == 201
    login = await client.post("/api/v1/auth/login", data={"username": email, "password": password})
    assert login.status_code == 200
    assert "access_token" in login.json()
    denied = await client.post(
        "/api/v1/auth/login", data={"username": email, "password": "B" + password[1:]}
    )
    assert denied.status_code == 401


@pytest.mark.asyncio
async def test_register_duplicate_email(client: AsyncClient):
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "dup@example.com",
            "full_name": "Dup User",
            "password": "Passw0rd1234!",
        },
    )
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "dup@example.com",
            "full_name": "Another",
            "password": "Passw0rd5678!",
        },
    )
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_login_success(client: AsyncClient):
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "login_test@example.com",
            "full_name": "Login Test",
            "password": "SecurePass12!",
        },
    )
    response = await client.post(
        "/api/v1/auth/login",
        data={
            "username": "login_test@example.com",
            "password": "SecurePass12!",
        },
    )
    assert response.status_code == 200
    assert "access_token" in response.json()


@pytest.mark.asyncio
async def test_login_wrong_password(client: AsyncClient):
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "badpass@example.com",
            "full_name": "Bad Pass",
            "password": "RightPass12!",
        },
    )
    response = await client.post(
        "/api/v1/auth/login",
        data={
            "username": "badpass@example.com",
            "password": "WrongPass12!",
        },
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_get_me_authenticated(client: AsyncClient):
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "me@example.com",
            "full_name": "Me User",
            "password": "Mepassword12!",
        },
    )
    login = await client.post(
        "/api/v1/auth/login",
        data={
            "username": "me@example.com",
            "password": "Mepassword12!",
        },
    )
    token = login.json()["access_token"]
    response = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["email"] == "me@example.com"


# ---------- ATS SCORE TESTS ----------


@pytest.mark.asyncio
async def test_ats_score_endpoint_requires_auth(client: AsyncClient):
    response = await client.post(
        "/api/v1/ai/ats-score", json={"job_description": "Python developer needed"}
    )
    assert response.status_code == 401


# ---------- JOB TRACKER TESTS ----------


@pytest.mark.asyncio
async def test_create_job_application(client: AsyncClient, auth_token: str):
    headers = {"Authorization": f"Bearer {auth_token}"}
    response = await client.post(
        "/api/v1/jobs/",
        json={
            "company": "Google",
            "role": "Software Engineer",
            "status": "applied",
            "notes": "Applied via website",
        },
        headers=headers,
    )
    assert response.status_code == 201
    data = response.json()
    assert data["company"] == "Google"
    assert data["status"] == "applied"
    assert data["applied_at"]


@pytest.mark.asyncio
async def test_tracker_stamps_first_transition_and_preserves_explicit_nulls(
    client: AsyncClient, auth_headers: dict
):
    created = await client.post(
        "/api/v1/jobs/",
        json={"company": "Example", "role": "Engineer", "deadline": "2027-01-15"},
        headers=auth_headers,
    )
    assert created.status_code == 201
    row = created.json()
    assert row["applied_at"] is None
    path = f"/api/v1/jobs/{row['id']}"

    applied = await client.patch(
        path, json={"status": "applied", "deadline": None}, headers=auth_headers
    )
    assert applied.status_code == 200
    stamp = applied.json()["applied_at"]
    assert stamp
    assert applied.json()["deadline"] is None

    updated = await client.patch(path, json={"status": "interview"}, headers=auth_headers)
    assert updated.status_code == 200
    assert updated.json()["applied_at"] == stamp

    cleared = await client.patch(
        path, json={"status": "applied", "applied_at": None}, headers=auth_headers
    )
    assert cleared.status_code == 200
    assert cleared.json()["applied_at"] is None


@pytest.mark.asyncio
async def test_tracker_rejects_invalid_patch_values(client: AsyncClient, auth_headers: dict):
    created = await client.post(
        "/api/v1/jobs/", json={"company": "Example", "role": "Engineer"}, headers=auth_headers
    )
    assert created.status_code == 201
    path = f"/api/v1/jobs/{created.json()['id']}"

    for invalid in (
        {"company": None},
        {"company": " "},
        {"company": "x" * 256},
        {"role": None},
        {"role": " "},
        {"role": "x" * 256},
        {"job_url": "https://example.test/" + "x" * 500},
        {"status": " "},
        {"status": "unknown"},
        {"status": None},
    ):
        response = await client.patch(path, json=invalid, headers=auth_headers)
        assert response.status_code == 422, invalid


@pytest.mark.asyncio
async def test_list_job_applications(client: AsyncClient, auth_token: str):
    headers = {"Authorization": f"Bearer {auth_token}"}
    response = await client.get("/api/v1/jobs/", headers=headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)


@pytest.mark.asyncio
async def test_job_application_stats(client: AsyncClient, auth_token: str):
    headers = {"Authorization": f"Bearer {auth_token}"}
    response = await client.get("/api/v1/jobs/stats", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert "total" in data
    assert "by_status" in data


@pytest.mark.asyncio
async def test_health_check(client: AsyncClient):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
