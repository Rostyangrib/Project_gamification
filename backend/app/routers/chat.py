import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import require_mcp_access
from app.database import get_db
from app.models.external_service import ExternalService
from app.models.user import User
from app.routers.manager import (
    _credentials_from_service,
    _get_service,
    _resolve_moodle,
    _service_response,
)
from app.schemas.chat import ChatRequest, ChatResponse
from app.schemas.manager import ExternalServiceResponse
from app.services.mcp_chat import format_chat_error, run_mcp_prompt
from app.services.request_cancellation import run_until_disconnect

router = APIRouter(prefix="/api/mcp", tags=["mcp-chat"])


@router.get("/chat/services", response_model=list[ExternalServiceResponse])
def list_chat_services(
    db: Session = Depends(get_db),
    _: User = Depends(require_mcp_access),
) -> list[ExternalServiceResponse]:
    services = db.scalars(select(ExternalService).order_by(ExternalService.name)).all()
    return [_service_response(item) for item in services]


@router.post("/chat", response_model=ChatResponse)
async def chat(
    data: ChatRequest,
    request: Request,
    _: User = Depends(require_mcp_access),
    db: Session = Depends(get_db),
) -> ChatResponse:
    creds = _credentials_from_service(_get_service(db, data.service_id))

    async def _execute() -> tuple[object, list[str]]:
        moodle_url, moodle_token = await asyncio.to_thread(_resolve_moodle, creds)
        return await run_mcp_prompt(
            data.message,
            moodle_url=moodle_url,
            moodle_token=moodle_token,
        )

    try:
        result, tools_used = await run_until_disconnect(request, _execute())
        return ChatResponse(result=result, tools_used=tools_used)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)) from e
    except Exception as e:
        detail = format_chat_error(e)
        if not detail.startswith("Ошибка MCP/Ollama:"):
            detail = f"Ошибка MCP/Ollama: {detail}"
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail) from e
