from fastapi import FastAPI

from app.core.config import get_settings
from app.core.database import check_database
from app.core.redis_client import check_redis

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description=(
        "Deterministic supply-chain analytics paired with a LangGraph + Groq "
        "agentic AI layer grounded in pgvector RAG."
    ),
)


@app.get("/health", tags=["system"])
def health_check() -> dict[str, str]:
    """Check API liveness plus PostgreSQL and Redis connectivity."""
    db_ok = check_database()
    redis_ok = check_redis()
    overall = "ok" if (db_ok and redis_ok) else "degraded"

    return {
        "status": overall,
        "service": settings.app_name,
        "environment": settings.app_env,
        "database":"connected" if db_ok else "error",
        "redis":"connected" if redis_ok else "error",
    }
