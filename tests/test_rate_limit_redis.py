import fakeredis.aioredis
import pytest

from backend.rate_limit import RateLimiter, RateLimitExceeded


def redis_limiter() -> RateLimiter:
    limiter = RateLimiter()
    limiter._redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    limiter.available = True
    return limiter


@pytest.mark.asyncio
async def test_redis_token_bucket_is_atomic_and_cost_aware():
    limiter = redis_limiter()
    await limiter.consume("turn", "user", capacity=3, period_seconds=60, cost=2)
    with pytest.raises(RateLimitExceeded):
        await limiter.consume("turn", "user", capacity=3, period_seconds=60, cost=2)
    await limiter.close()


@pytest.mark.asyncio
async def test_redis_connection_lease_limits_and_releases():
    limiter = redis_limiter()
    await limiter.acquire("socket", "user", "one", limit=2)
    await limiter.acquire("socket", "user", "two", limit=2)
    with pytest.raises(RateLimitExceeded):
        await limiter.acquire("socket", "user", "three", limit=2)
    await limiter.release("socket", "user", "one")
    await limiter.acquire("socket", "user", "three", limit=2)
    await limiter.close()
