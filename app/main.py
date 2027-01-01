from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import get_settings
from app.core.database import check_database
from app.core.redis_client import check_redis
from app.api.analytics import router as analytics_router
from app.api.catalog import router as catalog_router
from app.api.operations import router as operations_router
from app.api.agent import router as agent_router
from app.api.purchase_orders import router as purchase_orders_router

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description=(
        "Deterministic supply-chain analytics paired with a LangGraph + Groq "
        "agentic AI layer grounded in pgvector RAG."
    ),
)

app.include_router(catalog_router)
app.include_router(analytics_router)
app.include_router(operations_router)
app.include_router(agent_router)
app.include_router(purchase_orders_router)

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

@app.get("/", include_in_schema=False)
def serve_dashboard() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))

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
