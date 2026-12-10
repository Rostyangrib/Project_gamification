from typing import Any

import httpx

from app.config import settings
from app.services.moodle_client import _base_url


def format_chat_error(exc: BaseException) -> str:
    nested = getattr(exc, "exceptions", None)
    if nested:
        return "; ".join(format_chat_error(e) for e in nested)
    if isinstance(exc, httpx.HTTPStatusError):
        try:
            payload = exc.response.json()
            if isinstance(payload, dict):
                detail = payload.get("detail")
                if detail:
                    return str(detail)
        except (TypeError, ValueError):
            pass
    return str(exc)


async def run_mcp_prompt(
    prompt: str,
    *,
    moodle_url: str,
    moodle_token: str,
) -> tuple[object, list[str]]:
    """Передаёт запрос из web-бэкенда в изолированный MCP-контейнер."""
    clean_url = _base_url(moodle_url)
    if not clean_url or not moodle_token.strip():
        raise ValueError("Не заданы URL или токен Moodle для выбранного сервиса")

    headers = {"X-Internal-Token": settings.mcp_internal_token}
    payload = {
        "message": prompt,
        "moodle_url": clean_url,
        "moodle_token": moodle_token,
    }
    timeout = httpx.Timeout(settings.mcp_request_timeout)
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(
            f"{settings.mcp_service_url.rstrip('/')}/agent",
            json=payload,
            headers=headers,
        )
        if response.status_code == 422:
            raise ValueError(format_chat_error(httpx.HTTPStatusError("Unprocessable Entity", request=response.request, response=response)))
        response.raise_for_status()

    data: dict[str, Any] = response.json()
    return data.get("result"), list(data.get("tools_used") or [])
