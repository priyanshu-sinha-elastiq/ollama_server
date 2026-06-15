from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    host: str = "0.0.0.0"
    port: int = 11435
    log_level: str = "INFO"

    ollama_base_url: str = "http://localhost:11434"
    ollama_timeout: int = 300

    database_url: str = "postgresql+asyncpg://ollama:ollama@localhost:5433/ollama_server"

    redis_url: str = "redis://localhost:6380/0"

    cache_default_ttl: int = 3600
    cache_enabled: bool = True

    # KV cache (Ollama-side): keep_alive controls how long the model + its KV cache stays resident.
    # Ollama format: "10m", "1h", "-1" (forever), "0" (unload now). None = Ollama's own default (5m).
    default_keep_alive: str | None = "10m"
    # Window (seconds) within which we consider a model "kv-warm" for analytics.
    # Should generally equal or be less than the keep_alive duration.
    kv_warm_window_seconds: int = 600

    admin_password: str = "admin"
    jwt_secret: str = "change-me-in-production"
    jwt_ttl_seconds: int = 60 * 60 * 24

    cors_origins: str = "http://localhost:5173,http://localhost:8000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
