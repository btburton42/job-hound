"""Application settings with PII protection."""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import PostgresDsn, RedisDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "job-hound"
    app_env: str = "development"
    debug: bool = False
    log_level: str = "INFO"

    # Storage - PII is stored here, NOT in git
    data_dir: Path = Path("./data")
    exports_dir: Path = Path("./exports")
    logs_dir: Path = Path("./logs")
    cache_dir: Path = Path("./cache")

    # Database - Use SQLite for local dev, Postgres for production
    database_url: str = "sqlite:///data/jobs.db"
    postgres_url: Optional[PostgresDsn] = None

    # Redis for caching and deduplication
    redis_url: Optional[RedisDsn] = None
    redis_ttl: int = 86400  # 24 hours

    # API Keys and Secrets - NEVER commit these
    linkedin_email: Optional[SecretStr] = None
    linkedin_password: Optional[SecretStr] = None
    linkedin_api_key: Optional[SecretStr] = None

    serpapi_key: Optional[SecretStr] = None
    proxy_url: Optional[SecretStr] = None

    # Rate limiting
    requests_per_minute: int = 30
    concurrent_requests: int = 5
    request_timeout: int = 30

    # Pipeline settings
    default_batch_size: int = 10
    max_leads_per_source: int = 100
    default_lookback_days: int = 7

    # Filter defaults
    min_salary_threshold: Optional[int] = None
    remote_only_default: bool = True

    @field_validator("data_dir", "exports_dir", "logs_dir", "cache_dir", mode="before")
    @classmethod
    def ensure_path(cls, v: str | Path) -> Path:
        """Ensure directory exists."""
        path = Path(v)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def is_production(self) -> bool:
        """Check if running in production."""
        return self.app_env.lower() == "production"

    @property
    def effective_db_url(self) -> str:
        """Get the effective database URL."""
        if self.is_production and self.postgres_url:
            return str(self.postgres_url)
        return self.database_url


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
