from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_BACKEND = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(_PROJECT_ROOT / ".env"), str(_BACKEND / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    jwt_secret: str = "change-me-in-production-use-long-random-string"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24
    cookie_name: str = "access_token"
    cors_origins: str = "http://localhost:8000"
    moodle_url: str = ""
    moodle_token: str = ""
    mcp_service_url: str = "http://mcp:8000"
    mcp_internal_token: str = "change-me-in-production"
    mcp_request_timeout: float = 120.0


settings = Settings()
