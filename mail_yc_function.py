"""POST на Cloud Function: .env YC_MAIL_FUNCTION_URL, опционально YC_MAIL_FUNCTION_API_KEY."""

import json
import logging
import os
import threading
from typing import Any, Optional
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)


class MailFunctionError(RuntimeError):
    pass


def invoke_mail_function(
    *,
    to_email: str,
    subject: str,
    message: str,
    html: Optional[str] = None,
    sender: Optional[str] = None,
    timeout_seconds: float = 30.0,
) -> dict[str, Any]:
    url = (os.getenv("YC_MAIL_FUNCTION_URL") or "").strip()
    if not url:
        raise MailFunctionError("YC_MAIL_FUNCTION_URL не задан")

    payload: dict[str, Any] = {"to": to_email.strip(), "subject": subject, "message": message}
    if html is not None:
        payload["html"] = html
    if sender:
        payload["from"] = sender.strip()

    headers = {"Content-Type": "application/json"}
    key = (os.getenv("YC_MAIL_FUNCTION_API_KEY") or "").strip()
    if key:
        headers["Authorization"] = f"Api-Key {key}"

    host = urlparse(url).netloc or url[:48]
    logger.debug("mail: POST host=%s subject=%r", host, subject)

    try:
        r = requests.post(url, json=payload, headers=headers, timeout=timeout_seconds)
    except requests.RequestException as exc:
        raise MailFunctionError(f"Ошибка сети при отправке почты: {exc}") from exc

    if r.status_code >= 400:
        raise MailFunctionError(f"HTTP {r.status_code}: {(r.text or '')[:500]}")

    try:
        data = r.json()
    except json.JSONDecodeError:
        return {"raw": r.text}

    if isinstance(data, dict):
        sc = data.get("statusCode")
        if sc is not None:
            try:
                status_code = int(sc)
            except (TypeError, ValueError):
                status_code = 200
            if status_code >= 400:
                raise MailFunctionError(str(data.get("body", data)))
    return data


def schedule_task_assigned_email(to_email: str, title: str, due_str: str, status_name: str) -> None:
    """Почта в daemon-потоке (стабильнее, чем FastAPI BackgroundTasks при uvicorn --workers > 1)."""
    threading.Thread(
        target=send_task_assigned_email,
        args=(to_email, title, due_str, status_name),
        daemon=True,
    ).start()


def send_task_assigned_email(to_email: str, title: str, due_str: str, status_name: str) -> None:
    """Синхронная отправка; без URL или при ошибке не падает."""
    if not (os.getenv("YC_MAIL_FUNCTION_URL") or "").strip():
        logger.debug("mail[task]: пропуск — YC_MAIL_FUNCTION_URL не задан")
        return
    subject = f"Новая задача: {title}"
    body = f"Вам назначена задача «{title}».\nСрок: {due_str}\nСтатус: {status_name}"
    try:
        invoke_mail_function(to_email=to_email, subject=subject, message=body)
    except Exception as e:
        logger.warning("mail[task]: сбой отправки уведомления: %s", e)


def schedule_roadmap_activated_email(
    to_email: str,
    employee_name: str,
    role_title: str,
    items_count: int,
    target_date_str: str,
    is_manager: bool = False,
) -> None:
    """Неблокирующее уведомление о запуске карты развития сотруднику или руководителю."""
    if not to_email or not str(to_email).strip():
        return
    threading.Thread(
        target=send_roadmap_activated_email,
        args=(to_email, employee_name, role_title, items_count, target_date_str, is_manager),
        daemon=True,
    ).start()


def send_roadmap_activated_email(
    to_email: str,
    employee_name: str,
    role_title: str,
    items_count: int,
    target_date_str: str,
    is_manager: bool = False,
) -> None:
    """Синхронная отправка уведомления о запуске карты развития; без URL не падает."""
    if not (os.getenv("YC_MAIL_FUNCTION_URL") or "").strip():
        logger.debug("mail[roadmap]: пропуск — YC_MAIL_FUNCTION_URL не задан")
        return
    if is_manager:
        subject = f"Запущена карта развития: {employee_name} ({role_title})"
        body = (
            f"Для сотрудника {employee_name} запущена карта развития на должность «{role_title}».\n"
            f"Количество шагов: {items_count}\n"
            f"Плановый срок завершения: {target_date_str}"
        )
    else:
        subject = f"Вам назначена карта развития: {role_title}"
        body = (
            f"Здравствуйте, {employee_name}!\n"
            f"Для вас запущена карта развития на должность «{role_title}».\n"
            f"Количество шагов: {items_count}\n"
            f"Плановый срок завершения: {target_date_str}"
        )
    try:
        invoke_mail_function(to_email=to_email, subject=subject, message=body)
    except Exception as e:
        logger.warning("mail[roadmap]: сбой отправки уведомления: %s", e)
