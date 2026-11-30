"""Создание таблиц и справочника ролей. Запуск: python -m app.initdb [--reset]"""
import asyncio
import sys

from sqlalchemy import select

from . import db
from .models import Base, Role

ROLES = [("admin", "Администратор"), ("manager", "Руководитель"),
         ("staff", "Административный персонал"), ("packer", "Упаковщик")]


async def init(reset: bool = False) -> None:
    async with db.get_engine().begin() as conn:
        if reset:
            await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with db.SessionLocal() as s:
        have = {r.code for r in (await s.execute(select(Role))).scalars()}
        for code, name in ROLES:
            if code not in have:
                s.add(Role(code=code, name=name))
        await s.commit()


if __name__ == "__main__":
    asyncio.run(init("--reset" in sys.argv))
