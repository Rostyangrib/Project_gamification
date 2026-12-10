"""Клиент Moodle Web Services с явными credentials (для страницы Менеджер)."""

from __future__ import annotations

from typing import Any

import httpx


class MoodleClientError(Exception):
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
        flat: dict[str, Any] = {}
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


def resolve_token(
    url: str,
    credential: str,
    password: str = "",
    service: str = "",
) -> str:
    """
    Если password пустой — credential считается токеном.
    Иначе credential = логин, получаем токен через /login/token.php.
    """
    base = _base_url(url)
    cred = credential.strip()
    if not base or not cred:
        raise MoodleClientError("Укажите URL и токен или логин Moodle")

    if not password.strip():
        return cred

    # A token is always bound to one external service. The mobile service often
    # permits reading courses but not manual enrol/unenrol, so an explicitly
    # configured shortname must never silently fall back to it.
    explicit_service = service.strip()
    services = (
        [explicit_service]
        if explicit_service
        else ["webservice", "rest_api", "moodle_mobile_app", "moodle_mobile"]
    )

    last_error = "Не удалось получить токен Moodle"
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        for svc in services:
            payload = {
                "username": cred,
                "password": password,
                "service": svc,
            }
            # Сначала POST, чтобы пароль не попадал в URL query string и access-логи;
            # GET остаётся как fallback для старых/нестандартных прокси.
            for method in ("POST", "GET"):
                try:
                    if method == "POST":
                        response = client.post(f"{base}/login/token.php", data=payload)
                    else:
                        response = client.get(f"{base}/login/token.php", params=payload)
                except httpx.HTTPError as exc:
                    last_error = f"Не удалось подключиться к Moodle: {exc}"
                    continue

                try:
                    data = response.json()
                except ValueError:
                    snippet = (response.text or "")[:200]
                    last_error = (
                        f"Moodle вернул не-JSON ответ ({response.status_code}). "
                        f"Проверьте URL. Ответ: {snippet or 'пусто'}"
                    )
                    continue

                if not isinstance(data, dict):
                    last_error = "Неожиданный ответ Moodle при получении токена"
                    continue

                token = data.get("token")
                if token:
                    return str(token)

                error = str(data.get("error") or "")
                code = str(data.get("errorcode") or "")
                last_error = _token_error_message(error, code, svc)

                # Неверный логин — нет смысла перебирать другие сервисы
                if code in {"invalidlogin", "invalid_login"} or "invalid login" in error.lower():
                    raise MoodleClientError(last_error)

    raise MoodleClientError(last_error)


def _token_error_message(error: str, code: str, service: str) -> str:
    hints = {
        "servicenotavailable": (
            f"Сервис «{service}» недоступен. В Moodle: Администрирование → "
            "Плагины → Веб-службы → включите службы и добавьте shortname сервиса "
            "(часто moodle_mobile_app), либо используйте готовый токен вместо логина."
        ),
        "enablewsdescription": (
            "Веб-службы отключены в Moodle. Включите: Администрирование → "
            "Дополнительно → Безопасность → HTTP-безопасность / Веб-службы."
        ),
        "invalidlogin": "Неверный логин или пароль Moodle.",
        "invalid_login": "Неверный логин или пароль Moodle.",
        "cannotcreatetoken": (
            f"Для администратора Moodle создайте токен вручную: "
            f"Администрирование → Сервер → Веб-службы → Управление токенами, "
            f"выберите службу «{service}», затем вставьте значение в поле «Токен» MCP."
        ),
        "userisnotconfirmed": "Учётная запись Moodle не подтверждена.",
        "restoredaccount": "Аккаунт Moodle требует восстановления пароля.",
        "accessexception": "У пользователя нет доступа к веб-службам Moodle.",
    }
    if code in hints:
        return hints[code]
    if error:
        return f"{error}" + (f" ({code})" if code else "")
    if code:
        return f"Ошибка Moodle: {code}"
    return f"Не удалось получить токен через сервис «{service}»"


def call(url: str, token: str, function: str, **params: Any) -> Any:
    base = _base_url(url)
    if not base or not token:
        raise MoodleClientError("Задайте URL и токен Moodle")

    payload = {
        "wstoken": token,
        "wsfunction": function,
        "moodlewsrestformat": "json",
        **_prepare_payload(**params),
    }

    try:
        with httpx.Client(timeout=30.0, follow_redirects=True) as client:
            response = client.post(f"{base}/webservice/rest/server.php", data=payload)
            response.raise_for_status()
            if not response.content or not response.content.strip():
                return None
            data = response.json()
    except httpx.HTTPError as exc:
        raise MoodleClientError(f"Ошибка запроса к Moodle: {exc}") from exc
    except ValueError as exc:
        raise MoodleClientError("Moodle вернул не-JSON ответ") from exc

    if isinstance(data, dict) and data.get("exception"):
        error_code = str(data.get("errorcode") or "")
        exception = str(data.get("exception") or "")
        message = str(data.get("message") or "Moodle API error")
        if error_code == "accessexception" or "access" in exception.lower():
            raise MoodleClientError(
                f"Moodle отклонил доступ к функции {function} (Access control exception). "
                "Даже если функция добавлена во внешнюю службу, проверьте, что токен "
                "привязан именно к этой службе, служба включена, пользователь допущен "
                "к ней, а у его системной роли разрешены webservice/rest:use и права, "
                "указанные Moodle для функции. Также проверьте ограничения токена по "
                f"IP и сроку действия. Ответ Moodle: {message}"
            )
        raise MoodleClientError(
            f"Ошибка Moodle в функции {function}: {message}"
            + (f" ({error_code})" if error_code else "")
        )

    return data


def find_user_id_by_email(url: str, token: str, email: str) -> int:
    data = call(
        url,
        token,
        "core_user_get_users",
        criteria=[{"key": "email", "value": email}],
    )
    users = data.get("users") if isinstance(data, dict) else None
    if not users:
        raise MoodleClientError(f"Пользователь Moodle с email {email} не найден")
    return int(users[0]["id"])


def find_user_ids_by_email(url: str, token: str, emails: list[str]) -> dict[str, int]:
    """Return Moodle user IDs keyed by normalized email using one API request."""
    normalized_emails = list(
        dict.fromkeys(email.strip().casefold() for email in emails if email.strip())
    )
    if not normalized_emails:
        return {}

    data = call(
        url,
        token,
        "core_user_get_users_by_field",
        field="email",
        values=normalized_emails,
    )
    if not isinstance(data, list):
        raise MoodleClientError("Неожиданный ответ при получении пользователей Moodle")

    result: dict[str, int] = {}
    for user in data:
        if not isinstance(user, dict):
            continue
        email = str(user.get("email") or "").strip().casefold()
        user_id = user.get("id")
        if email and user_id is not None:
            result[email] = int(user_id)
    return result


def ensure_user(
    url: str,
    token: str,
    *,
    username: str,
    email: str,
    password: str,
    first_name: str,
    last_name: str,
) -> int:
    """Возвращает Moodle ID по email либо создаёт пользователя и берёт ID ответа."""

    normalized_email = email.strip().casefold()
    existing = find_user_ids_by_email(url, token, [normalized_email])
    if normalized_email in existing:
        return existing[normalized_email]

    data = call(
        url,
        token,
        "core_user_create_users",
        users=[
            {
                "username": username,
                "email": email,
                "password": password,
                "firstname": first_name,
                "lastname": last_name,
            }
        ],
    )
    if not isinstance(data, list) or not data or not isinstance(data[0], dict):
        raise MoodleClientError("Moodle не вернул ID созданного пользователя")
    raw_id = data[0].get("id")
    if raw_id is None:
        raise MoodleClientError("Moodle не вернул ID созданного пользователя")
    return int(raw_id)


def list_courses(url: str, token: str) -> list[dict[str, Any]]:
    data = call(url, token, "core_course_get_courses")
    if not isinstance(data, list):
        raise MoodleClientError("Неожиданный ответ при получении курсов")
    courses = []
    for course in data:
        if not isinstance(course, dict):
            continue
        course_id = course.get("id")
        if course_id in (None, 1):
            continue
        courses.append(
            {
                "id": int(course_id),
                "fullname": course.get("fullname") or course.get("shortname") or f"Курс {course_id}",
                "shortname": course.get("shortname") or "",
            }
        )
    return courses


def list_user_courses(url: str, token: str, userid: int) -> list[dict[str, Any]]:
    data = call(url, token, "core_enrol_get_users_courses", userid=userid)
    if not isinstance(data, list):
        raise MoodleClientError("Неожиданный ответ при получении курсов пользователя")
    courses = []
    for course in data:
        if not isinstance(course, dict):
            continue
        course_id = course.get("id")
        if course_id is None:
            continue
        courses.append(
            {
                "id": int(course_id),
                "fullname": course.get("fullname") or course.get("shortname") or f"Курс {course_id}",
                "shortname": course.get("shortname") or "",
                "progress": course.get("progress"),
            }
        )
    return courses


def enrol_user(url: str, token: str, userid: int, courseid: int, roleid: int = 5) -> None:
    call(
        url,
        token,
        "enrol_manual_enrol_users",
        enrolments=[
            {
                "roleid": roleid,
                "userid": userid,
                "courseid": courseid,
            }
        ],
    )


def unenrol_user(url: str, token: str, userid: int, courseid: int) -> None:
    call(
        url,
        token,
        "enrol_manual_unenrol_users",
        enrolments=[
            {
                "userid": userid,
                "courseid": courseid,
            }
        ],
    )
