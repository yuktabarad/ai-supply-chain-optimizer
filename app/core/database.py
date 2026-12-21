#manage PostgreSQL connection for whole app
from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

# pool_pre_ping=True checks a connection is still alive before using it (great for PaaS)
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
)

# Creates a fresh database session for each request
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


class Base(DeclarativeBase):
    """Base class that all SQLAlchemy table models will inherit from."""


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency: opens one DB session per request and always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database() -> bool:
    """Returns True if PostgreSQL responds to a simple SELECT 1 query."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False