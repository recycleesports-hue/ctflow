"""Подключение к базе данных (SQLAlchemy 2.0, асинхронный режим)."""
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from . import config

_engine = None
SessionLocal: async_sessionmaker[AsyncSession] | None = None


def init_engine(url: str | None = None, null_pool: bool = False) -> None:
    global _engine, SessionLocal
    kwargs = {"poolclass": NullPool} if null_pool else {}
    _engine = create_async_engine(url or config.DATABASE_URL, **kwargs)
    SessionLocal = async_sessionmaker(_engine, expire_on_commit=False)


def get_engine():
    return _engine


async def get_session():
    async with SessionLocal() as session:
        yield session


init_engine()
