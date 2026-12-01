from httpx import AsyncClient

from app.db.models import UserRole


async def test_register_login_me(client: AsyncClient) -> None:
    r = await client.post(
        "/api/v1/auth/register", json={"email": "Alice@Example.com", "password": "s3cret-pass"}
    )
    assert r.status_code == 201
    assert r.json()["email"] == "alice@example.com"
    assert r.json()["role"] == UserRole.USER  # 自行註冊不能指定角色

    r = await client.post(
        "/api/v1/auth/login", json={"email": "alice@example.com", "password": "s3cret-pass"}
    )
    assert r.status_code == 200
    token = r.json()["access_token"]

    r = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["email"] == "alice@example.com"


async def test_duplicate_email_rejected(client: AsyncClient) -> None:
    body = {"email": "bob@example.com", "password": "s3cret-pass"}
    assert (await client.post("/api/v1/auth/register", json=body)).status_code == 201
    r = await client.post("/api/v1/auth/register", json=body)
    assert r.status_code == 409


async def test_wrong_password_and_unknown_email_look_the_same(client: AsyncClient) -> None:
    await client.post(
        "/api/v1/auth/register", json={"email": "carol@example.com", "password": "s3cret-pass"}
    )
    wrong_pw = await client.post(
        "/api/v1/auth/login", json={"email": "carol@example.com", "password": "nope-nope"}
    )
    no_user = await client.post(
        "/api/v1/auth/login", json={"email": "ghost@example.com", "password": "nope-nope"}
    )
    assert wrong_pw.status_code == no_user.status_code == 401
    assert wrong_pw.json() == no_user.json()


async def test_invalid_token_rejected(client: AsyncClient) -> None:
    r = await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer garbage"})
    assert r.status_code == 401
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_request_id_is_echoed(client: AsyncClient) -> None:
    r = await client.get("/health", headers={"X-Request-ID": "abc-123"})
    assert r.headers["x-request-id"] == "abc-123"
    assert len((await client.get("/health")).headers["x-request-id"]) == 32  # 自動產生
