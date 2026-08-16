from sqlalchemy import text

from app.core.db import get_engine
from app.core.logging import get_logger
from app.core.redis import get_redis

log = get_logger("health")


async def check_dependencies() -> dict:
    """Probe database and redis connectivity. Never raises — reports status instead."""
    result = {"database": False, "redis": False}
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
        result["database"] = True
    except Exception:
        log.warning("dependency check failed: database", exc_info=True)
    try:
        await get_redis().ping()
        result["redis"] = True
    except Exception:
        log.warning("dependency check failed: redis", exc_info=True)
    return result
