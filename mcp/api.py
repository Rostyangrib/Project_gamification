import hmac
import os
from pathlib import Path
import sys

from fastapi import FastAPI, Header, HTTPException, Request, status
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import ollama
from pydantic import BaseModel, Field

from mcp_agent import run_agent_prompt, to_ollama_tools
from ollama_settings import agent_runtime_settings
from request_cancellation import run_until_disconnect

app = FastAPI(title="Moodle MCP Service", version="1.0.0")

MODEL = os.getenv("OLLAMA_MODEL", "gemma4:e2b")
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://host.docker.internal:11434")
OLLAMA_CLIENT = ollama.AsyncClient(host=OLLAMA_HOST)
MAX_STEPS = int(os.getenv("MAX_AGENT_STEPS", "5"))
INTERNAL_TOKEN = os.getenv("MCP_INTERNAL_TOKEN", "")
SERVER = Path(__file__).with_name("server.py")


class AgentRequest(BaseModel):
    message: str = Field(min_length=1)
    moodle_url: str = Field(min_length=1)
    moodle_token: str = Field(min_length=1)


class AgentResponse(BaseModel):
    result: object
    tools_used: list[str]


def _normalize_moodle_url(url: str) -> str:
    base = url.strip().rstrip("/")
    suffix = "/webservice/rest/server.php"
    if base.endswith(suffix):
        return base[: -len(suffix)]
    return base


def _server_env(request: AgentRequest) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k != "MCP_INTERNAL_TOKEN"}
    env["MOODLE_URL"] = _normalize_moodle_url(request.moodle_url)
    env["MOODLE_TOKEN"] = request.moodle_token
    return env


def _authorize(token: str) -> None:
    expected = (os.getenv("MCP_INTERNAL_TOKEN") or INTERNAL_TOKEN).strip()
    if not expected or not token or not hmac.compare_digest(token, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Недействительный внутренний токен",
        )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


async def _run_agent(request: AgentRequest) -> AgentResponse:
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(SERVER)],
        env=_server_env(request),
    )

    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = to_ollama_tools(await session.list_tools())
                result, tools_used = await run_agent_prompt(
                    session,
                    OLLAMA_CLIENT,
                    tools,
                    request.message.strip(),
                    model=MODEL,
                    max_steps=MAX_STEPS,
                    **agent_runtime_settings(),
                )
        return AgentResponse(result=result, tools_used=tools_used)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Ошибка MCP/Ollama: {exc}",
        ) from exc


@app.post("/agent", response_model=AgentResponse)
async def agent(
    request: AgentRequest,
    http_request: Request,
    x_internal_token: str = Header(default=""),
) -> AgentResponse:
    _authorize(x_internal_token)
    return await run_until_disconnect(http_request, _run_agent(request))
