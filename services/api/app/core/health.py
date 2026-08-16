from sqlalchemy import text

from app.core.db import get_engine
from app.core.redis import get_redis


async def check_dependencies() -> dict:
    """Probe database and redis connectivity. Never raises — reports status instead."""
    result = {"database": False, "redis": False}
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
        result["database"] = True
    except Exception:
        pass
    try:
        await get_redis().ping()
        result["redis"] = True
    except Exception:
        pass
    return result
