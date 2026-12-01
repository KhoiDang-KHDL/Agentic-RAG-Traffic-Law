from __future__ import annotations

from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+asyncpg://postgres:change-me@127.0.0.1:5432/traffic_law"
    redis_url: str = "redis://127.0.0.1:6379/0"
    ai_service_url: str = "http://127.0.0.1:8001"
    ai_timeout_seconds: float = Field(240, ge=10)

    jwt_secret_key: SecretStr
    access_token_minutes: int = Field(30, ge=1)
    refresh_token_days: int = Field(7, ge=1)

    rate_limit_chat_per_minute: int = Field(10, ge=1)
    rate_limit_auth_per_minute: int = Field(10, ge=1)

    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173"

    @field_validator("jwt_secret_key")
    @classmethod
    def _secret_long_enough(cls, v: SecretStr) -> SecretStr:
        if len(v.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET_KEY phải ≥ 32 ký tự. Tạo: python -c \"import secrets; print(secrets.token_hex(32))\"")
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
