from datetime import datetime, timedelta, timezone
import logging
import os
import re
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from jose import JWTError, jwt
from pydantic import BaseModel, Field, StringConstraints
import requests
from sqlalchemy.orm import Session

from auth import get_jwt_secret
from database import Competition, Tag, Task, TaskStatus, TaskStatusHistory, TaskTag, User
from db import get_db
from dependencies import get_current_user, require_management_or_hr, require_manager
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


class TaskAssessmentDraft(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]


class TaskAssessmentSelection(TaskAssessmentDraft):
    token: str = Field(min_length=1, max_length=200000)
    points: int = Field(ge=1, le=100, strict=True)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


class ChatMessage(BaseModel):
    message: str
    description: str | None = None
    assessment: TaskAssessmentSelection | None = None
    user_ids: Optional[List[int]] = None
    due_date: Optional[datetime] = None
    competition_id: Optional[int] = None
    tag_ids: Optional[List[int]] = None


class ChatResponse(BaseModel):
    reply: str
    task_created: TaskResponse | None = None


def _task_assessment_key() -> str:
    return f"{get_jwt_secret()}:task-assessment"


@router.post("/manager/tasks/assessment")
def preview_task_assessment(draft: TaskAssessmentDraft, current_user: dict = Depends(require_management_or_hr)):
    if any(fragment in f"{draft.title} {draft.description}".lower() for fragment in _BANNED_FRAGMENTS):
        raise HTTPException(status_code=400, detail="Сформулируйте задачу в рабочем контексте.")
    try:
        analysis = analyze_task(draft.title, draft.description)
    except YandexRateLimitError as exc:
        raise HTTPException(status_code=429, detail="Слишком много запросов к AI. Повторите оценку позже.") from exc
    except YandexAPIError as exc:
        raise HTTPException(status_code=503, detail=f"Не удалось оценить задачу через AI. {exc}") from exc

    if analysis.get("estimated_points") is None or analysis.get("is_meaningless"):
        raise HTTPException(status_code=400, detail=analysis.get("explanation") or "Уточните постановку задачи.")
    analysis["estimated_points"] = min(100, analysis["estimated_points"])
    token = jwt.encode(
        {
            "actor_id": current_user["user"].id,
            **draft.model_dump(),
            "analysis": analysis,
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        },
        _task_assessment_key(),
        algorithm="HS256",
    )
    return {"analysis": analysis, "token": token}


def verify_task_assessment_selection(selection: TaskAssessmentSelection, actor_id: int) -> tuple[dict, int, str | None]:
    invalid_detail = "Оценка устарела. Оцените название и описание заново."
    try:
        payload = jwt.decode(selection.token, _task_assessment_key(), algorithms=["HS256"], options={"require_exp": True})
    except JWTError as exc:
        raise HTTPException(status_code=400, detail=invalid_detail) from exc

    if (payload.get("actor_id"), payload.get("title"), payload.get("description")) != (
        actor_id, selection.title, selection.description,
    ):
        raise HTTPException(status_code=400, detail=invalid_detail)

    analysis = payload["analysis"]
    if selection.points != analysis["estimated_points"] and not selection.reason:
        raise HTTPException(status_code=400, detail="Укажите причину корректировки баллов.")
    adjustment_reason = selection.reason if selection.points != analysis["estimated_points"] else None
    return analysis, selection.points, adjustment_reason


def _approved_task_response(selection: TaskAssessmentSelection, actor_id: int) -> dict:
    analysis, _, _ = verify_task_assessment_selection(selection, actor_id)
    return {
        "reply": "",
        "commands": [{"action": "create_task", "task_data": {
            "title": selection.title,
            "description": selection.description,
            "ai_analysis_metadata": analysis,
        }}],
    }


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


def _direct_task_response(message: str, description: str) -> dict:
    title = _direct_task_title(message)
    evaluate = task_evaluation_enabled()
    task_data = {
        "title": title,
        "description": description or (
            f"Выполнить задачу «{title}»." if evaluate else f"Тестовая задача: {title}"
        ),
        "status_code": "todo",
        "tags": [],
    }
    if not evaluate:
        task_data["estimated_points"] = _direct_task_points()
    return {
        "reply": "" if evaluate else "Тестовый режим: задача создаётся без обращения к AI.",
        "commands": [{"action": "create_task", "task_data": task_data}],
    }


def _task_command_response(message: str, statuses: list[dict], tags: list[str], description: str) -> dict:
    if _direct_task_mode():
        return _direct_task_response(message, description)
    return analyze_task_with_commands(
        user_message=message,
        available_statuses=statuses,
        available_tags=tags,
        task_description=description,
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
    provided_description = (chat.description or "").strip()

    try:
        if chat.assessment is not None:
            if not is_privileged:
                raise HTTPException(status_code=403, detail="Корректировка оценки доступна руководителю и администратору.")
            ai_response = _approved_task_response(chat.assessment, actor.id)
        else:
            statuses = [] if direct_mode else [{"code": s.code, "name": s.name} for s in db.query(TaskStatus).all()]
            tags = [] if direct_mode else [t.name for t in db.query(Tag).all()]
            ai_response = _task_command_response(chat.message, statuses, tags, provided_description)
    except HTTPException:
        raise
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

    if chat.assessment is None and normalized_desc == normalized_title and len(normalized_desc.split()) <= 3:
        return ChatResponse(
            reply=(
                ai_response.get("reply", "")
                + " Описание задачи слишком короткое и повторяет заголовок. "
                "Пожалуйста, уточните, что именно нужно сделать, где и к какому результату прийти."
            ).strip()
        )

    ai_analysis = task_data.get("ai_analysis_metadata")
    if ai_analysis is None and "estimated_points" not in task_data:
        generate_details = direct_mode and not provided_description
        try:
            ai_analysis = analyze_task(
                title, "" if generate_details else description, generate_details=generate_details
            )
            if ai_analysis.get("estimated_points") is None or ai_analysis.get("is_meaningless"):
                return ChatResponse(
                    reply=f"Задача бессмысленна или неконкретна: {ai_analysis.get('explanation', 'Не удалось оценить задачу')}"
                )
            if generate_details and "title" in ai_analysis:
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
    elif ai_analysis is None:
        ai_analysis = {
            "estimated_points": task_data["estimated_points"],
            "explanation": (
                "Фиксированная оценка тестового режима"
                if direct_mode
                else "Оценка получена из первичного анализа"
            ),
            "model_used": "direct" if direct_mode else "cached",
            "confidence": 1.0 if direct_mode else 0.8,
        }

    original_points = ai_analysis["estimated_points"]
    estimated_points = chat.assessment.points if chat.assessment else original_points
    adjustment_reason = chat.assessment.reason if chat.assessment and estimated_points != original_points else None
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
            points_adjustment_reason=adjustment_reason,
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
