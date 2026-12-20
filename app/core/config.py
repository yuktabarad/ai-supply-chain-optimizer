from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    app_name: str = "AI Supply Chain & Inventory Optimization System"
    app_env: str = "development"
    debug: bool = True

    # Database & Vector Store (PostgreSQL + pgvector)
    database_url: str = (
        "postgresql+psycopg://postgres:postgres@localhost:5432/supply_chain_db"
    )

    # Cache / State Management (Redis)
    redis_url: str = "redis://localhost:6379/0"

    # LLM (Groq)
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    # Auth
    api_key: str = "change_me_in_production"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
