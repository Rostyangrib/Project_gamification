import json
from typing import Any

from moodle_simplify import simplify

UNSUPPORTED_REQUEST = "UNSUPPORTED_MOODLE_REQUEST"
SYSTEM_PROMPT = f"""Ты ассистент Moodle. Для получения данных используй tools и никогда не задавай уточняющих вопросов.
Если пользователь не запрашивает данные Moodle или для его запроса нет подходящего инструмента, верни только {UNSUPPORTED_REQUEST} без вызова tools.

Когда данных достаточно для ответа, заверши работу без повторного вызова того же tool с теми же аргументами.

Правила интерпретации идентификаторов (если поле не указано явно):
- Пользователь: только цифры (например, 42) → ID, иначе → username (включая u1, ivanov, user_01).
- Курс: только цифры (например, 5) → ID, иначе → shortname (включая MATH101, course1).
"""

_USER_LOOKUP_TOOLS = {"core_user_get_users", "core_user_get_users_by_field"}
_COURSE_LOOKUP_TOOLS = {"core_course_get_courses"}
_FINAL_TOOLS = {
    "core_completion_get_activities_completion_status",
    "core_completion_get_course_completion_status",
    "core_course_completion_status",
    "core_enrol_get_enrolled_users",
    "core_enrol_get_users_courses",
    "get_course_progress",
    "gradereport_user_get_grade_items",
    "gradereport_user_get_grades_table",
}


def tool_results_are_final(prompt: str, names: list[str]) -> bool:
    """Avoid a second LLM pass when the tool result already answers the request."""
    called = set(names)
    if called & _FINAL_TOOLS:
        return True

    text = prompt.casefold()
    if called and called <= _USER_LOOKUP_TOOLS:
        downstream = (
            "курс",
            "course",
            "прогресс",
            "progress",
            "заверш",
            "completion",
            "оцен",
            "grade",
            "запис",
            "enrol",
        )
        return not any(hint in text for hint in downstream)

    if called and called <= _COURSE_LOOKUP_TOOLS:
        downstream = (
            "пользоват",
            "user",
            "участ",
            "enrol",
            "прогресс",
            "progress",
            "заверш",
            "completion",
            "оцен",
            "grade",
        )
        return not any(hint in text for hint in downstream)

    return False


def safe_text(text: str) -> str:
    return text.encode("utf-8", errors="surrogatepass").decode("utf-8", errors="replace")


def sanitize(value: object) -> object:
    if isinstance(value, str):
        return safe_text(value)
    if isinstance(value, dict):
        return {k: sanitize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [sanitize(v) for v in value]
    return value


def to_ollama_tools(mcp_tools) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.inputSchema
                or {"type": "object", "properties": {}},
            },
        }
        for tool in mcp_tools.tools
    ]


def merge(names: list[str], results: list[object]) -> object:
    if len(results) == 1:
        return results[0]
    merged: dict[str, object] = {}
    for name, result in zip(names, results):
        key = name
        if key in merged:
            i = 2
            while f"{key}_{i}" in merged:
                i += 1
            key = f"{key}_{i}"
        merged[key] = result
    return merged


def parse_args(arguments: object) -> dict:
    if arguments is None:
        return {}
    if isinstance(arguments, str):
        parsed = json.loads(arguments)
        if not isinstance(parsed, dict):
            raise ValueError("Аргументы инструмента должны быть JSON-объектом")
        return parsed
    if isinstance(arguments, dict):
        return dict(arguments)
    raise ValueError("Некорректный формат аргументов инструмента")


def parse_tool_result(mcp_result, tool_name: str) -> object:
    if mcp_result.isError:
        message = next(
            (
                item.text
                for item in mcp_result.content or []
                if getattr(item, "text", None)
            ),
            f"Tool {tool_name} failed",
        )
        return {"error": message}

    text = next(
        (
            item.text
            for item in mcp_result.content or []
            if getattr(item, "text", None)
        ),
        "",
    )
    if not text.strip():
        return {"error": f"Tool {tool_name} returned empty response"}

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"error": text}


async def call_tool(session, name: str, args: dict) -> tuple[str, object]:
    mcp_result = await session.call_tool(name, args)
    parsed = parse_tool_result(mcp_result, name)
    simplified = simplify(parsed, source=name)
    return json.dumps(simplified, ensure_ascii=False), simplified


async def run_agent_prompt(
    session,
    client,
    tools: list[dict],
    prompt: str,
    *,
    model: str,
    max_steps: int,
    chat_options: dict[str, Any] | None = None,
    keep_alive: str | int | None = None,
) -> tuple[object, list[str]]:
    messages: list[object] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]
    last_results: object | None = None
    tools_used: list[str] = []
    seen_calls: set[str] = set()
    no_tool_retries = 0
    runtime: dict[str, Any] = {}
    if chat_options:
        runtime["options"] = dict(chat_options)
    if keep_alive is not None:
        runtime["keep_alive"] = keep_alive

    for _ in range(max_steps):
        response = await client.chat(
            model=model,
            messages=messages,
            tools=tools,
            **runtime,
        )
        messages.append(response.message)

        content = (response.message.content or "").strip()
        if last_results is None and content == UNSUPPORTED_REQUEST:
            raise ValueError("Неподходящий запрос к Moodle")

        tool_calls = response.message.tool_calls
        if not tool_calls:
            if last_results is not None:
                return last_results, tools_used
            if no_tool_retries == 0:
                no_tool_retries += 1
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "Если запрос относится к Moodle, сразу вызови подходящий tool, "
                            "интерпретируя идентификаторы по правилам из system prompt. "
                            f"Если подходящего инструмента нет, верни {UNSUPPORTED_REQUEST}."
                        ),
                    }
                )
                continue
            raise ValueError(content or "Модель не вызвала ни одного tool")

        names: list[str] = []
        results: list[object] = []
        for call in tool_calls:
            try:
                args = parse_args(call.function.arguments)
            except (json.JSONDecodeError, TypeError, ValueError) as exc:
                err_payload = {"error": f"Некорректные аргументы {call.function.name}: {exc}"}
                messages.append(
                    {
                        "role": "tool",
                        "tool_name": call.function.name,
                        "content": safe_text(json.dumps(err_payload, ensure_ascii=False)),
                    }
                )
                continue
            signature = json.dumps(
                [call.function.name, sanitize(args)],
                ensure_ascii=False,
                sort_keys=True,
            )
            if signature in seen_calls:
                continue
            seen_calls.add(signature)
            text, parsed = await call_tool(session, call.function.name, args)
            names.append(call.function.name)
            tools_used.append(call.function.name)
            results.append(sanitize(parsed))
            messages.append(
                {
                    "role": "tool",
                    "tool_name": call.function.name,
                    "content": safe_text(text),
                }
            )

        if not results:
            if last_results is not None:
                return last_results, tools_used
            raise ValueError("Модель повторила вызов tool, не получив новых данных")

        last_results = sanitize(merge(names, results))
        if tool_results_are_final(prompt, names):
            return last_results, tools_used

    if last_results is None:
        raise ValueError("Превышен лимит шагов агента без получения данных из Moodle")
    return last_results, tools_used
