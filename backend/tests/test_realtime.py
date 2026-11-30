"""Проверка доставки событий по WebSocket (синхронный клиент Starlette)."""
import asyncio

import pytest
from starlette.websockets import WebSocketDisconnect
from starlette.testclient import TestClient

from app import db
from app.initdb import init
from app.main import app
from app.models import Role, User
from app.security import hash_password
from sqlalchemy import select

from .conftest import TEST_URL, USERS


def prepare():
    async def go():
        db.init_engine(TEST_URL, null_pool=True)
        await init(reset=True)
        async with db.SessionLocal() as s:
            roles = {r.code: r.id for r in (await s.execute(select(Role))).scalars()}
            for email, name, role, contract in USERS:
                s.add(User(email=email, full_name=name, password_hash=hash_password("secret1"),
                           role_id=roles[role], contract_type=contract))
            await s.commit()
    asyncio.run(go())


def token(c, who):
    return c.post("/api/auth/login", json={"email": f"{who}@ct.test", "password": "secret1"}).json()["access_token"]


def test_websocket_delivers_message_and_notification():
    prepare()
    with TestClient(app) as c:
        ts, tp = token(c, "staff"), token(c, "packer1")
        hs = {"Authorization": "Bearer " + ts}
        users = {u["email"]: u["id"] for u in c.get("/api/users", headers=hs).json()}
        with c.websocket_connect(f"/ws?token={tp}") as ws:
            task = c.post("/api/tasks", headers=hs, json={"title": "Проверить партию",
                                                          "assignee_id": users["packer1@ct.test"]}).json()
            # при постановке задачи исполнитель получает три события: сообщение, уведомление, обновление задачи
            got = {ws.receive_json()["type"] for _ in range(3)}
            assert got == {"message.new", "notification.new", "task.updated"}
            ws.send_json({"type": "message.send", "chat_id": task["chat_id"], "body": "Принято"})
            event = ws.receive_json()
            assert event["type"] == "message.new" and event["message"]["body"] == "Принято"


def test_websocket_rejects_bad_token():
    prepare()
    with TestClient(app) as c:
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/ws?token=bad") as ws:
                ws.receive_json()
