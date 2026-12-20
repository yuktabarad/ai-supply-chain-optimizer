from fastapi import FastAPI
from app.core.config import get_settings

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
    """Basic liveness check used by local dev, Postman, and PaaS health probes."""
    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": settings.app_env,
    }
