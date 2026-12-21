#manage redis connection for whole app
import redis

from app.core.config import get_settings

settings = get_settings()

# decode_responses=True returns clean Python strings instead of raw bytes (e.g. "PONG" not b"PONG")
redis_client = redis.from_url(
    settings.redis_url,
    decode_responses=True,
)


def check_redis() -> bool:
    """Returns True if Redis responds to PING."""
    try:
        return bool(redis_client.ping())
    except Exception:
        return False