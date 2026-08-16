"""Smoke tests for core factory functions (engine, session, redis, logging)."""

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.core import db, redis
from app.core import logging as core_logging


def test_db_factory_returns_engine():
    engine = db.get_engine()
    assert isinstance(engine, AsyncEngine)
    assert db.get_engine() is engine  # 单例缓存


def test_db_factory_returns_sessionmaker():
    session_factory = db.async_session_factory()
    assert isinstance(session_factory, async_sessionmaker)
    assert db.async_session_factory() is session_factory  # 单例缓存


async def test_db_session_yields_session():
    async for session in db.get_db_session():
        assert session is not None


def test_redis_factory_returns_client():
    from redis.asyncio import Redis

    client = redis.get_redis()
    assert isinstance(client, Redis)
    assert redis.get_redis() is client  # 单例缓存
    assert client.connection_pool.connection_kwargs.get("decode_responses") is True


def test_logging_setup_and_logger():
    core_logging.setup_logging()  # 可调用不抛异常
    logger = core_logging.get_logger("test")
    assert logger is not None
