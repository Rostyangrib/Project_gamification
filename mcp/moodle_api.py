import json
import os
from typing import Any

from dotenv import load_dotenv
import httpx

load_dotenv()

MOODLE_URL = os.getenv("MOODLE_URL", "").rstrip("/")
MOODLE_TOKEN = os.getenv("MOODLE_TOKEN", "")


class MoodleError(Exception):
    pass


def _base_url(url: str) -> str:
    base = url.strip().rstrip("/")
    suffix = "/webservice/rest/server.php"
    if base.endswith(suffix):
        return base[: -len(suffix)]
    return base


def _flatten_params(prefix: str, value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        flat: dict[str, Any] = {}
        for key, item in value.items():
            name = f"{prefix}[{key}]" if prefix else str(key)
            flat.update(_flatten_params(name, item))
        return flat
    if isinstance(value, list):
        flat = {}
        for index, item in enumerate(value):
            flat.update(_flatten_params(f"{prefix}[{index}]", item))
        return flat
    return {prefix: value}


def _prepare_payload(**params: Any) -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in params.items():
        if isinstance(value, (dict, list)):
            flat.update(_flatten_params(key, value))
        elif value is not None:
            flat[key] = value
    return flat


def call(function: str, **params: Any) -> Any:
    base = _base_url(os.getenv("MOODLE_URL") or MOODLE_URL)
    token = (os.getenv("MOODLE_TOKEN") or MOODLE_TOKEN).strip()
    if not base or not token:
        raise MoodleError("Задайте MOODLE_URL и MOODLE_TOKEN в .env")

    payload = {
        "wstoken": token,
        "wsfunction": function,
        "moodlewsrestformat": "json",
        **_prepare_payload(**params),
    }

    response = httpx.post(
        f"{base}/webservice/rest/server.php",
        data=payload,
        timeout=30.0,
        follow_redirects=True,
    )
    response.raise_for_status()
    try:
        data = response.json()
    except json.JSONDecodeError as exc:
        raise MoodleError(response.text[:500] or "Moodle вернул не-JSON ответ") from exc

    if isinstance(data, dict) and data.get("exception"):
        raise MoodleError(data.get("message", "Moodle API error"))

    return data
