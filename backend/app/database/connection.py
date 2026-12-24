"""SQLAlchemy 2.x SQLite database engine, session factory, and health helpers."""

import logging
from typing import Generator

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Base declarative class for all SQLAlchemy ORM models."""


settings = get_settings()
db_url = settings.resolved_database_url
connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}

engine: Engine = create_engine(
    db_url,
    connect_args=connect_args,
    future=True,
    pool_pre_ping=True,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    """Enable foreign keys and WAL mode for safer concurrent local reads."""
    if db_url.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Import all ORM models and create tables if they do not exist."""
    from app.models import entities, foundation  # noqa: F401

    Base.metadata.create_all(bind=engine)
    logger.info("SQLite database schema verified at %s", settings.database_display_path)


def check_db_connection() -> dict:
    """Verify active SQLite connectivity and inspect initialized tables."""
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    inspector = inspect(engine)
    tables = sorted(inspector.get_table_names())
    return {
        "connected": True,
        "engine": engine.dialect.name,
        "database_path": settings.database_display_path,
        "tables": tables,
        "table_count": len(tables),
    }
