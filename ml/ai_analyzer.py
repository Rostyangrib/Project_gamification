# ml/ai_analyzer.py
# Модуль для анализа и оценки задач с помощью AI (GigaChat API / Yandex Cloud API)

import json
import os
import re
import threading
import time
import uuid
from typing import Any, Dict, Literal

import requests
import urllib3
from pydantic import BaseModel, Field, ValidationError


class AIRateLimitError(Exception):
    """Ошибка превышения лимита запросов (HTTP 429) AI-провайдера."""


class AIAPIError(Exception):
    """Общая ошибка при обращении к API AI-провайдера."""


# Обратная совместимость со старыми импортами в роутах и тестах.
YandexRateLimitError = AIRateLimitError
YandexAPIError = AIAPIError


# Конфигурация GigaChat API (основной провайдер)
GIGACHAT_OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
GIGACHAT_API_URL = "https://api.giga.chat/v1/chat/completions"
GIGACHAT_DEFAULT_SCOPE = "GIGACHAT_API_PERS"
GIGACHAT_DEFAULT_MODEL = "GigaChat-3-Ultra"

# Конфигурация Yandex Cloud API (опциональный fallback при TASK_EVALUATION_MODE=yandex)
YANDEX_API_KEY = os.getenv("YANDEX_API_KEY")
YANDEX_API_URL = "https://llm.api.cloud.yandex.net/foundationModels/v1/completion"
YANDEX_FOLDER_ID = os.getenv("YANDEX_FOLDER_ID", "").strip()
MODEL_NAME = (
    f"gpt://{YANDEX_FOLDER_ID}/yandexgpt/latest"
    if YANDEX_FOLDER_ID
    else "gpt://b1ge00tftjithijbde7u/yandexgpt/rc"
)

_GIGACHAT_TOKEN_LOCK = threading.Lock()
# Тариф Freemium допускает 1 одновременный поток запросов — сериализуем вызовы в процессе.
_GIGACHAT_REQUEST_LOCK = threading.Lock()
_GIGACHAT_TOKEN_CACHE: dict[str, Any] = {
    "access_token": None,
    "expires_at": 0.0,
    "auth_key": None,
    "scope": None,
}
_SSL_WARNING_SUPPRESSED = False

_EXAMPLES_PATH = os.path.join(os.path.dirname(__file__), "task_examples.txt")
try:
    with open(_EXAMPLES_PATH, "r", encoding="utf-8") as f:
        TASK_EXAMPLES = f.read()
except Exception:
    TASK_EXAMPLES = ""

_COMPLEXITY_EXAMPLES_PATH = os.path.join(os.path.dirname(__file__), "complexity_examples.txt")
try:
    with open(_COMPLEXITY_EXAMPLES_PATH, "r", encoding="utf-8") as f:
        COMPLEXITY_EXAMPLES = f.read()
except Exception:
    COMPLEXITY_EXAMPLES = ""


def _clear_gigachat_token_cache() -> None:
    with _GIGACHAT_TOKEN_LOCK:
        _GIGACHAT_TOKEN_CACHE["access_token"] = None
        _GIGACHAT_TOKEN_CACHE["expires_at"] = 0.0
        _GIGACHAT_TOKEN_CACHE["auth_key"] = None
        _GIGACHAT_TOKEN_CACHE["scope"] = None


def _gigachat_model() -> str:
    return (os.getenv("GIGACHAT_MODEL") or GIGACHAT_DEFAULT_MODEL).strip() or GIGACHAT_DEFAULT_MODEL


def _gigachat_scope() -> str:
    return (os.getenv("GIGACHAT_SCOPE") or GIGACHAT_DEFAULT_SCOPE).strip() or GIGACHAT_DEFAULT_SCOPE


def _gigachat_oauth_url() -> str:
    return (os.getenv("GIGACHAT_OAUTH_URL") or GIGACHAT_OAUTH_URL).strip() or GIGACHAT_OAUTH_URL


def _gigachat_api_url() -> str:
    return (os.getenv("GIGACHAT_API_URL") or GIGACHAT_API_URL).strip() or GIGACHAT_API_URL


def _gigachat_verify() -> bool | str:
    global _SSL_WARNING_SUPPRESSED
    ca_bundle = os.getenv("GIGACHAT_CA_BUNDLE", "").strip()
    if ca_bundle:
        return ca_bundle
    verify = os.getenv("GIGACHAT_VERIFY_SSL", "false").strip().lower() in {"1", "true", "yes"}
    if not verify and not _SSL_WARNING_SUPPRESSED:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        _SSL_WARNING_SUPPRESSED = True
    return verify


def _model_uri() -> str:
    folder_id = (os.getenv("YANDEX_FOLDER_ID") or YANDEX_FOLDER_ID or "").strip()
    if folder_id:
        return f"gpt://{folder_id}/yandexgpt/latest"
    return MODEL_NAME


def _resolve_provider() -> str | None:
    mode = os.getenv("TASK_EVALUATION_MODE", "").strip().lower()
    if mode in {"disabled", "off", "false", "none", "direct"}:
        return None
    if mode in {"gigachat", "yandex"}:
        return mode
    if mode:
        raise AIAPIError(f"Неподдерживаемый TASK_EVALUATION_MODE: {mode}")

    if os.getenv("TASK_CREATION_MODE", "ai").strip().lower() == "direct":
        return None

    if os.getenv("GIGACHAT_AUTH_KEY", "").strip():
        return "gigachat"
    if (os.getenv("YANDEX_API_KEY") or YANDEX_API_KEY or "").strip():
        return "yandex"
    return "gigachat"


def _parse_model_json(content: str) -> dict:
    cleaned = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL | re.IGNORECASE).strip()

    if cleaned.startswith("```"):
        end_marker = cleaned.find("```", 3)
        if end_marker != -1:
            cleaned = cleaned[3:end_marker].strip()
        else:
            cleaned = cleaned[3:].strip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        first_brace = cleaned.find("{")
        last_brace = cleaned.rfind("}")
        if first_brace != -1 and last_brace > first_brace:
            try:
                parsed = json.loads(cleaned[first_brace : last_brace + 1])
            except json.JSONDecodeError:
                raise ValueError(f"Модель вернула невалидный JSON: {exc}") from exc
        else:
            raise ValueError(f"Модель вернула невалидный JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise ValueError("Модель вернула JSON, но ожидался объект")
    return parsed


def _prepare_openai_messages(messages: list[dict[str, Any]], json_mode: bool) -> list[dict[str, str]]:
    prepared: list[dict[str, str]] = []
    has_system = False
    for msg in messages:
        role = msg.get("role", "user")
        text = str(msg.get("content", ""))
        if role == "system":
            has_system = True
            if json_mode:
                text = f"{text}\n\nВАЖНО: Верни ТОЛЬКО валидный JSON без дополнительного текста."
            prepared.append({"role": "system", "content": text})
        elif role in ("user", "assistant"):
            prepared.append({"role": role, "content": text})

    if json_mode and not has_system:
        prepared.insert(
            0,
            {"role": "system", "content": "ВАЖНО: Верни ТОЛЬКО валидный JSON без дополнительного текста."},
        )
    return prepared


def _get_gigachat_access_token(auth_key: str, scope: str, *, force_refresh: bool = False) -> str:
    now = time.time()
    with _GIGACHAT_TOKEN_LOCK:
        cached_token = _GIGACHAT_TOKEN_CACHE["access_token"]
        if (
            not force_refresh
            and cached_token
            and _GIGACHAT_TOKEN_CACHE["auth_key"] == auth_key
            and _GIGACHAT_TOKEN_CACHE["scope"] == scope
            and now < float(_GIGACHAT_TOKEN_CACHE["expires_at"]) - 60.0
        ):
            return str(cached_token)

        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "RqUID": str(uuid.uuid4()),
            "Authorization": f"Basic {auth_key}",
        }
        try:
            response = requests.post(
                _gigachat_oauth_url(),
                headers=headers,
                data={"scope": scope},
                timeout=30,
                verify=_gigachat_verify(),
            )
        except requests.RequestException as exc:
            raise AIAPIError(f"Не удалось получить OAuth-токен GigaChat: {exc}") from exc

        if response.status_code == 429:
            raise AIRateLimitError("Превышен лимит запросов к OAuth GigaChat (429)")
        if response.status_code != 200:
            raise AIAPIError(f"Ошибка авторизации GigaChat ({response.status_code})")

        try:
            payload = response.json()
        except ValueError as exc:
            raise AIAPIError("GigaChat OAuth вернул некорректный JSON") from exc

        token = payload.get("access_token") if isinstance(payload, dict) else None
        if not token:
            raise AIAPIError("GigaChat OAuth не вернул access_token")

        raw_expires = payload.get("expires_at")
        expires_at = time.time() + 1740.0
        if isinstance(raw_expires, (int, float)):
            expires_at = float(raw_expires) / 1000.0 if raw_expires > 1e12 else float(raw_expires)

        _GIGACHAT_TOKEN_CACHE["access_token"] = str(token)
        _GIGACHAT_TOKEN_CACHE["expires_at"] = expires_at
        _GIGACHAT_TOKEN_CACHE["auth_key"] = auth_key
        _GIGACHAT_TOKEN_CACHE["scope"] = scope
        return str(token)


def _extract_gigachat_content(response_data: dict[str, Any]) -> str:
    choices = response_data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("Неожиданная структура ответа GigaChat: отсутствует поле 'choices'")

    chosen = None
    for item in choices:
        if isinstance(item, dict) and isinstance(item.get("message"), dict):
            if item["message"].get("role") == "assistant":
                chosen = item["message"]
                break
    if chosen is None and isinstance(choices[0], dict):
        chosen = choices[0].get("message")

    if not isinstance(chosen, dict):
        raise ValueError("Неожиданная структура ответа GigaChat: отсутствует 'message'")

    content = chosen.get("content")
    if isinstance(content, list):
        parts = [str(part.get("text", "")) for part in content if isinstance(part, dict)]
        content = "".join(parts)
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Получен пустой ответ от GigaChat API")
    return content


def _call_gigachat_with_messages(
    messages: list,
    temperature: float = 0.3,
    max_tokens: int = 2048,
    json_mode: bool = False,
) -> tuple[dict, str]:
    auth_key = os.getenv("GIGACHAT_AUTH_KEY", "").strip()
    if not auth_key:
        raise AIAPIError(
            "GIGACHAT_AUTH_KEY не задан. AI-анализ недоступен, остальные функции платформы работают."
        )

    model = _gigachat_model()
    scope = _gigachat_scope()
    payload = {
        "model": model,
        "messages": _prepare_openai_messages(messages, json_mode=json_mode),
        "temperature": max(0.01, float(temperature)),
        "max_tokens": int(max_tokens),
        "stream": False,
    }

    max_retries = 3
    retry_delay = 2
    refreshed_on_401 = False

    for attempt in range(max_retries):
        try:
            access_token = _get_gigachat_access_token(auth_key, scope, force_refresh=refreshed_on_401)
            headers = {
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
            with _GIGACHAT_REQUEST_LOCK:
                response = requests.post(
                    _gigachat_api_url(),
                    headers=headers,
                    json=payload,
                    timeout=60,
                    verify=_gigachat_verify(),
                )

            if response.status_code == 401 and not refreshed_on_401:
                refreshed_on_401 = True
                _clear_gigachat_token_cache()
                continue

            if response.status_code != 200:
                print(f"GigaChat API error {response.status_code}: {response.text[:500]}")
                response.raise_for_status()

            if not response.text or not response.text.strip():
                raise ValueError("Получен пустой ответ от GigaChat API")

            try:
                response_data = response.json()
            except json.JSONDecodeError as exc:
                raise ValueError(f"Некорректный JSON ответ от GigaChat API: {exc}") from exc

            content = _extract_gigachat_content(response_data)
            if json_mode:
                return _parse_model_json(content), model
            return {"content": content}, model

        except requests.exceptions.HTTPError as exc:
            status_code = exc.response.status_code if exc.response is not None else None
            if status_code == 429:
                if attempt < max_retries - 1:
                    time.sleep(retry_delay * (attempt + 1))
                else:
                    raise AIRateLimitError(
                        f"GigaChat API rate limit exceeded after {max_retries} attempts"
                    ) from exc
            elif status_code is not None and 400 <= status_code < 500:
                raise AIAPIError(f"GigaChat API error {status_code}") from exc
            else:
                if attempt < max_retries - 1:
                    time.sleep(retry_delay * (attempt + 1))
                else:
                    raise AIAPIError(
                        f"GigaChat API error {status_code} after {max_retries} attempts"
                    ) from exc
        except (AIRateLimitError, AIAPIError, ValueError):
            raise
        except Exception as exc:
            if attempt < max_retries - 1:
                print(f"Error calling GigaChat API (attempt {attempt + 1}/{max_retries}): {exc}")
                time.sleep(retry_delay)
            else:
                raise AIAPIError(f"Ошибка соединения с GigaChat API: {exc}") from exc

    raise AIAPIError("GigaChat API не вернул ответ")


def _call_yandex_with_messages(
    messages: list,
    temperature: float = 0.3,
    max_tokens: int = 5000,
    json_mode: bool = False,
) -> tuple[dict, str]:
    api_key = (os.getenv("YANDEX_API_KEY") or YANDEX_API_KEY or "").strip()
    if not api_key:
        raise AIAPIError(
            "YANDEX_API_KEY не задан. AI-анализ недоступен, остальные функции платформы работают."
        )

    headers = {
        "Authorization": f"Api-Key {api_key}",
        "Content-Type": "application/json",
    }

    yandex_messages: list[dict[str, str]] = []
    has_system = False
    for msg in messages:
        role = msg.get("role", "user")
        text = str(msg.get("content", ""))
        if role == "system":
            has_system = True
            if json_mode:
                text = f"{text}\n\nВАЖНО: Верни ТОЛЬКО валидный JSON без дополнительного текста."
            yandex_messages.append({"role": "system", "text": text})
        elif role in ("user", "assistant"):
            yandex_messages.append({"role": role, "text": text})

    if json_mode and not has_system:
        yandex_messages.insert(
            0,
            {"role": "system", "text": "ВАЖНО: Верни ТОЛЬКО валидный JSON без дополнительного текста."},
        )

    model_uri = _model_uri()
    payload = {
        "modelUri": model_uri,
        "completionOptions": {
            "stream": False,
            "temperature": temperature,
            "maxTokens": int(max_tokens),
        },
        "messages": yandex_messages,
    }

    max_retries = 3
    retry_delay = 2

    for attempt in range(max_retries):
        try:
            response = requests.post(YANDEX_API_URL, headers=headers, json=payload, timeout=30)
            if response.status_code != 200:
                print(f"Yandex Cloud API error {response.status_code}: {response.text[:500]}")
                response.raise_for_status()

            if not response.text or not response.text.strip():
                raise ValueError("Получен пустой ответ от Yandex Cloud API")

            try:
                response_data = response.json()
            except json.JSONDecodeError as exc:
                raise ValueError(f"Некорректный JSON ответ от API: {exc}") from exc

            if "result" not in response_data:
                raise ValueError("Неожиданная структура ответа от API: отсутствует поле 'result'")

            alternatives = response_data["result"].get("alternatives") or []
            if not alternatives:
                raise ValueError("Неожиданная структура ответа от API: отсутствуют альтернативы")

            content = alternatives[0]["message"]["text"]
            if json_mode:
                return _parse_model_json(content), model_uri
            return {"content": content}, model_uri

        except requests.exceptions.HTTPError as exc:
            status_code = exc.response.status_code if exc.response is not None else None
            if status_code == 429:
                if attempt < max_retries - 1:
                    time.sleep(retry_delay * (attempt + 1))
                else:
                    raise AIRateLimitError(
                        f"Yandex Cloud API rate limit exceeded after {max_retries} attempts"
                    ) from exc
            elif status_code is not None and 400 <= status_code < 500:
                raise AIAPIError(f"Yandex Cloud API error {status_code}") from exc
            else:
                if attempt < max_retries - 1:
                    time.sleep(retry_delay * (attempt + 1))
                else:
                    raise AIAPIError(
                        f"Yandex Cloud API error {status_code} after {max_retries} attempts"
                    ) from exc
        except ValueError:
            raise
        except Exception as exc:
            if attempt < max_retries - 1:
                print(f"Error calling Yandex Cloud API (attempt {attempt + 1}/{max_retries}): {exc}")
                time.sleep(retry_delay)
            else:
                raise AIAPIError(f"Ошибка соединения с Yandex Cloud API: {exc}") from exc

    raise AIAPIError("Yandex Cloud API не вернул ответ")


def _call_llm_with_messages(
    messages: list,
    *,
    temperature: float = 0.3,
    max_tokens: int = 2048,
    json_mode: bool = False,
    provider: str | None = None,
) -> tuple[dict, str]:
    chosen = provider or _resolve_provider() or "gigachat"
    if chosen == "yandex":
        return _call_yandex_with_messages(
            messages, temperature=temperature, max_tokens=max_tokens, json_mode=json_mode
        )
    return _call_gigachat_with_messages(
        messages, temperature=temperature, max_tokens=max_tokens, json_mode=json_mode
    )


def task_evaluation_enabled() -> bool:
    return _resolve_provider() is not None


def direct_task_points() -> int:
    try:
        return max(1, int(os.getenv("DIRECT_TASK_POINTS", "10")))
    except (TypeError, ValueError):
        return 10


class TaskComplexityFeatures(BaseModel):
    active_minutes: int = Field(strict=True, ge=0)
    stage_count: int = Field(strict=True, ge=1)
    novelty_points: Literal[0, 5, 10, 15, 20]
    dependency_count: int = Field(strict=True, ge=0)
    risk_points: Literal[0, 5, 10, 15, 20]

    def breakdown(self) -> dict[str, int]:
        return {
            "effort": max(1, min(20, (self.active_minutes + 59) // 60)),
            "stages": min(20, 2 * (self.stage_count - 1)),
            "novelty": self.novelty_points,
            "dependencies": min(20, 4 * self.dependency_count),
            "risk": self.risk_points,
        }


def analyze_task(title: str, description: str = "", *, generate_details: bool = False) -> Dict[str, Any]:
    """Оценивает сложность выполнения задачи с помощью AI."""
    provider = _resolve_provider()
    if provider is None:
        return {
            "estimated_points": direct_task_points(),
            "explanation": "Фиксированные баллы тестового режима.",
            "model_used": "direct",
            "confidence": 1.0,
        }

    system_prompt = f"""Извлеки пять признаков работы для оценки сложности задачи. Итоговый балл рассчитывает сервер.
Сохраняй явно указанные минуты, число этапов и число зависимостей. Срочность, важность и календарный дедлайн не повышают оценку.
Для понятной задачи можно оценить активное время и этапы, если точные значения не указаны. Не выдумывай новизну, зависимости и риски без оснований в постановке.

- active_minutes: целое число минут непосредственной работы. Исключи ожидание согласований, результатов и наступления срока.
- stage_count: число последовательных этапов с отдельным проверяемым результатом. Минимум один этап. Повторения одного действия не образуют отдельные этапы.
- novelty_points: 0 – знакомая работа или нет сведений о новизне; 5 – новая операция в знакомом инструменте; 10 – новый инструмент с готовой инструкцией; 15 – самостоятельное освоение нового инструмента или метода; 20 – новая предметная область с освоением инструментов и экспериментальной проверкой.
- dependency_count: число отдельных внешних согласований, обязательных доступов и результатов смежных исполнителей. Каждую зависимость учитывай один раз. Внутренние этапы не считай зависимостями.
- risk_points: выбери наивысший уровень, подтверждённый постановкой. 0 – ошибка исправляется в самом действии или последствия не указаны; 5 – повтор отдельного действия; 10 – переделка значимой части работы; 15 – возможен сбой общего рабочего процесса; 20 – риск для критичных данных или сервиса и нужен план восстановления.

Верни только корректный JSON. Для выполнимой задачи:
{{
  "features": {{"active_minutes": 130, "stage_count": 2, "novelty_points": 5, "dependency_count": 1, "risk_points": 0}},
  "explanation": "Краткое обоснование признаков на русском языке",
  "confidence": 0.95
}}

Если работа невозможна или из постановки нельзя понять действие и результат, верни
{{"features": null, "explanation": "Причина, по которой задачу нельзя оценить", "confidence": 1.0}}.
Понятное название можно оценить и без описания.

Примеры:
{COMPLEXITY_EXAMPLES}"""

    if generate_details:
        system_prompt += """

Для выполнимой задачи верни в том же JSON ещё два строковых поля: title и description.
Сформулируй title как краткое название с конкретным действием, до 120 символов.
В description в одном–трёх предложениях поясни, что сделать и какой результат нужен.
Описание должно дополнять название. Не повторяй заголовок отдельной строкой и не начинай с «Выполнить задачу».
Сохрани исходный смысл. Не придумывай требования, сроки и цифры, которых нет в запросе."""

    user_prompt = f"Название: {title}\nОписание: {description}"

    try:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        data, model_used = _call_llm_with_messages(
            messages, temperature=0.2, max_tokens=2048, json_mode=True, provider=provider
        )

        if "features" not in data:
            raise AIAPIError("AI-модель не вернула признаки сложности")
        if data["features"] is None:
            return {
                "estimated_points": None,
                "explanation": str(data.get("explanation", "Задача бессмысленна")),
                "model_used": model_used,
                "confidence": float(data.get("confidence", 1.0)),
                "is_meaningless": True,
            }

        try:
            features = TaskComplexityFeatures.model_validate(data["features"])
        except ValidationError as exc:
            raise AIAPIError("AI-модель вернула некорректные признаки сложности") from exc
        breakdown = features.breakdown()
        conf = max(0.0, min(1.0, float(data.get("confidence", 0.7))))

        details = {}
        if generate_details:
            generated_title = data.get("title")
            generated_description = data.get("description")
            if not isinstance(generated_title, str) or not isinstance(generated_description, str):
                raise AIAPIError("AI-модель не вернула название и описание задачи")
            generated_title = generated_title.strip()
            generated_description = generated_description.strip()
            title_text = " ".join(generated_title.lower().strip(' .!?«»"').split())
            description_text = " ".join(generated_description.lower().strip(' .!?«»"').split())
            if (
                not 1 <= len(generated_title) <= 120
                or not 10 <= len(generated_description) <= 600
                or not title_text
                or title_text == description_text
                or description_text.startswith("выполнить задачу")
            ):
                raise AIAPIError("AI-модель вернула некорректное название или описание задачи")
            details = {"title": generated_title, "description": generated_description}

        return {
            **details,
            "estimated_points": sum(breakdown.values()),
            "features": features.model_dump(),
            "breakdown": breakdown,
            "explanation": str(data.get("explanation") or ""),
            "model_used": model_used,
            "confidence": conf,
        }

    except (AIRateLimitError, AIAPIError):
        raise
    except Exception as exc:
        if os.getenv("TASK_EVALUATION_MODE", "").strip().lower() in {"gigachat", "yandex"}:
            raise AIAPIError("Не удалось получить оценку задачи от AI-сервиса") from exc
        print(f"analyze_task error: {exc}")
        return {
            "estimated_points": 50,
            "explanation": "Ошибка анализа задачи. Использовано значение по умолчанию.",
            "model_used": "fallback",
            "confidence": 0.0,
        }


def analyze_task_with_commands(
    user_message: str,
    available_statuses: list = None,
    available_tags: list = None,
    *,
    task_description: str = "",
) -> dict:
    """Парсит естественный язык и преобразует его в команду создания задачи с оценкой сложности."""
    del available_statuses, available_tags

    fixed_tags = ["несрочно", "срочно", "очень срочно"]
    fixed_statuses = [
        {"code": "todo", "name": "К выполнению"},
        {"code": "in_progress", "name": "В работе"},
        {"code": "done", "name": "Выполнено"},
    ]
    status_codes = [s["code"] for s in fixed_statuses]
    status_str = ", ".join([f"{s['code']} ({s['name']})" for s in fixed_statuses])
    tags_str = ", ".join(fixed_tags)

    system_prompt = f"""Ты — строгий ассистент для создания задач. Всегда возвращай ТОЛЬКО корректный JSON без пояснений.

ДОСТУПНЫЕ СТАТУСЫ (используй ТОЛЬКО code из списка):
{status_str}

ДОСТУПНЫЕ ТЕГИ СРОЧНОСТИ (ТОЛЬКО в нижнем регистре, ТОЛЬКО из списка):
{tags_str}

ПРАВИЛА:
1. Если запрос содержит оскорбления, травлю, дискриминацию, насилие, незаконные действия или призывы к ним:
   - НЕ СОЗДАВАЙ никаких задач.
   - Возвращай JSON ТОЛЬКО в виде:
     {{
       "reply": "Я не могу помочь с задачами, связанными с оскорблениями, травлей, дискриминацией или вредом другим.",
       "commands": []
     }}

2. due_date: постарайся извлечь из запроса дату и представь ее в формате "ГГГГ-ММ-ДДT00:00:00". Иначе null. Если дата не указана, то due_date = null. Если явно не указан год, то используй текущий год - то есть 2026 год.
3. title — краткий, ясный, без "создай задачу".
4. В поле "tags" указывай ТОЛЬКО один тег срочности, если он явно упомянут:
   - "срочно", "важно", "надо срочно" → ["срочно"]
   - "очень срочно", "критично", "немедленно" → ["очень срочно"]
   - "несрочно", "когда успеешь", "не горит" → ["несрочно"]
   - иначе → []
5. Никогда не добавляй другие теги — только срочность!
6. status_code — ТОЛЬКО один из: {", ".join(status_codes)}
7. Если ты не уверен в срочности или дате, устанавливай:
   - "tags": []
   - "due_date": null
8. Поле "reply" делай кратким:
   - "Создаю задачу '<title>'"
   - "Создаю срочную задачу '<title>'"
   - "Создаю критическую задачу '<title>'"
   - "Не могу создать такую задачу."
9. Если формулировка непонятна, бессмысленна или description пуст — ВОЗВРАЩАЙ:
   {{
     "reply": "Формулировка задачи непонятна. Пожалуйста, переформулируйте запрос более конкретно (что именно нужно сделать, где, к какому результату и в какие сроки прийти).",
     "commands": []
   }}
10. description ДОЛЖНО быть осмысленным, если не удается определить description из запроса, то description = Нет описания.

Формат ответа СТРОГО как в примерах. Никаких отклонений!

{TASK_EXAMPLES}"""

    if task_description:
        user_message = f"{user_message}\nОписание задачи: {task_description}"

    try:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]
        raw_data, _ = _call_llm_with_messages(
            messages, temperature=0.05, max_tokens=3000, json_mode=True
        )

        reply = raw_data.get("reply", "Готов помочь!")
        commands = raw_data.get("commands", [])

        valid_commands = []
        for cmd in commands:
            if cmd.get("action") == "create_task":
                task_data = cmd.get("task_data", {})
                title = task_data.get("title", "")
                description = task_description or task_data.get("description", "")
                complexity = analyze_task(title, description)
                if complexity.get("estimated_points") is None or complexity.get("is_meaningless"):
                    return {
                        "reply": f"Задача бессмысленна или неконкретна: {complexity.get('explanation', 'Не удалось оценить задачу')}",
                        "commands": [],
                    }
                task_data["estimated_points"] = complexity["estimated_points"]
                task_data["description"] = description
                task_data["ai_analysis_metadata"] = complexity
                valid_commands.append(cmd)
            else:
                valid_commands.append(cmd)

        return {"reply": reply, "commands": valid_commands}

    except (AIRateLimitError, AIAPIError):
        raise
    except Exception as exc:
        print(f"analyze_task_with_commands error: {exc}")
        return {
            "reply": "Извините, не удалось обработать ваш запрос.",
            "commands": [],
        }
