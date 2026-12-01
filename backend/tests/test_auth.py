from conftest import register_and_login

from app.core.security import create_refresh_token, hash_password, verify_password


async def test_password_hash_roundtrip():
    h = hash_password("matkhau123")
    assert h != "matkhau123" and h.startswith("$2b$")
    assert verify_password("matkhau123", h) and not verify_password("sai", h)
    assert hash_password("matkhau123") != h


async def test_register_validation_and_duplicate(client):
    r = await client.post("/api/v1/auth/register", json={"email": "An@Example.com", "password": "matkhau123"})
    assert r.status_code == 201 and r.json()["email"] == "an@example.com"
    assert "hashed_password" not in r.json()
    r = await client.post("/api/v1/auth/register", json={"email": "an@EXAMPLE.com", "password": "matkhau123"})
    assert r.status_code == 409
    r = await client.post("/api/v1/auth/register", json={"email": "b@example.com", "password": "ngan"})
    assert r.status_code == 422
    r = await client.post("/api/v1/auth/register", json={"email": "khong-phai-email", "password": "matkhau123"})
    assert r.status_code == 422


async def test_login_and_me(client):
    headers = await register_and_login(client)
    r = await client.post("/api/v1/auth/login", json={"email": "an@example.com", "password": "saimatkhau"})
    assert r.status_code == 401
    r = await client.post("/api/v1/auth/login", json={"email": "khongco@example.com", "password": "matkhau123"})
    assert r.status_code == 401 and r.json()["detail"] == "Email hoặc mật khẩu không đúng"
    r = await client.get("/api/v1/auth/me", headers=headers)
    assert r.status_code == 200 and r.json()["email"] == "an@example.com"
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    bad = {"Authorization": "Bearer abc.def.ghi"}
    assert (await client.get("/api/v1/auth/me", headers=bad)).status_code == 401


async def test_refresh_rotates_and_rejects_access_token(client):
    await register_and_login(client)
    r = await client.post("/api/v1/auth/login", json={"email": "an@example.com", "password": "matkhau123"})
    tokens = r.json()
    r = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200 and {"access_token", "refresh_token"} <= r.json().keys()
    r = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert r.status_code == 401
    r = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"})
    assert r.status_code == 401


async def test_refresh_token_of_deleted_user(client):
    import uuid
    r = await client.post("/api/v1/auth/refresh", json={"refresh_token": create_refresh_token(uuid.uuid4())})
    assert r.status_code == 401
