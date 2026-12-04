"""StudyPal database session and engine setup."""

import os
import threading
from typing import Generator
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker, declarative_base, Session
from app.config import settings

db_url = settings.get_database_url()

# SQLite specific connect args and serverless Postgres connection pooling resilience
connect_args = {}
engine_kwargs = {"echo": False, "future": True, "pool_pre_ping": True}
if db_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False, "timeout": 30}
else:
    engine_kwargs["pool_recycle"] = 300

engine = create_engine(
    db_url,
    connect_args=connect_args,
    **engine_kwargs,
)


if db_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL;")
        except Exception:
            pass
        cursor.execute("PRAGMA busy_timeout=30000;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)

Base = declarative_base()

_init_lock = threading.Lock()
_db_initialized = False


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


def init_db_once() -> None:
    """Ensure schema tables exist even in serverless environments that skip ASGI lifespan."""
    global _db_initialized
    if _db_initialized:
        return
    with _init_lock:
        if _db_initialized:
            return
        # Import models so Base.metadata knows every table
        import app.db.models  # noqa: F401
        Base.metadata.create_all(bind=engine)
        ensure_schema_columns(engine)

        # Provision a deterministic default workspace student account when none exists
        from app.db.models import User
        from app.core.security import get_password_hash
        db = SessionLocal()
        try:
            existing_demo = db.query(User).filter(User.email == "demo@studypal.edu").first()
            if existing_demo is None:
                any_user = db.query(User).filter(User.is_active == True).first()
                if any_user is None:
                    db.add(User(
                        id="00000000-0000-4000-8000-000000000001",
                        email="demo@studypal.edu",
                        hashed_password=get_password_hash("StudyPalDemo2026!"),
                        display_name="Alex Rivera (Demo Student)",
                        is_active=True,
                    ))
                    db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()

        _db_initialized = True


def get_db() -> Generator[Session, None, None]:
    """Dependency that yields a database session and safely closes it."""
    init_db_once()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
