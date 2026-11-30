import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app import db
from app.initdb import init
from app.main import app
from app.models import Role, User
from app.security import hash_password
from sqlalchemy import select

TEST_URL = "postgresql+asyncpg://ctflow:ctflow@localhost:5432/ctflow_test"
USERS = [("admin@ct.test", "Администратор Тестовый", "admin", "employment"),
         ("manager@ct.test", "Руководитель Тестовый", "manager", "employment"),
         ("staff@ct.test", "Сотрудник Административный", "staff", "employment"),
         ("packer1@ct.test", "Упаковщик Первый", "packer", "civil"),
         ("packer2@ct.test", "Упаковщик Второй", "packer", "civil")]


@pytest_asyncio.fixture
async def client():
    db.init_engine(TEST_URL, null_pool=True)
    await init(reset=True)
    async with db.SessionLocal() as s:
        roles = {r.code: r.id for r in (await s.execute(select(Role))).scalars()}
        for email, name, role, contract in USERS:
            s.add(User(email=email, full_name=name, password_hash=hash_password("secret1"),
                       role_id=roles[role], contract_type=contract))
        await s.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    await db.get_engine().dispose()


async def login(client, who: str) -> dict:
    r = await client.post("/api/auth/login", json={"email": f"{who}@ct.test", "password": "secret1"})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}
