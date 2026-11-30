from .conftest import login


async def test_login_wrong_password(client):
    r = await client.post("/api/auth/login", json={"email": "admin@ct.test", "password": "wrong"})
    assert r.status_code == 401


async def test_requires_token(client):
    assert (await client.get("/api/orders")).status_code == 401


async def test_only_admin_creates_users(client):
    payload = {"email": "new@ct.test", "full_name": "Новый Сотрудник", "password": "secret1", "role": "packer",
               "contract_type": "civil"}
    r = await client.post("/api/users", json=payload, headers=await login(client, "staff"))
    assert r.status_code == 403
    r = await client.post("/api/users", json=payload, headers=await login(client, "admin"))
    assert r.status_code == 201 and r.json()["role"] == "packer"
    r = await client.post("/api/users", json=payload, headers=await login(client, "admin"))
    assert r.status_code == 409


async def test_packer_cannot_create_order_or_task(client):
    h = await login(client, "packer1")
    order = {"recipient": "Клиника «Тест»", "ship_by": "2026-11-20", "items": [{"product_name": "Тест", "quantity": 1}]}
    assert (await client.post("/api/orders", json=order, headers=h)).status_code == 403
    assert (await client.post("/api/tasks", json={"title": "Задача"}, headers=h)).status_code == 403


async def test_chat_access_only_for_members(client):
    hs = await login(client, "staff")
    h1 = await login(client, "packer1")
    h2 = await login(client, "packer2")
    users = {u["email"]: u["id"] for u in (await client.get("/api/users", headers=hs)).json()}
    chat = (await client.post("/api/chats", headers=hs, json={"kind": "direct",
                                                              "member_ids": [users["packer1@ct.test"]]})).json()
    assert (await client.post(f"/api/chats/{chat['id']}/messages", headers=h1, json={"body": "Здравствуйте"})).status_code == 201
    assert (await client.get(f"/api/chats/{chat['id']}/messages", headers=h2)).status_code == 403
    assert (await client.post(f"/api/chats/{chat['id']}/messages", headers=h1, json={"body": "  "})).status_code == 400
