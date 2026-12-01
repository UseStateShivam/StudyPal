"""StudyPal database session and engine setup."""

from typing import Generator
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker, declarative_base, Session
from app.config import settings

db_url = settings.get_database_url()

# SQLite specific connect args and concurrency hardening
connect_args = {}
if db_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False, "timeout": 30}

engine = create_engine(
    db_url,
    connect_args=connect_args,
    echo=False,
    future=True,
)


if db_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA busy_timeout=30000;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)

Base = declarative_base()


def ensure_schema_columns(target_engine: Engine = engine) -> None:
    """Safely add new columns to existing SQLite/SQL tables if migrating in-place."""
    inspector = inspect(target_engine)
    if "documents" in inspector.get_table_names():
        existing_cols = {col["name"] for col in inspector.get_columns("documents")}
        migrations = [
            ("processing_stage", "VARCHAR(120)"),
            ("progress_pct", "INTEGER NOT NULL DEFAULT 0"),
            ("toc_json", "TEXT"),
        ]
        with target_engine.begin() as conn:
            for col_name, col_def in migrations:
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE documents ADD COLUMN {col_name} {col_def}"))


def get_db() -> Generator[Session, None, None]:
    """Dependency that yields a database session and safely closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
