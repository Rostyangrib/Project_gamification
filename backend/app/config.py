import os
from pathlib import Path

from dotenv import dotenv_values
from pydantic import BaseModel

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_BACKEND = Path(__file__).resolve().parents[1]


def _load_env_map() -> dict[str, str]:
    merged: dict[str, str] = {}
    for env_path in (_PROJECT_ROOT / ".env", _BACKEND / ".env"):
        if env_path.is_file():
            for key, value in dotenv_values(env_path).items():
                if value is not None:
                    merged[key] = value
    for key, value in os.environ.items():
        merged[key] = value
    return merged


def _env_str(env: dict[str, str], *keys: str, default: str = "") -> str:
    for key in keys:
        val = env.get(key)
        if val is not None and val != "":
            return val
    return default


def _env_int(env: dict[str, str], *keys: str, default: int) -> int:
    raw = _env_str(env, *keys)
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


def _env_float(env: dict[str, str], *keys: str, default: float) -> float:
    raw = _env_str(env, *keys)
    try:
        return float(raw) if raw else default
    except ValueError:
        return default


class Settings(BaseModel):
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

    @classmethod
    def from_env(cls) -> "Settings":
        env = _load_env_map()
        return cls(
            jwt_secret=_env_str(
                env,
                "JWT_SECRET",
                "SECRET_KEY",
                default="change-me-in-production-use-long-random-string",
            ),
            jwt_algorithm=_env_str(env, "JWT_ALGORITHM", "ALGORITHM", default="HS256"),
            jwt_expire_minutes=_env_int(
                env, "JWT_EXPIRE_MINUTES", "ACCESS_TOKEN_EXPIRE_MINUTES", default=60 * 24
            ),
            cookie_name=_env_str(env, "COOKIE_NAME", default="access_token"),
            cors_origins=_env_str(env, "CORS_ORIGINS", default="http://localhost:8000"),
            moodle_url=_env_str(env, "MOODLE_URL", "MOODLE_WS_URL", default=""),
            moodle_token=_env_str(env, "MOODLE_TOKEN", "MOODLE_WS_TOKEN", default=""),
            mcp_service_url=_env_str(env, "MCP_SERVICE_URL", default="http://mcp:8000"),
            mcp_internal_token=_env_str(
                env, "MCP_INTERNAL_TOKEN", default="change-me-in-production"
            ),
            mcp_request_timeout=_env_float(env, "MCP_REQUEST_TIMEOUT", default=120.0),
        )


settings = Settings.from_env()
