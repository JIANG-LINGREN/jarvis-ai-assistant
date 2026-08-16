import time

from redis.asyncio import Redis


class RateLimiter:
    """固定窗口限流：INCR + EXPIRE。"""

    def __init__(self, redis: Redis, limit: int, window_seconds: int):
        self.redis = redis
        self.limit = limit
        self.window_seconds = window_seconds

    async def allow(self, key: str) -> bool:
        now = int(time.time())
        window_key = f"rl:{key}:{now // self.window_seconds}"
        count = await self.redis.incr(window_key)
        if count == 1:
            await self.redis.expire(window_key, self.window_seconds + 1)
        return count <= self.limit


def get_login_limiter(redis: Redis) -> RateLimiter:
    from app.core.config import get_settings

    settings = get_settings()
    return RateLimiter(redis, settings.rate_limit_login, settings.rate_limit_window_seconds)


def get_chat_limiter(redis: Redis) -> RateLimiter:
    from app.core.config import get_settings

    settings = get_settings()
    return RateLimiter(redis, settings.rate_limit_chat, settings.rate_limit_window_seconds)
