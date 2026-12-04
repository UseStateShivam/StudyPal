"""StudyPal application configuration using Pydantic Settings v2."""

from typing import List, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field
import os
from pathlib import Path
from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse


_BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # Application
    APP_NAME: str = "StudyPal"
    APP_ENV: str = "development"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"
    SECRET_KEY: str = "studypal_dev_secret_key_super_secure_random_seed_12345!"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440
    ALGORITHM: str = "HS256"

    # Database
    DATABASE_URL: str = "sqlite:///./studypal.db"

    # Storage paths
    BASE_DIR: Path = Path(__file__).resolve().parent.parent.parent
    UPLOAD_DIR: str = "./data/uploads"
    MAX_UPLOAD_SIZE_BYTES: int = 150 * 1024 * 1024  # 150 MB (supports full book PDFs)
    ALLOWED_EXTENSIONS: List[str] = ["pdf", "txt"]
    SUPABASE_URL: Optional[str] = None
    SUPABASE_SERVICE_ROLE_KEY: Optional[str] = None
    SUPABASE_STORAGE_BUCKET: str = "studypal-docs"

    # Ingestion & Chunking
    CHUNK_TARGET_WORDS: int = 200
    CHUNK_MIN_WORDS: int = 30
    CHUNK_MAX_WORDS: int = 400
    CHUNK_OVERLAP_WORDS: int = 30

    # Content Engine & Retrieval
    EMBEDDING_MODEL_NAME: str = "all-MiniLM-L6-v2"
    EMBEDDING_DEVICE: str = "cpu"
    MODEL_CACHE_DIR: str = "./models/cache"
    RETRIEVAL_METHOD: str = "hybrid"  # "tfidf", "embedding", "hybrid"
    HYBRID_ALPHA: float = 0.5
    TOP_K_RETRIEVAL: int = 5

    # Topic Discovery (K-Means)
    MIN_CHUNKS_FOR_CLUSTERING: int = 4
    DEFAULT_N_CLUSTERS: int = 3
    MAX_BOOK_CLUSTERS: int = 12
    CLUSTERING_RANDOM_STATE: int = 42

    # Learner Engine - Bayesian Knowledge Tracing (BKT)
    BKT_P_L0: float = Field(default=0.20, ge=0.0, le=1.0)
    BKT_P_T: float = Field(default=0.15, ge=0.0, le=1.0)
    BKT_P_G: float = Field(default=0.25, ge=0.0, le=1.0)
    BKT_P_S: float = Field(default=0.10, ge=0.0, le=1.0)

    # Learner Engine - Weakness Classifier
    MIN_SAMPLES_FOR_TRAINING: int = 20

    # Recommendation Engine Weights
    REC_WEIGHT_MASTERY: float = 0.5
    REC_WEIGHT_WEAKNESS: float = 0.3
    REC_WEIGHT_RECENCY: float = 0.2

    # CORS
    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ]

    def _use_tmp_storage(self) -> bool:
        if os.getenv("VERCEL") or os.getenv("VERCEL_ENV") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
            return True
        try:
            return not os.access(str(self.BASE_DIR), os.W_OK)
        except Exception:
            return True

    def get_supabase_base_url(self) -> Optional[str]:
        raw = (os.getenv("SUPABASE_URL") or self.SUPABASE_URL or "").strip()
        if not raw:
            return None
        # Normalize in case user pasted .../rest/v1/
        for suffix in ("/rest/v1/", "/rest/v1"):
            if raw.endswith(suffix):
                raw = raw[: -len(suffix)]
        return raw.rstrip("/")

    def get_supabase_service_key(self) -> Optional[str]:
        raw = (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or self.SUPABASE_SERVICE_ROLE_KEY or "").strip()
        return raw or None

    def is_supabase_storage_enabled(self) -> bool:
        return bool(self.get_supabase_base_url() and self.get_supabase_service_key())

    def is_ephemeral_serverless_sqlite(self) -> bool:
        """True when running in a serverless runtime backed only by ephemeral /tmp SQLite."""
        return self._use_tmp_storage() and self.get_database_url().startswith("sqlite")

    def get_database_url(self) -> str:
        """Resolve Postgres env vars (Vercel/Neon/Supabase) or sqlite:///./ paths."""
        raw_env_db = (
            os.getenv("DATABASE_URL")
            or os.getenv("POSTGRES_URL")
            or os.getenv("NEON_DATABASE_URL")
            or os.getenv("POSTGRES_URL_NON_POOLING")
        )
        url = (raw_env_db or self.DATABASE_URL).strip()

        if url.startswith("postgres://"):
            url = "postgresql+psycopg2://" + url[len("postgres://"):]
        elif url.startswith("postgresql://") and "+psycopg2" not in url and "+asyncpg" not in url:
            url = "postgresql+psycopg2://" + url[len("postgresql://"):]

        if url.startswith("postgresql+psycopg2://"):
            parsed = urlparse(url)
            if parsed.query:
                bad_keys = {"pgbouncer", "supa", "connection_limit", "pool_timeout"}
                kept = [(k, v) for k, v in parse_qsl(parsed.query) if k.lower() not in bad_keys]
                url = urlunparse(parsed._replace(query=urlencode(kept)))
            return url

        if url.startswith("sqlite:///./"):
            rel_name = url[len("sqlite:///./"):]
            if self._use_tmp_storage():
                abs_path = Path("/tmp/studypal") / rel_name
                abs_path.parent.mkdir(parents=True, exist_ok=True)
            else:
                abs_path = (self.BASE_DIR / rel_name).resolve()
            return f"sqlite:///{abs_path.as_posix()}"
        return url

    def get_upload_path(self) -> Path:
        if self._use_tmp_storage() and self.UPLOAD_DIR == "./data/uploads":
            p = Path("/tmp/studypal/uploads")
        else:
            p = Path(self.UPLOAD_DIR)
            if not p.is_absolute():
                p = self.BASE_DIR / p
        p.mkdir(parents=True, exist_ok=True)
        return p

    def get_model_cache_path(self) -> Path:
        if self._use_tmp_storage() and self.MODEL_CACHE_DIR == "./models/cache":
            p = Path("/tmp/studypal/models/cache")
        else:
            p = Path(self.MODEL_CACHE_DIR)
            if not p.is_absolute():
                p = self.BASE_DIR / p
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
