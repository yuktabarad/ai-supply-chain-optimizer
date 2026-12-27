"""Simple JSON cache helpers backed by Redis (fails gracefully if Redis is down)."""

import json
from typing import Any

from app.core.redis_client import redis_client


def get_cached_json(key: str) -> Any | None:
    try:
        raw = redis_client.get(key)
        return json.loads(raw) if raw else None
    except Exception:
        return None


def set_cached_json(key: str, value: Any, ttl_seconds: int = 300) -> None:
    try:
        redis_client.setex(key, ttl_seconds, json.dumps(value, default=str))
    except Exception:
        pass


def clear_cache_prefix(prefix: str) -> None:
    """Delete cached keys matching a prefix (e.g., when new sales arrive)."""
    try:
        keys = list(redis_client.scan_iter(match=f"{prefix}*"))
        if keys:
            redis_client.delete(*keys)
    except Exception:
        pass