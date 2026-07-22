from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite+aiosqlite:///./notifications.db"
    rate_limit_per_hour: int = 100
    max_retries: int = 3
    retry_base_delay_seconds: float = 2.0
    provider_failure_rate: float = 0.1
    worker_concurrency: int = 4
    log_level: str = "INFO"
    api_key: str | None = None
    circuit_breaker_failure_threshold: int = 5
    circuit_breaker_recovery_seconds: float = 30.0
    webhook_timeout_seconds: float = 5.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
