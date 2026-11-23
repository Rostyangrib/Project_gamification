import logging
import os
import re
from datetime import datetime, timezone
from typing import Any, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)


class MoodleAPIError(Exception):
    """Ошибка ответа Moodle Web Services (бизнес-логика или неверный JSON)."""


def _moodle_config() -> Tuple[str, str]:
    raw_url = (
        os.getenv("MOODLE_URL") or os.getenv("MOODLE_WS_URL") or ""
    ).strip().rstrip("/")
    if raw_url and not raw_url.endswith("/webservice/rest/server.php"):
        url = f"{raw_url}/webservice/rest/server.php"
    else:
        url = raw_url
    token = (
        os.getenv("MOODLE_TOKEN") or os.getenv("MOODLE_WS_TOKEN") or ""
    ).strip()
    return url, token


def moodle_sync_enabled() -> bool:
    url, token = _moodle_config()
    return bool(url and token)


def find_moodle_user_ids_by_email(emails: list[str]) -> dict[str, int]:
    """Получает Moodle ID пользователей по email одним REST-запросом."""

    url, token = _moodle_config()
    if not url or not token:
        raise MoodleAPIError("Moodle не настроен")

    normalized = list(
        dict.fromkeys(email.strip().casefold() for email in emails if email.strip())
    )
    if not normalized:
        return {}

    data: dict[str, str] = {
        "wstoken": token,
        "wsfunction": "core_user_get_users_by_field",
        "moodlewsrestformat": "json",
        "field": "email",
    }
    data.update({f"values[{index}]": email for index, email in enumerate(normalized)})

    try:
        with httpx.Client(timeout=30.0, follow_redirects=True) as client:
            response = client.post(url, data=data)
            response.raise_for_status()
            body: Any = response.json()
    except httpx.HTTPError as exc:
        raise MoodleAPIError(f"Ошибка запроса к Moodle: {exc}") from exc
    except ValueError as exc:
        raise MoodleAPIError("Moodle вернул не-JSON ответ") from exc

    if isinstance(body, dict) and body.get("exception"):
        raise MoodleAPIError(body.get("message") or str(body))
    if not isinstance(body, list):
        raise MoodleAPIError(f"Неожиданный ответ Moodle: {body!r}")

    result: dict[str, int] = {}
    for item in body:
        if not isinstance(item, dict):
            continue
        email = str(item.get("email") or "").strip().casefold()
        raw_id = item.get("id")
        if email and raw_id is not None:
            result[email] = int(raw_id)
    return result


def moodle_username_from_email(email: str) -> str:
    """Логин Moodle: допустимые символы, без пробелов; из email."""
    s = email.lower().strip()
    s = s.replace("@", "_").replace(".", "_")
    s = re.sub(r"[^a-z0-9_.-]", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    if not s:
        s = "user"
    return s[:100]


def register_user_in_moodle(
    *,
    username: str,
    email: str,
    password: str,
    first_name: str,
    last_name: str,
) -> Optional[int]:
    """
    POST на Moodle REST server.php. Параметры как у core_user_create_users.
    Поле users[0][username] в Moodle совпадает с username в локальной БД.
    Ничего не делает, если MOODLE_WS_URL или MOODLE_WS_TOKEN не заданы.
    Возвращает id пользователя в Moodle или None, если синхронизация отключена.
    """
    url, token = _moodle_config()
    if not url or not token:
        return None

    data = {
        "wstoken": token,
        "wsfunction": "core_user_create_users",
        "moodlewsrestformat": "json",
        "users[0][username]": username,
        "users[0][password]": password,
        "users[0][firstname]": first_name,
        "users[0][lastname]": last_name,
        "users[0][email]": email,
    }

    try:
        with httpx.Client(timeout=30.0) as client:
            response = client.post(url, data=data)
    except httpx.HTTPError as e:
        logger.exception("Moodle HTTP error: %s", e)
        raise MoodleAPIError("Не удалось выполнить запрос к Moodle") from e

    if response.status_code >= 400:
        raise MoodleAPIError(
            f"Moodle HTTP {response.status_code}: {response.text[:500]}"
        )

    try:
        body: Any = response.json()
    except ValueError as e:
        raise MoodleAPIError(f"Некорректный ответ Moodle: {response.text[:200]}") from e

    if isinstance(body, dict) and body.get("exception"):
        msg = body.get("message") or str(body)
        raise MoodleAPIError(msg)

    if isinstance(body, list) and body:
        first = body[0]
        if isinstance(first, dict) and first.get("exception"):
            raise MoodleAPIError(first.get("message") or str(first))
        if isinstance(first, dict):
            raw_id = first.get("id")
            if raw_id is None:
                raise MoodleAPIError("Moodle не вернул id созданного пользователя")
            try:
                return int(raw_id)
            except (TypeError, ValueError) as e:
                raise MoodleAPIError(f"Некорректный id в ответе Moodle: {raw_id!r}") from e

    raise MoodleAPIError(f"Неожиданный ответ Moodle: {body!r}")


def ensure_moodle_user(
    *,
    username: str,
    email: str,
    password: str,
    first_name: str,
    last_name: str,
) -> Optional[int]:
    """Возвращает ID существующего Moodle-пользователя или создаёт нового."""

    if not moodle_sync_enabled():
        return None
    existing = find_moodle_user_ids_by_email([email])
    moodle_id = existing.get(email.strip().casefold())
    if moodle_id is not None:
        return moodle_id
    return register_user_in_moodle(
        username=username,
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
    )


def list_moodle_courses() -> list[dict[str, Any]]:
    """GET core_course_get_courses — список курсов для выбора в UI."""
    url, token = _moodle_config()
    if not url or not token:
        raise MoodleAPIError("Moodle не настроен")

    params = {
        "wstoken": token,
        "wsfunction": "core_course_get_courses",
        "moodlewsrestformat": "json",
    }
    try:
        with httpx.Client(timeout=30.0) as client:
            response = client.get(url, params=params)
    except httpx.HTTPError as e:
        logger.exception("Moodle HTTP error: %s", e)
        raise MoodleAPIError("Не удалось выполнить запрос к Moodle") from e

    if response.status_code >= 400:
        raise MoodleAPIError(
            f"Moodle HTTP {response.status_code}: {response.text[:500]}"
        )

    try:
        body: Any = response.json()
    except ValueError as e:
        raise MoodleAPIError(f"Некорректный ответ Moodle: {response.text[:200]}") from e

    if isinstance(body, dict) and body.get("exception"):
        raise MoodleAPIError(body.get("message") or str(body))

    if not isinstance(body, list):
        raise MoodleAPIError(f"Неожиданный ответ Moodle: {body!r}")

    out: list[dict[str, Any]] = []
    for c in body:
        if not isinstance(c, dict):
            continue
        raw_id = c.get("id")
        if raw_id is None:
            continue
        try:
            cid = int(raw_id)
        except (TypeError, ValueError):
            continue
        out.append(
            {
                "id": cid,
                "fullname": str(c.get("fullname") or ""),
                "shortname": str(c.get("shortname") or ""),
            }
        )
    return out


def _parse_completion_counts(body: dict[str, Any]) -> tuple[float, int, int, bool]:
    """
    Из ответа core_completion_get_course_completion_status считает долю выполненных критериев.
    Возвращает (процент 0..100, выполнено, всего, флаг completed из Moodle).
    """
    cs = body.get("completionstatus")
    if not isinstance(cs, dict):
        return 0.0, 0, 0, False

    overall = bool(cs.get("completed"))
    completions = cs.get("completions")
    if not isinstance(completions, list) or len(completions) == 0:
        return (100.0 if overall else 0.0), int(overall), max(1, int(overall)), overall

    done = 0
    total = 0
    for item in completions:
        if not isinstance(item, dict):
            continue
        total += 1
        raw = item.get("complete")
        if raw in (1, True, "1", "true"):
            done += 1

    if total == 0:
        return (100.0 if overall else 0.0), int(overall), max(1, int(overall)), overall

    pct = round(100.0 * done / total, 1)
    return pct, done, total, overall


def list_moodle_user_courses(moodle_user_id: int) -> list[dict[str, Any]]:
    """core_enrol_get_users_courses — курсы, на которые зачислён пользователь Moodle."""
    url, token = _moodle_config()
    if not url or not token:
        raise MoodleAPIError("Moodle не настроен")

    params = {
        "wstoken": token,
        "wsfunction": "core_enrol_get_users_courses",
        "moodlewsrestformat": "json",
        "userid": str(moodle_user_id),
    }
    try:
        with httpx.Client(timeout=30.0) as client:
            response = client.get(url, params=params)
    except httpx.HTTPError as e:
        logger.exception("Moodle HTTP error: %s", e)
        raise MoodleAPIError("Не удалось выполнить запрос к Moodle") from e

    if response.status_code >= 400:
        raise MoodleAPIError(
            f"Moodle HTTP {response.status_code}: {response.text[:500]}"
        )

    try:
        body: Any = response.json()
    except ValueError as e:
        raise MoodleAPIError(f"Некорректный ответ Moodle: {response.text[:200]}") from e

    if isinstance(body, dict) and body.get("exception"):
        raise MoodleAPIError(body.get("message") or str(body))

    if not isinstance(body, list):
        raise MoodleAPIError(f"Неожиданный ответ Moodle: {body!r}")

    out: list[dict[str, Any]] = []
    for c in body:
        if not isinstance(c, dict):
            continue
        raw_id = c.get("id")
        if raw_id is None:
            continue
        try:
            cid = int(raw_id)
        except (TypeError, ValueError):
            continue
        out.append(
            {
                "id": cid,
                "fullname": str(c.get("fullname") or ""),
                "shortname": str(c.get("shortname") or ""),
            }
        )
    return out


def _get_moodle_completion_payload(
    function: str, moodle_user_id: int, course_id: int
) -> dict[str, Any]:
    url, token = _moodle_config()
    if not url or not token:
        raise MoodleAPIError("Moodle не настроен")

    data = {
        "wstoken": token,
        "wsfunction": function,
        "moodlewsrestformat": "json",
        "userid": str(moodle_user_id),
        "courseid": str(course_id),
    }
    try:
        with httpx.Client(timeout=30.0) as client:
            response = client.post(url, data=data)
    except httpx.HTTPError as e:
        logger.exception("Moodle HTTP error: %s", e)
        raise MoodleAPIError("Не удалось выполнить запрос к Moodle") from e

    if response.status_code >= 400:
        raise MoodleAPIError(
            f"Moodle HTTP {response.status_code}: {response.text[:500]}"
        )

    try:
        body: Any = response.json()
    except ValueError as e:
        raise MoodleAPIError(f"Некорректный ответ Moodle: {response.text[:200]}") from e

    if isinstance(body, dict) and body.get("exception"):
        raise MoodleAPIError(body.get("message") or str(body))

    if not isinstance(body, dict):
        raise MoodleAPIError(f"Неожиданный ответ Moodle: {body!r}")

    return body


def get_moodle_course_completion_payload(
    moodle_user_id: int, course_id: int
) -> dict[str, Any]:
    return _get_moodle_completion_payload(
        "core_completion_get_course_completion_status", moodle_user_id, course_id
    )


def moodle_completed_activities(
    moodle_user_id: int, course_id: int
) -> list[tuple[int, datetime]]:
    body = _get_moodle_completion_payload(
        "core_completion_get_activities_completion_status", moodle_user_id, course_id
    )
    statuses = body.get("statuses")
    if not isinstance(statuses, list):
        raise MoodleAPIError("Moodle не вернул статусы учебных действий")

    completions = []
    for item in statuses:
        if not isinstance(item, dict) or item.get("state") not in (1, 2, 3, "1", "2", "3"):
            continue
        try:
            activity_id = int(item.get("cmid"))
            timestamp = int(item.get("timecompleted"))
            if activity_id > 0 and timestamp > 0:
                completions.append((activity_id, datetime.fromtimestamp(timestamp, timezone.utc)))
        except (TypeError, ValueError, OverflowError, OSError):
            continue
    return completions


def moodle_completion_summary(
    moodle_user_id: int, course_id: int
) -> tuple[float, int, int, bool]:
    body = get_moodle_course_completion_payload(moodle_user_id, course_id)
    return _parse_completion_counts(body)


def moodle_completion_pie_rows(
    moodle_user_id: int, course_id: int
) -> list[dict[str, Any]]:
    """
    Одна строка с двумя числовыми полями — Grafana pie строит два сегмента
    и позволяет задать цвет по имени поля (byName).
    """
    pct, _done, total, overall = moodle_completion_summary(moodle_user_id, course_id)
    remaining = max(0.0, round(100.0 - pct, 1))
    if total == 0 and overall:
        pct, remaining = 100.0, 0.0
    return [{"Выполнено": float(pct), "Осталось": float(remaining)}]


def moodle_enrolled_user_ids_with_capability(course_id: int, capability: str) -> list[int]:
    """
    core_enrol_get_enrolled_users с опцией withcapability — id пользователей, у которых в контексте курса
    есть указанная capability (например права преподавателя с редактированием).

    Требует у пользователя токена веб-сервиса Moodle права moodle/role:review в контексте курса
    (у типичного администратора сервиса это есть).
    """
    url, token = _moodle_config()
    if not url or not token:
        raise MoodleAPIError("Moodle не настроен")

    data = {
        "wstoken": token,
        "wsfunction": "core_enrol_get_enrolled_users",
        "moodlewsrestformat": "json",
        "courseid": str(course_id),
        "options[0][name]": "withcapability",
        "options[0][value]": capability,
    }
    try:
        with httpx.Client(timeout=30.0) as client:
            response = client.post(url, data=data)
    except httpx.HTTPError as e:
        logger.exception("Moodle HTTP error: %s", e)
        raise MoodleAPIError("Не удалось выполнить запрос к Moodle") from e

    if response.status_code >= 400:
        raise MoodleAPIError(
            f"Moodle HTTP {response.status_code}: {response.text[:500]}"
        )

    try:
        body: Any = response.json()
    except ValueError as e:
        raise MoodleAPIError(f"Некорректный ответ Moodle: {response.text[:200]}") from e

    if isinstance(body, dict) and body.get("exception"):
        raise MoodleAPIError(body.get("message") or str(body))

    if not isinstance(body, list):
        raise MoodleAPIError(f"Неожиданный ответ Moodle: {body!r}")

    ids: list[int] = []
    for u in body:
        if not isinstance(u, dict):
            continue
        raw_id = u.get("id")
        if raw_id is None:
            continue
        try:
            ids.append(int(raw_id))
        except (TypeError, ValueError):
            continue
    return ids


def list_moodle_courses_for_editing_teacher(moodle_user_id: int) -> list[dict[str, Any]]:
    """
    Курсы из core_course_get_courses, отфильтрованные: текущий пользователь Moodle (moodle_user_id)
    входит в список core_enrol_get_enrolled_users с withcapability из _moodle_enrol_teacher_withcapability().
    """
    capability = "moodle/course:update"
    all_courses = list_moodle_courses()
    filtered: list[dict[str, Any]] = []
    for c in all_courses:
        cid = c["id"]
        try:
            teacher_ids = moodle_enrolled_user_ids_with_capability(cid, capability)
        except MoodleAPIError as e:
            logger.warning(
                "Пропуск курса Moodle id=%s при проверке преподавателя: %s", cid, e
            )
            continue
        if moodle_user_id in teacher_ids:
            filtered.append(c)
    return filtered


def enrol_user_in_moodle_course(*, moodle_user_id: int, course_id: int) -> None:
    """POST enrol_manual_enrol_users (roleid=5 — студент)."""
    url, token = _moodle_config()
    if not url or not token:
        raise MoodleAPIError("Moodle не настроен")

    data = {
        "wstoken": token,
        "wsfunction": "enrol_manual_enrol_users",
        "moodlewsrestformat": "json",
        "enrolments[0][roleid]": "5",
        "enrolments[0][userid]": str(moodle_user_id),
        "enrolments[0][courseid]": str(course_id),
    }

    try:
        with httpx.Client(timeout=30.0) as client:
            response = client.post(url, data=data)
    except httpx.HTTPError as e:
        logger.exception("Moodle HTTP error: %s", e)
        raise MoodleAPIError("Не удалось выполнить запрос к Moodle") from e

    if response.status_code >= 400:
        raise MoodleAPIError(
            f"Moodle HTTP {response.status_code}: {response.text[:500]}"
        )

    if not response.content or not response.content.strip():
        return

    try:
        body: Any = response.json()
    except ValueError:
        return

    if body is None:
        return

    if isinstance(body, dict) and body.get("exception"):
        raise MoodleAPIError(body.get("message") or str(body))
