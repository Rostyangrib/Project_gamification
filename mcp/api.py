import hmac
import os
import sys
from pathlib import Path

import ollama
from fastapi import FastAPI, Header, HTTPException, Request, status
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import BaseModel, Field

from mcp_agent import run_agent_prompt, to_ollama_tools
from ollama_settings import agent_runtime_settings
from request_cancellation import run_until_disconnect

app = FastAPI(title="Moodle MCP Service", version="1.0.0")

MODEL = os.getenv("OLLAMA_MODEL", "gemma4:e2b")
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://host.docker.internal:11434")
OLLAMA_CLIENT = ollama.AsyncClient(host=OLLAMA_HOST)
MAX_STEPS = int(os.getenv("MAX_AGENT_STEPS", "5"))
INTERNAL_TOKEN = os.environ["MCP_INTERNAL_TOKEN"]
SERVER = Path(__file__).with_name("server.py")


class AgentRequest(BaseModel):
    message: str = Field(min_length=1)
    moodle_url: str = Field(min_length=1)
    moodle_token: str = Field(min_length=1)


class AgentResponse(BaseModel):
    result: object
    tools_used: list[str]


def _server_env(request: AgentRequest) -> dict[str, str]:
    env = dict(os.environ)
    env["MOODLE_URL"] = request.moodle_url.rstrip("/")
    env["MOODLE_TOKEN"] = request.moodle_token
    return env


def _authorize(token: str) -> None:
    if not hmac.compare_digest(token, INTERNAL_TOKEN):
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
