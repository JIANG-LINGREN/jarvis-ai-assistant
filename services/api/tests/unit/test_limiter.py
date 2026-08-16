import fakeredis.aioredis

from app.core.limiter import RateLimiter


async def test_allows_within_limit():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    limiter = RateLimiter(redis, limit=3, window_seconds=60)
    for _ in range(3):
        assert await limiter.allow("t1:login:alice") is True
    assert await limiter.allow("t1:login:alice") is False


async def test_independent_keys():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    limiter = RateLimiter(redis, limit=2, window_seconds=60)
    assert await limiter.allow("a") is True
    assert await limiter.allow("a") is True  # a 已用满 2 次配额
    assert await limiter.allow("b") is True  # b 独立计数，不受 a 影响
    assert await limiter.allow("b") is True
    assert await limiter.allow("b") is False
