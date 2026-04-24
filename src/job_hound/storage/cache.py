"""Caching layer using Redis or in-memory fallback."""

import json
import structlog
from datetime import timedelta
from functools import wraps
from typing import Any, Callable, TypeVar

from job_hound.config.settings import get_settings

logger = structlog.get_logger()

T = TypeVar("T")


class CacheManager:
    """Cache manager with Redis support and in-memory fallback."""

    def __init__(self):
        self.settings = get_settings()
        self.logger = structlog.get_logger()
        self._memory_cache: dict[str, tuple[Any, float]] = {}
        self._redis = None

        # Try to connect to Redis
        self._init_redis()

    def _init_redis(self) -> None:
        """Initialize Redis connection if available."""
        if not self.settings.redis_url:
            self.logger.info("redis_not_configured")
            return

        try:
            import redis as redis_lib

            self._redis = redis_lib.from_url(str(self.settings.redis_url), decode_responses=True)
            self._redis.ping()
            self.logger.info("redis_connected")
        except Exception as e:
            self.logger.warning("redis_connection_failed", error=str(e))
            self._redis = None

    def get(self, key: str) -> Any | None:
        """Get value from cache."""
        if self._redis:
            try:
                value = self._redis.get(key)
                if value:
                    return json.loads(value)
            except Exception as e:
                self.logger.error("redis_get_error", error=str(e))

        # Fallback to memory cache
        if key in self._memory_cache:
            value, expiry = self._memory_cache[key]
            if expiry > __import__("time").time():
                return value
            del self._memory_cache[key]

        return None

    def set(
        self,
        key: str,
        value: Any,
        ttl: int | None = None,
    ) -> None:
        """Set value in cache."""
        ttl = ttl or self.settings.redis_ttl

        if self._redis:
            try:
                self._redis.setex(key, ttl, json.dumps(value))
                return
            except Exception as e:
                self.logger.error("redis_set_error", error=str(e))

        # Fallback to memory cache
        expiry = __import__("time").time() + ttl
        self._memory_cache[key] = (value, expiry)

    def delete(self, key: str) -> None:
        """Delete key from cache."""
        if self._redis:
            try:
                self._redis.delete(key)
            except Exception as e:
                self.logger.error("redis_delete_error", error=str(e))

        if key in self._memory_cache:
            del self._memory_cache[key]

    def exists(self, key: str) -> bool:
        """Check if key exists in cache."""
        if self._redis:
            try:
                return bool(self._redis.exists(key))
            except Exception:
                pass

        return key in self._memory_cache

    def dedup_check(self, key: str) -> bool:
        """Check if key exists (for deduplication) and set it if not.

        Returns True if key was already present (is duplicate).
        """
        if self.exists(key):
            return True

        self.set(key, True, ttl=86400 * 30)  # 30 days
        return False

    def clear(self) -> None:
        """Clear all cache."""
        self._memory_cache.clear()

        if self._redis:
            try:
                self._redis.flushdb()
            except Exception as e:
                self.logger.error("redis_clear_error", error=str(e))


def cached(ttl: int = 3600, key_prefix: str = ""):
    """Decorator for caching function results."""

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        cache = CacheManager()

        @wraps(func)
        def wrapper(*args, **kwargs) -> T:
            # Build cache key
            key_parts = [key_prefix, func.__name__]
            key_parts.extend(str(a) for a in args)
            key_parts.extend(f"{k}={v}" for k, v in sorted(kwargs.items()))
            cache_key = ":".join(key_parts)

            # Try to get from cache
            cached_value = cache.get(cache_key)
            if cached_value is not None:
                logger.debug("cache_hit", key=cache_key)
                return cached_value

            # Compute and cache
            result = func(*args, **kwargs)
            cache.set(cache_key, result, ttl=ttl)
            return result

        return wrapper

    return decorator
