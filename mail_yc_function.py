"""POST на Cloud Function: .env YC_MAIL_FUNCTION_URL, опционально YC_MAIL_FUNCTION_API_KEY."""

import json
import logging
import os
import sys
import threading
from typing import Any, Optional
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)


def _mail_dbg(msg: str) -> None:
    """Всегда видно в docker logs / терминале (stderr)."""
    print(msg, file=sys.stderr, flush=True)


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
    _mail_dbg(
        f"[mail] HTTP → host={host}\n"
        f"  to={payload['to']!r}\n"
        f"  subject={payload['subject']!r}\n"
        f"  message={payload['message']!r}"
    )

    r = requests.post(url, json=payload, headers=headers, timeout=timeout_seconds)
    snippet = (r.text or "")[:400]
    _mail_dbg(f"[mail] HTTP ← status={r.status_code} body[:400]={snippet!r}")
    if r.status_code >= 400:
        raise MailFunctionError(f"HTTP {r.status_code}: {(r.text or '')[:500]}")

    try:
        data = r.json()
    except json.JSONDecodeError:
        _mail_dbg(f"[mail] ответ не JSON, сырой текст (начало): {snippet!r}")
        return {"raw": r.text}

    if isinstance(data, dict):
        sc = data.get("statusCode")
        if sc is not None and int(sc) >= 400:
            raise MailFunctionError(str(data.get("body", data)))
        _mail_dbg(f"[mail] JSON ответ: {data!r}")
    return data


def schedule_task_assigned_email(to_email: str, title: str, due_str: str, status_name: str) -> None:
    """Почта в daemon-потоке (стабильнее, чем FastAPI BackgroundTasks при uvicorn --workers > 1)."""
    threading.Thread(
        target=send_task_assigned_email,
        args=(to_email, title, due_str, status_name),
        daemon=True,
    ).start()


def send_task_assigned_email(to_email: str, title: str, due_str: str, status_name: str) -> None:
    """Синхронная отправка; без URL или при ошибке не падает (лог в stderr)."""
    if not (os.getenv("YC_MAIL_FUNCTION_URL") or "").strip():
        _mail_dbg("[mail] task: пропуск — YC_MAIL_FUNCTION_URL не задан")
        logger.warning("mail[task]: пропуск — YC_MAIL_FUNCTION_URL не задан")
        return
    subject = f"Новая задача: {title}"
    body = f"Вам назначена задача «{title}».\nСрок: {due_str}\nСтатус: {status_name}"
    _mail_dbg(f"[mail] task: фоновая отправка\nto={to_email!r}\ntheme={subject!r}\n---\n{body}\n---")
    try:
        invoke_mail_function(to_email=to_email, subject=subject, message=body)
        _mail_dbg(f"[mail] task: invoke завершился без исключения to={to_email!r}")
    except Exception as e:
        _mail_dbg(f"[mail] task: ОШИБКА to={to_email!r}: {e!r}")
        logger.warning("mail[task]: сбой to=%s: %s", to_email, e, exc_info=True)
