"""Distributed token-bucket rate limiting with a safe local fallback."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import math
import time
from dataclasses import dataclass

from redis.asyncio import Redis

_RATE_LIMIT_LUA = """
local now = redis.call('TIME')
local now_ms = now[1] * 1000 + math.floor(now[2] / 1000)
local data = redis.call('HMGET', KEYS[1], 'tokens', 'updated')
local tokens = tonumber(data[1]) or tonumber(ARGV[1])
local updated = tonumber(data[2]) or now_ms
local capacity = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local cost = tonumber(ARGV[3]) or 1
tokens = math.min(capacity, tokens + ((now_ms - updated) * capacity / window_ms))
local allowed = tokens >= cost
if allowed then tokens = tokens - cost end
redis.call('HSET', KEYS[1], 'tokens', tokens, 'updated', now_ms)
redis.call('PEXPIRE', KEYS[1], window_ms * 2)
local retry_ms = 0
if not allowed then retry_ms = math.ceil((cost - tokens) * window_ms / capacity) end
return {allowed and 1 or 0, retry_ms}
"""

_ACQUIRE_LEASE = """
local now = redis.call('TIME')
local now_ms = now[1] * 1000 + math.floor(now[2] / 1000)
local ttl = tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', KEYS[1], 0, now_ms - ttl)
if redis.call('ZSCORE', KEYS[1], ARGV[1]) then
  redis.call('ZADD', KEYS[1], now_ms, ARGV[1])
  redis.call('PEXPIRE', KEYS[1], ttl)
  return 1
end
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[2]) then return 0 end
redis.call('ZADD', KEYS[1], now_ms, ARGV[1])
redis.call('PEXPIRE', KEYS[1], ttl)
return 1
"""


@dataclass(frozen=True, slots=True)
class RateLimitExceeded(Exception):
    retry_after: float


class RateLimiter:
    def __init__(self, redis_url: str = "", fail_closed: bool = True):
        self._redis = Redis.from_url(redis_url, decode_responses=True) if redis_url else None
        self._fail_closed = fail_closed
        self._local: dict[str, tuple[float, float]] = {}
        self._leases: dict[str, dict[str, float]] = {}
        self._lock = asyncio.Lock()
        self._reconnect_lock = asyncio.Lock()
        self._next_retry = 0.0
        self.available = self._redis is None

    async def connect(self) -> None:
        if self._redis and not await self.ensure_available(force=True) and self._fail_closed:
            raise RuntimeError("rate-limit service unavailable")

    async def ensure_available(self, force: bool = False) -> bool:
        if not self._redis:
            return True
        if self.available:
            return True
        now = time.monotonic()
        if not force and now < self._next_retry:
            return False
        async with self._reconnect_lock:
            if self.available:
                return True
            try:
                await self._redis.ping()
            except Exception:
                self.available = False
                self._next_retry = time.monotonic() + 5
            else:
                self.available = True
                self._next_retry = 0
        return self.available

    def _unavailable(self) -> None:
        self.available = False
        self._next_retry = time.monotonic() + 5

    async def close(self) -> None:
        if self._redis:
            await self._redis.aclose()

    @staticmethod
    def _key(namespace: str, identity: str) -> str:
        digest = hashlib.sha256(identity.encode()).hexdigest()[:32]
        return f"moodyblues:limit:{namespace}:{digest}"

    async def consume(
        self,
        namespace: str,
        identity: str,
        *,
        capacity: int,
        period_seconds: int,
        cost: int = 1,
    ) -> None:
        if cost < 1 or cost > capacity:
            raise ValueError("rate-limit cost must be between 1 and capacity")
        key = self._key(namespace, identity)
        if self._redis and not self.available:
            await self.ensure_available()
        if self._redis and self.available:
            try:
                allowed, retry_ms = await self._redis.eval(
                    _RATE_LIMIT_LUA,
                    1,
                    key,
                    capacity,
                    period_seconds * 1000,
                    cost,
                )
            except Exception:
                self._unavailable()
                if self._fail_closed:
                    raise RuntimeError("rate-limit service unavailable") from None
            else:
                if not allowed:
                    raise RateLimitExceeded(max(float(retry_ms) / 1000, 0.1))
                return

        if self._redis and self._fail_closed:
            raise RuntimeError("rate-limit service unavailable")
        await self._consume_local(key, capacity, period_seconds, cost)

    async def _consume_local(self, key: str, capacity: int, period_seconds: int, cost: int) -> None:
        now = time.monotonic()
        async with self._lock:
            tokens, updated = self._local.get(key, (float(capacity), now))
            tokens = min(
                float(capacity),
                tokens + (now - updated) * capacity / period_seconds,
            )
            if tokens < cost:
                retry = (cost - tokens) * period_seconds / capacity
                self._local[key] = (tokens, now)
                raise RateLimitExceeded(max(math.ceil(retry * 10) / 10, 0.1))
            self._local[key] = (tokens - cost, now)
            if len(self._local) > 10_000:
                cutoff = now - period_seconds * 2
                self._local = {
                    bucket: value for bucket, value in self._local.items() if value[1] >= cutoff
                }

    async def acquire(
        self,
        namespace: str,
        identity: str,
        lease_id: str,
        *,
        limit: int,
        ttl_seconds: int = 120,
    ) -> None:
        key = self._key(f"lease:{namespace}", identity)
        if self._redis and not self.available:
            await self.ensure_available()
        if self._redis and self.available:
            try:
                allowed = await self._redis.eval(
                    _ACQUIRE_LEASE,
                    1,
                    key,
                    lease_id,
                    limit,
                    ttl_seconds * 1000,
                )
            except Exception:
                self._unavailable()
                if self._fail_closed:
                    raise RuntimeError("rate-limit service unavailable") from None
            else:
                if not allowed:
                    raise RateLimitExceeded(float(ttl_seconds))
                return
        if self._redis and self._fail_closed:
            raise RuntimeError("rate-limit service unavailable")
        now = time.monotonic()
        async with self._lock:
            leases = self._leases.setdefault(key, {})
            leases = {
                item: updated for item, updated in leases.items() if now - updated < ttl_seconds
            }
            if lease_id in leases:
                leases[lease_id] = now
                self._leases[key] = leases
                return
            if len(leases) >= limit:
                raise RateLimitExceeded(float(ttl_seconds))
            leases[lease_id] = now
            self._leases[key] = leases

    async def release(self, namespace: str, identity: str, lease_id: str) -> None:
        key = self._key(f"lease:{namespace}", identity)
        if self._redis and self.available:
            with contextlib.suppress(Exception):
                await self._redis.zrem(key, lease_id)
            return
        async with self._lock:
            self._leases.get(key, {}).pop(lease_id, None)
