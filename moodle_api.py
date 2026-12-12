from datetime import datetime, timezone
import logging
import os
from typing import Any, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)


class MoodleAPIError(Exception):
    """Ошибка ответа Moodle Web Services (бизнес-логика или неверный JSON)."""


def _moodle_config() -> Tuple[str, str]:
    raw_url = (os.getenv("MOODLE_URL") or os.getenv("MOODLE_WS_URL") or "").strip().rstrip("/")
    if raw_url and not raw_url.endswith("/webservice/rest/server.php"):
        url = f"{raw_url}/webservice/rest/server.php"
    else:
        url = raw_url
    token = (os.getenv("MOODLE_TOKEN") or os.getenv("MOODLE_WS_TOKEN") or "").strip()
    return url, token


def moodle_sync_enabled() -> bool:
    url, token = _moodle_config()
    return bool(url and token)


def _moodle_call(
    wsfunction: str,
    params: Optional[dict[str, str]] = None,
    *,
    allow_empty: bool = False,
) -> Any:
    """Единый POST-вызов Moodle REST API (wstoken всегда в теле, не в query string)."""
    url, token = _moodle_config()
    if not url or not token:
        raise MoodleAPIError("Moodle не настроен")

    data: dict[str, str] = {
        "wstoken": token,
        "wsfunction": wsfunction,
        "moodlewsrestformat": "json",
    }
    if params:
        data.update(params)

    try:
        with httpx.Client(timeout=30.0, follow_redirects=True) as client:
            response = client.post(url, data=data)
    except httpx.HTTPError as exc:
        logger.exception("Moodle HTTP error: %s", exc)
        raise MoodleAPIError(f"Ошибка запроса к Moodle: {exc}") from exc

    if response.status_code >= 400:
        raise MoodleAPIError(f"Moodle HTTP {response.status_code}: {response.text[:500]}")

    if allow_empty and (not response.content or not response.content.strip()):
        return None

    try:
        body: Any = response.json()
    except ValueError as exc:
        raise MoodleAPIError(f"Некорректный ответ Moodle: {response.text[:200]}") from exc

    if isinstance(body, dict) and body.get("exception"):
        raise MoodleAPIError(body.get("message") or str(body))
    return body


def _parse_courses(body: Any) -> list[dict[str, Any]]:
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
        out.append({
            "id": cid,
            "fullname": str(c.get("fullname") or ""),
            "shortname": str(c.get("shortname") or ""),
        })
    return out


def find_moodle_user_ids_by_email(emails: list[str]) -> dict[str, int]:
    """Получает Moodle ID пользователей по email одним REST-запросом."""
    normalized = list(dict.fromkeys(email.strip().casefold() for email in emails if email.strip()))
    if not normalized:
        return {}

    params = {"field": "email", **{f"values[{idx}]": email for idx, email in enumerate(normalized)}}
    body = _moodle_call("core_user_get_users_by_field", params)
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


def register_user_in_moodle(
    *,
    username: str,
    email: str,
    password: str,
    first_name: str,
    last_name: str,
) -> Optional[int]:
    """Создаёт пользователя в Moodle через core_user_create_users; возвращает moodle_id или None."""
    if not moodle_sync_enabled():
        return None

    body = _moodle_call(
        "core_user_create_users",
        {
            "users[0][username]": username,
            "users[0][password]": password,
            "users[0][firstname]": first_name,
            "users[0][lastname]": last_name,
            "users[0][email]": email,
        },
    )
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
            except (TypeError, ValueError) as exc:
                raise MoodleAPIError(f"Некорректный id в ответе Moodle: {raw_id!r}") from exc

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
    """core_course_get_courses — список курсов для выбора в UI."""
    return _parse_courses(_moodle_call("core_course_get_courses"))


def _parse_completion_counts(body: dict[str, Any]) -> tuple[float, int, int, bool]:
    """Из ответа core_completion_get_course_completion_status считает долю выполненных критериев."""
    cs = body.get("completionstatus")
    if not isinstance(cs, dict):
        return 0.0, 0, 0, False

    overall = bool(cs.get("completed"))
    completions = cs.get("completions")
    if not isinstance(completions, list) or len(completions) == 0:
        return (100.0, 1, 1, True) if overall else (0.0, 0, 0, False)

    done = 0
    total = 0
    for item in completions:
        if not isinstance(item, dict):
            continue
        total += 1
        if item.get("complete") in (1, True, "1", "true"):
            done += 1

    if total == 0:
        return (100.0, 1, 1, True) if overall else (0.0, 0, 0, False)

    return round(100.0 * done / total, 1), done, total, overall


def list_moodle_user_courses(moodle_user_id: int) -> list[dict[str, Any]]:
    """core_enrol_get_users_courses — курсы, на которые зачислён пользователь Moodle."""
    return _parse_courses(_moodle_call("core_enrol_get_users_courses", {"userid": str(moodle_user_id)}))


def _get_moodle_completion_payload(
    function: str, moodle_user_id: int, course_id: int
) -> dict[str, Any]:
    body = _moodle_call(
        function,
        {"userid": str(moodle_user_id), "courseid": str(course_id)},
    )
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
    """Одна строка с двумя числовыми полями — Grafana pie строит два сегмента."""
    pct, _done, _total, _overall = moodle_completion_summary(moodle_user_id, course_id)
    remaining = max(0.0, round(100.0 - pct, 1))
    return [{"Выполнено": float(pct), "Осталось": float(remaining)}]


def moodle_enrolled_user_ids_with_capability(course_id: int, capability: str) -> list[int]:
    """core_enrol_get_enrolled_users с опцией withcapability."""
    body = _moodle_call(
        "core_enrol_get_enrolled_users",
        {
            "courseid": str(course_id),
            "options[0][name]": "withcapability",
            "options[0][value]": capability,
        },
    )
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
    """Курсы из core_course_get_courses, где moodle_user_id имеет право moodle/course:update."""
    capability = "moodle/course:update"
    all_courses = list_moodle_courses()
    filtered: list[dict[str, Any]] = []
    for c in all_courses:
        cid = c["id"]
        try:
            teacher_ids = moodle_enrolled_user_ids_with_capability(cid, capability)
        except MoodleAPIError as exc:
            logger.warning("Пропуск курса Moodle id=%s при проверке преподавателя: %s", cid, exc)
            continue
        if moodle_user_id in teacher_ids:
            filtered.append(c)
    return filtered


def enrol_user_in_moodle_course(
    *,
    moodle_user_id: int,
    course_id: int,
    timeend: int | None = None,
) -> None:
    """POST enrol_manual_enrol_users (roleid=5 — студент)."""
    params = {
        "enrolments[0][roleid]": "5",
        "enrolments[0][userid]": str(moodle_user_id),
        "enrolments[0][courseid]": str(course_id),
    }
    if timeend is not None:
        params["enrolments[0][timeend]"] = str(int(timeend))
    _moodle_call(
        "enrol_manual_enrol_users",
        params,
        allow_empty=True,
    )
