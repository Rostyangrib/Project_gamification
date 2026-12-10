from datetime import datetime, timezone
import logging
import os
import re
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
import requests
from sqlalchemy.orm import Session

from database import Competition, Tag, Task, TaskStatus, TaskStatusHistory, TaskTag, User
from db import get_db
from dependencies import get_current_user
from mail_yc_function import schedule_task_assigned_email
from ml.ai_analyzer import (
    YandexAPIError,
    YandexRateLimitError,
    analyze_task,
    analyze_task_with_commands,
    direct_task_points as _direct_task_points,
    task_evaluation_enabled,
)
from schemas import TaskResponse

logger = logging.getLogger(__name__)
router = APIRouter()

_BANNED_FRAGMENTS = ("покур", "раскур", "курить", "курев", "сигарет", "кальян")


class ChatMessage(BaseModel):
    message: str
    user_ids: Optional[List[int]] = None
    due_date: Optional[datetime] = None
    competition_id: Optional[int] = None
    tag_ids: Optional[List[int]] = None


class ChatResponse(BaseModel):
    reply: str
    task_created: TaskResponse | None = None


def _direct_task_mode() -> bool:
    """Whether task creation parses the form request locally."""
    return os.getenv("TASK_CREATION_MODE", "ai").strip().lower() == "direct"


def _direct_task_title(message: str) -> str:
    text = re.sub(r"\s+", " ", message).strip()
    quoted = re.search(r'[«"]\s*(.+?)\s*[»"]', text)
    if quoted:
        return quoted.group(1).strip()

    text = re.sub(
        r"^(?:создай|создать|добавь|добавить)\s+(?:мне\s+)?(?:задачу|задание)\s*[:\-]?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    return text.strip(" \t\r\n\"'«».,") or "Тестовая задача"


def _direct_task_response(message: str) -> dict:
    title = _direct_task_title(message)
    evaluate = task_evaluation_enabled()
    task_data = {
        "title": title,
        "description": f"Выполнить задачу «{title}»." if evaluate else f"Тестовая задача: {title}",
        "status_code": "todo",
        "tags": [],
    }
    if not evaluate:
        task_data["estimated_points"] = _direct_task_points()
    return {
        "reply": "" if evaluate else "Тестовый режим: задача создаётся без обращения к AI.",
        "commands": [{"action": "create_task", "task_data": task_data}],
    }


def _task_command_response(message: str, statuses: list[dict], tags: list[str]) -> dict:
    if _direct_task_mode():
        return _direct_task_response(message)
    return analyze_task_with_commands(
        user_message=message,
        available_statuses=statuses,
        available_tags=tags,
    )


@router.post("/api/chat", response_model=ChatResponse)
@router.post("/chat", response_model=ChatResponse)
def chat_with_ai(
    chat: ChatMessage,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Принимает естественный язык и создаёт задачу."""
    actor: User = current_user["user"]
    is_privileged = current_user["role"] in ("admin", "manager")

    if chat.user_ids:
        requested_ids = list(dict.fromkeys(chat.user_ids))
        if not is_privileged and any(uid != actor.id for uid in requested_ids):
            raise HTTPException(
                status_code=403,
                detail="Назначать задачи другим пользователям могут только менеджеры и администраторы",
            )
        user_ids_to_create = requested_ids
    else:
        user_ids_to_create = [actor.id]

    direct_mode = _direct_task_mode()
    statuses = [] if direct_mode else [{"code": s.code, "name": s.name} for s in db.query(TaskStatus).all()]
    tags = [] if direct_mode else [t.name for t in db.query(Tag).all()]

    try:
        ai_response = _task_command_response(chat.message, statuses, tags)
    except YandexRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="Слишком много запросов к AI. Пожалуйста, подождите несколько секунд и попробуйте снова.",
        ) from exc
    except YandexAPIError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Ошибка при обращении к AI сервису: {exc}",
        ) from exc
    except requests.exceptions.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 429:
            raise HTTPException(
                status_code=429,
                detail="Слишком много запросов к AI. Пожалуйста, подождите несколько секунд и попробуйте снова.",
            ) from exc
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка при обращении к AI сервису: {exc}",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Внутренняя ошибка сервера: {exc}",
        ) from exc

    if not ai_response.get("commands"):
        return ChatResponse(reply=ai_response.get("reply", ""))

    cmd = ai_response["commands"][0]
    if cmd.get("action") != "create_task":
        return ChatResponse(reply="Я пока умею только создавать задачи.")

    task_data = cmd.get("task_data", {})
    title = str(task_data.get("title", "")).strip()
    if not title:
        return ChatResponse(reply="Не удалось определить название задачи.")

    status_code = str(task_data.get("status_code", "todo")).strip()
    if status_code == "done" and not is_privileged:
        status_code = "todo"

    due_date = chat.due_date
    if due_date and isinstance(due_date, datetime) and due_date.tzinfo is not None:
        due_date = due_date.astimezone(timezone.utc).replace(tzinfo=None)

    if not due_date:
        return ChatResponse(
            reply="Дата выполнения задачи не указана. Пожалуйста, выберите дату в календаре и повторите запрос."
        )

    description = str(task_data.get("description", "")).strip()
    normalized_title = re.sub(r"\s+", " ", title.lower())
    normalized_desc = re.sub(r"\s+", " ", description.lower())

    if any(frag in normalized_title or frag in normalized_desc for frag in _BANNED_FRAGMENTS):
        return ChatResponse(
            reply=(
                ai_response.get("reply", "")
                + " Я не могу создавать задачи, связанные с курением или подобными действиями. "
                "Пожалуйста, переформулируйте запрос в безопасном и рабочем контексте."
            ).strip()
        )

    if not description:
        return ChatResponse(
            reply=(
                ai_response.get("reply", "")
                + " Описание задачи отсутствует или получилось пустым. "
                "Пожалуйста, добавьте краткое, понятное описание: что именно нужно сделать и к какому результату прийти."
            ).strip()
        )

    if normalized_desc == normalized_title and len(normalized_desc.split()) <= 3:
        return ChatResponse(
            reply=(
                ai_response.get("reply", "")
                + " Описание задачи слишком короткое и повторяет заголовок. "
                "Пожалуйста, уточните, что именно нужно сделать, где и к какому результату прийти."
            ).strip()
        )

    estimated_points = task_data.get("estimated_points", 50)
    if estimated_points == 50 and "estimated_points" not in task_data:
        try:
            ai_analysis = analyze_task(
                title, "" if direct_mode else description, generate_details=direct_mode
            )
            if ai_analysis.get("estimated_points") is None or ai_analysis.get("is_meaningless"):
                return ChatResponse(
                    reply=f"Задача бессмысленна или неконкретна: {ai_analysis.get('explanation', 'Не удалось оценить задачу')}"
                )
            estimated_points = ai_analysis["estimated_points"]
            if direct_mode:
                title = ai_analysis["title"]
                description = ai_analysis["description"]
                if any(frag in title.lower() or frag in description.lower() for frag in _BANNED_FRAGMENTS):
                    return ChatResponse(reply="Сформулируйте задачу в рабочем контексте.")
        except YandexRateLimitError as exc:
            raise HTTPException(
                status_code=429,
                detail="Слишком много запросов к AI. Пожалуйста, повторите попытку позже.",
            ) from exc
        except YandexAPIError as exc:
            raise HTTPException(
                status_code=503,
                detail="Не удалось сформировать и оценить задачу через AI-сервис.",
            ) from exc
    else:
        ai_analysis = {
            "estimated_points": estimated_points,
            "explanation": (
                "Фиксированная оценка тестового режима"
                if direct_mode
                else "Оценка получена из первичного анализа"
            ),
            "model_used": "direct" if direct_mode else "cached",
            "confidence": 1.0 if direct_mode else 0.8,
        }

    users = db.query(User).filter(User.id.in_(user_ids_to_create)).all()
    if len(users) != len(user_ids_to_create):
        return ChatResponse(reply="Один или несколько указанных пользователей не найдены.")

    competition_id = chat.competition_id
    if competition_id is not None:
        competition = db.query(Competition).filter(Competition.id == competition_id).first()
        if not competition:
            return ChatResponse(reply="Указанное соревнование не найдено.")
        if due_date < competition.start_date or due_date > competition.end_date:
            return ChatResponse(
                reply=(
                    ai_response.get("reply", "")
                    + f" Дата выполнения задачи ({due_date.strftime('%d.%m.%Y')}) выходит за рамки "
                    f"соревнования «{competition.title}» (с {competition.start_date.strftime('%d.%m.%Y')} "
                    f"по {competition.end_date.strftime('%d.%m.%Y')}). "
                    "Пожалуйста, укажите дату в пределах периода соревнования."
                ).strip()
            )

    status_obj = db.query(TaskStatus).filter(TaskStatus.code == status_code).first()
    if not status_obj:
        status_obj = db.query(TaskStatus).first()
    if not status_obj:
        status_obj = TaskStatus(code="todo", name="К выполнению")
        db.add(status_obj)
        db.flush()

    created_tasks: list[Task] = []
    attached_tags: list[str] = []

    for user_id in user_ids_to_create:
        new_task = Task(
            user_id=user_id,
            competition_id=competition_id,
            status_id=status_obj.id,
            title=title,
            description=description,
            estimated_points=estimated_points,
            ai_analysis_metadata=ai_analysis,
            due_date=due_date,
            awarded_points=0,
        )
        db.add(new_task)
        db.flush()
        db.add(
            TaskStatusHistory(
                task_id=new_task.id,
                to_status_id=new_task.status_id,
                due_date_snapshot=new_task.due_date,
                changed_by_id=actor.id,
            )
        )

        seen_tag_ids: set[int] = set()
        for tag_name in task_data.get("tags", []):
            if not isinstance(tag_name, str) or not tag_name.strip():
                continue
            clean_name = tag_name.strip()
            tag = db.query(Tag).filter(Tag.name == clean_name).first()
            if not tag and is_privileged:
                tag = Tag(name=clean_name)
                db.add(tag)
                db.flush()
            if tag and tag.id not in seen_tag_ids:
                seen_tag_ids.add(tag.id)
                db.add(TaskTag(task_id=new_task.id, tag_id=tag.id))
                if clean_name not in attached_tags:
                    attached_tags.append(clean_name)

        for tag_id in (chat.tag_ids or []):
            if tag_id in seen_tag_ids:
                continue
            tag = db.query(Tag).filter(Tag.id == tag_id).first()
            if not tag:
                continue
            seen_tag_ids.add(tag.id)
            db.add(TaskTag(task_id=new_task.id, tag_id=tag.id))
            if tag.name not in attached_tags:
                attached_tags.append(tag.name)

        created_tasks.append(new_task)

    db.commit()
    for task in created_tasks:
        db.refresh(task)

    logger.debug("chat: создано задач=%d", len(created_tasks))
    by_id = {u.id: u for u in users}
    for task in created_tasks:
        u = by_id.get(task.user_id)
        if u and u.email:
            due_str = task.due_date.strftime("%d.%m.%Y") if task.due_date else "—"
            schedule_task_assigned_email(u.email, title, due_str, status_obj.name)

    reply = f" Задача «{title}» создана"
    if len(created_tasks) > 1:
        reply += f" для {len(created_tasks)} пользователей"
    if due_date:
        reply += f" Срок: {due_date}."
    if attached_tags:
        reply += f" Теги: {', '.join(attached_tags)}."
    reply += f" Статус: {status_obj.name}."

    first_task = created_tasks[0] if created_tasks else None
    return ChatResponse(
        reply=(ai_response.get("reply", "") + " " + reply).strip(),
        task_created=TaskResponse.model_validate(first_task) if first_task else None,
    )
