"""Исполнитель голосового/текстового агента: контекст, слоты, подтверждения, идемпотентность и ссылки."""

from __future__ import annotations

from calendar import monthrange
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
import json
import logging
import os
import re
from typing import Any
import uuid

from fastapi import HTTPException
import httpx
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from database import (
    Department,
    MoodleCourseCache,
    MoodleEnrollment,
    MoodleSyncState,
    Participant,
    Reward,
    RewardType,
    Task,
    TaskReview,
    TaskStatus,
    TaskStatusHistory,
    User,
)
from mail_yc_function import MailFunctionError, invoke_mail_function, schedule_task_assigned_email
from ml.voice_intent_classifier import IntentPrediction, get_voice_intent_classifier
from moodle_api import (
    MoodleAPIError,
    enrol_user_in_moodle_course,
    list_moodle_courses,
    moodle_sync_enabled,
)
from voice_agent_models import AgentActionLog, AgentChat, AgentIntentExample, AgentMessage

logger = logging.getLogger(__name__)

MAX_CHATS_PER_USER = 20
LOW_CONFIDENCE_THRESHOLD = 0.24

_CONTROL_PHRASES = {
    "да", "нет", "ок", "окей", "подтверждаю", "подтвердить", "выполняй",
    "отмена", "отменить", "не надо", "стоп", "хорошо",
}

_CONFIRM_RE = re.compile(
    r"^\s*(?:да[,!\s]*)?(?:подтверждаю|подтвердить|подтверди|выполняй|создавай|отправляй|назначай|согласен|ок|окей|да)\s*[!.]*\s*$",
    re.IGNORECASE,
)
_CANCEL_RE = re.compile(
    r"^\s*(?:нет[,!\s]*)?(?:отмена|отменить|отмени|не\s+надо|передумал|сбрось|стоп)\s*[!.]*\s*$",
    re.IGNORECASE,
)
_MODIFY_HINTS_RE = re.compile(
    r"\b(добавь|добавить|убери|убрать|исключи|перенеси|измени|поменяй|замени|сдвинь)\b",
    re.IGNORECASE,
)

_WEEKDAYS = {
    "понедельник": 0, "понедельника": 0, "пн": 0,
    "вторник": 1, "вторника": 1, "вт": 1,
    "сред": 2, "среду": 2, "среды": 2, "ср": 2,
    "четверг": 3, "четверга": 3, "чт": 3,
    "пятниц": 4, "пятницу": 4, "пятницы": 4, "пт": 4,
    "суббот": 5, "субботу": 5, "субботы": 5, "сб": 5,
    "воскресень": 6, "воскресенье": 6, "воскресенья": 6, "вс": 6,
}

_MONTHS = {
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4, "ма": 5, "июн": 6,
    "июл": 7, "август": 8, "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12,
}

_ORDINALS = {
    "перв": 0, "1": 0,
    "втор": 1, "2": 1,
    "трет": 2, "3": 2,
    "четверт": 3, "4": 3,
    "пят": 4, "5": 4,
}

_RU_ENDINGS = (
    "ович", "евич", "овна", "евна", "ому", "ему", "ого", "его",
    "ым", "им", "ом", "ем", "ой", "ей", "ую", "юю", "ам", "ям",
    "ах", "ях", "ов", "ев", "у", "ю", "а", "я", "е", "и", "ы",
)

_STOP_WORDS = {
    "найди", "найти", "покажи", "показать", "открой", "открыть", "создай", "создать",
    "назначь", "назначить", "поставь", "поручи", "отправь", "отправить", "напиши",
    "сотрудник", "сотрудника", "сотруднику", "сотрудников", "задач", "задачу", "задачи",
    "курс", "курсы", "курса", "отдел", "отдела", "отделу", "моему", "моего", "мои",
    "прогресс", "обучение", "обучению", "сводку", "сводка", "результат", "выполнение",
    "подтверди", "подтвердить", "добавь", "убери", "перенеси", "срок", "только", "всех",
    "всем", "письмо", "уведомление", "статистику", "профиль", "карточку", "просроченные",
    "незавершённые", "незавершенные", "ожидающие", "подтверждения", "на", "до", "за", "по",
    "в", "к", "с", "и", "из", "для", "про", "об", "о", "у", "неделе", "этой", "этого",
}


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


_RU_TO_LAT = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
})


def _norm_token(word: str) -> str:
    return re.sub(r"[^а-яёa-z0-9_-]", "", word.lower().replace("ё", "е"))


def _stem_ru(word: str) -> str:
    w = _norm_token(word)
    if len(w) <= 3:
        return w
    for suffix in _RU_ENDINGS:
        if w.endswith(suffix) and len(w) - len(suffix) >= 3:
            return w[: -len(suffix)]
    return w


def _to_lat(word: str) -> str:
    return _norm_token(word).translate(_RU_TO_LAT)


def _load_extra_examples(db: Session) -> list[tuple[str, str]]:
    rows = db.query(AgentIntentExample.intent, AgentIntentExample.text).all()
    return [(intent, text) for intent, text in rows]


def retrain_classifier_from_db(db: Session, *, evaluate: bool = False) -> dict[str, Any]:
    classifier = get_voice_intent_classifier()
    return classifier.fit(_load_extra_examples(db), evaluate=evaluate)


def _ensure_classifier_ready(db: Session) -> Any:
    classifier = get_voice_intent_classifier()
    classifier.ensure_trained(_load_extra_examples(db))
    return classifier


# ---------- Управление чатами (до 20 на пользователя + закрепление) ----------


def list_user_chats(db: Session, user: User) -> list[AgentChat]:
    return (
        db.query(AgentChat)
        .filter(AgentChat.user_id == user.id)
        .order_by(AgentChat.is_pinned.desc(), AgentChat.updated_at.desc(), AgentChat.id.desc())
        .all()
    )


def get_user_chat(db: Session, user: User, chat_id: int) -> AgentChat:
    chat = (
        db.query(AgentChat)
        .options(joinedload(AgentChat.messages))
        .filter(AgentChat.id == chat_id, AgentChat.user_id == user.id)
        .first()
    )
    if not chat:
        raise HTTPException(status_code=404, detail="Чат не найден")
    return chat


def create_user_chat(db: Session, user: User, title: str | None = None) -> AgentChat:
    existing = (
        db.query(AgentChat)
        .filter(AgentChat.user_id == user.id)
        .order_by(AgentChat.updated_at.asc(), AgentChat.id.asc())
        .all()
    )
    if len(existing) >= MAX_CHATS_PER_USER:
        unpinned = [chat for chat in existing if not chat.is_pinned]
        overflow = len(existing) - MAX_CHATS_PER_USER + 1
        if len(unpinned) < overflow:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Достигнут лимит {MAX_CHATS_PER_USER} закреплённых чатов. "
                    "Открепите или удалите один из чатов, чтобы создать новый."
                ),
            )
        for doomed in unpinned[:overflow]:
            db.delete(doomed)
        db.flush()

    clean_title = (title or "").strip()[:200] or "Новый чат"
    chat = AgentChat(
        user_id=user.id,
        title=clean_title,
        is_pinned=False,
        context_json={},
        pending_action_json=None,
    )
    db.add(chat)
    db.commit()
    db.refresh(chat)
    return chat


def update_user_chat(
    db: Session,
    user: User,
    chat_id: int,
    *,
    title: str | None = None,
    is_pinned: bool | None = None,
) -> AgentChat:
    chat = get_user_chat(db, user, chat_id)
    if title is not None:
        clean = title.strip()[:200]
        if clean:
            chat.title = clean
    if is_pinned is not None:
        chat.is_pinned = bool(is_pinned)
    db.commit()
    db.refresh(chat)
    return chat


def delete_user_chat(db: Session, user: User, chat_id: int) -> None:
    chat = get_user_chat(db, user, chat_id)
    db.delete(chat)
    db.commit()


def get_empty_chat_suggestions(db: Session, user: User, limit: int = 3) -> list[dict[str, str]]:
    """3 предложения для пустого чата: сначала последние запросы пользователя, затем из реестра намерений."""
    suggestions: list[dict[str, str]] = []
    seen: set[str] = set()

    recent_rows = (
        db.query(AgentMessage.content)
        .join(AgentChat, AgentChat.id == AgentMessage.chat_id)
        .filter(AgentChat.user_id == user.id, AgentMessage.role == "user")
        .order_by(AgentMessage.id.desc())
        .limit(30)
        .all()
    )
    for (content,) in recent_rows:
        clean = re.sub(r"\s+", " ", (content or "")).strip()
        key = clean.casefold()
        if len(clean) < 5 or key in _CONTROL_PHRASES or key in seen:
            continue
        seen.add(key)
        suggestions.append({"text": clean, "source": "history"})
        if len(suggestions) >= limit:
            return suggestions

    classifier = _ensure_classifier_ready(db)
    for prompt in classifier.default_prompts_for_role(user.role):
        key = prompt.casefold()
        if key in seen:
            continue
        seen.add(key)
        suggestions.append({"text": prompt, "source": "intent"})
        if len(suggestions) >= limit:
            break

    return suggestions[:limit]


# ---------- Область доступа (RBAC + подразделение менеджера) ----------


def _accessible_users(db: Session, actor: User) -> list[User]:
    if actor.role in ("admin", "hr"):
        return db.query(User).filter(User.is_active.is_(True)).order_by(User.id).all()

    if actor.role == "manager":
        managed_dept_ids = {
            row[0]
            for row in db.query(Department.id).filter(Department.manager_id == actor.id).all()
        }
        if actor.department_id is not None:
            managed_dept_ids.add(actor.department_id)
        actor_dept_name = (actor.department or "").strip().casefold()

        users = db.query(User).filter(User.is_active.is_(True)).order_by(User.id).all()
        scoped: list[User] = []
        for u in users:
            if u.id == actor.id:
                scoped.append(u)
                continue
            if u.manager_id == actor.id:
                scoped.append(u)
                continue
            if managed_dept_ids and u.department_id in managed_dept_ids:
                scoped.append(u)
                continue
            if actor_dept_name and (u.department or "").strip().casefold() == actor_dept_name:
                scoped.append(u)
                continue
        return scoped

    return [actor]


def _employee_link(actor: User, target: User) -> dict[str, str]:
    label = f"Профиль: {target.first_name} {target.last_name}".strip()
    if actor.role in ("admin", "hr", "manager"):
        return {"label": label, "to": f"/hr/employees/{target.id}"}
    return {"label": "Мой профиль", "to": "/profile"}


def _full_name(user: User) -> str:
    return f"{user.first_name} {user.last_name}".strip() or user.username


# ---------- Извлечение слотов (сотрудники, даты, периоды, курсы, задачи) ----------


def _match_users_in_text(
    text: str,
    users: list[User],
    context_user_id: int | None = None,
) -> tuple[list[User], bool]:
    """Ищет сотрудников в тексте. Возвращает (найденные, упомянут_ли_отдел)."""
    low = text.lower().replace("ё", "е")
    dept_mentioned = bool(re.search(r"\b(моем[уе]?\s+отдел|все[мх]?\s+сотрудник|отдел[уае]?)\b", low))

    raw_tokens = [t for t in re.findall(r"[а-яёa-z0-9_-]{3,}", low) if _norm_token(t) not in _STOP_WORDS]
    token_stems = [_stem_ru(t) for t in raw_tokens]

    scored: list[tuple[float, User]] = []
    for u in users:
        candidates = [
            _norm_token(u.last_name or ""),
            _norm_token(u.first_name or ""),
            _norm_token(u.username or ""),
        ]
        candidate_stems = [_stem_ru(c) for c in candidates if c]
        best = 0.0
        for raw, stem in zip(raw_tokens, token_stems):
            raw_lat = _to_lat(raw)
            stem_lat = _to_lat(stem)
            for cand, cstem in zip(candidates, candidate_stems):
                if not cand:
                    continue
                cand_lat = _to_lat(cand)
                cstem_lat = _to_lat(cstem)
                if (
                    raw == cand
                    or raw_lat == cand_lat
                    or (len(stem) >= 4 and stem == cstem)
                    or (len(stem_lat) >= 4 and stem_lat == cstem_lat)
                ):
                    best = max(best, 1.0)
                elif (
                    (len(stem) >= 4 and (cand.startswith(stem) or raw.startswith(cstem)))
                    or (len(stem_lat) >= 4 and (cand_lat.startswith(stem_lat) or raw_lat.startswith(cstem_lat)))
                ):
                    best = max(best, 0.9)
                else:
                    ratio = max(
                        SequenceMatcher(None, stem, cstem).ratio(),
                        SequenceMatcher(None, stem_lat, cstem_lat).ratio(),
                    )
                    if ratio >= 0.84 and len(stem_lat) >= 4 and len(cstem_lat) >= 4:
                        best = max(best, ratio)
        if best >= 0.84:
            scored.append((best, u))

    if scored:
        # Оставляем всех уникальных сотрудников с высоким совпадением (для множественного выбора «Иванову и Петрову»).
        scored.sort(key=lambda item: item[0], reverse=True)
        unique: list[User] = []
        seen_ids: set[int] = set()
        for _score, u in scored:
            if u.id not in seen_ids:
                seen_ids.add(u.id)
                unique.append(u)
        return unique, dept_mentioned

    if dept_mentioned:
        subordinates = [u for u in users if u.role == "user"]
        return (subordinates or users), True

    if context_user_id is not None and re.search(
        r"\b(его|ее|её|ему|ей|этого\s+сотрудника|этому\s+сотруднику|него|нее|неё)\b",
        low,
    ):
        found = [u for u in users if u.id == context_user_id]
        if found:
            return found, False

    return [], False


def _parse_russian_date(text: str, now: datetime | None = None) -> datetime | None:
    now = now or _utcnow_naive()
    low = text.lower().replace("ё", "е")

    m_full = re.search(r"\b(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?\b", low)
    if m_full:
        day, month = int(m_full.group(1)), int(m_full.group(2))
        year = int(m_full.group(3)) if m_full.group(3) else now.year
        if year < 100:
            year += 2000
        try:
            dt = datetime(year, month, day, 18, 0)
            if not m_full.group(3) and dt < now - timedelta(days=1):
                dt = datetime(year + 1, month, day, 18, 0)
            return dt
        except ValueError:
            return None

    m_word = re.search(r"\b(\d{1,2})\s+([а-я]{3,10})\b", low)
    if m_word:
        day = int(m_word.group(1))
        month_word = m_word.group(2)
        for prefix, month_num in _MONTHS.items():
            if month_word.startswith(prefix):
                try:
                    dt = datetime(now.year, month_num, day, 18, 0)
                    if dt < now - timedelta(days=1):
                        dt = datetime(now.year + 1, month_num, day, 18, 0)
                    return dt
                except ValueError:
                    return None

    if "послезавтра" in low:
        target = now + timedelta(days=2)
        return target.replace(hour=18, minute=0, second=0, microsecond=0)
    if "завтра" in low:
        target = now + timedelta(days=1)
        return target.replace(hour=18, minute=0, second=0, microsecond=0)
    if "сегодня" in low:
        return now.replace(hour=18, minute=0, second=0, microsecond=0)
    if re.search(r"конц[аеу]?\s+недели", low):
        days_ahead = (4 - now.weekday()) % 7
        target = now + timedelta(days=days_ahead or 7)
        return target.replace(hour=18, minute=0, second=0, microsecond=0)

    m_in_days = re.search(r"через\s+(\d{1,2})\s+дн", low)
    if m_in_days:
        target = now + timedelta(days=int(m_in_days.group(1)))
        return target.replace(hour=18, minute=0, second=0, microsecond=0)

    for key, weekday in _WEEKDAYS.items():
        if re.search(rf"\b(?:до|на|в|во|к)?\s*{key}[а-я]*\b", low):
            days_ahead = (weekday - now.weekday()) % 7
            if days_ahead == 0:
                days_ahead = 7
            target = now + timedelta(days=days_ahead)
            return target.replace(hour=18, minute=0, second=0, microsecond=0)

    return None


def _parse_russian_period(text: str, now: datetime | None = None) -> tuple[datetime, datetime, str] | None:
    now = now or _utcnow_naive()
    low = text.lower().replace("ё", "е")

    if re.search(r"на\s+этой\s+неделе|за\s+(?:эту\s+)?неделю", low):
        start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=6, hours=23, minutes=59, seconds=59)
        return start, end, "на этой неделе"

    if re.search(r"за\s+прошлый\s+месяц|в\s+прошлом\s+месяце", low):
        first_this = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        last_prev = first_this - timedelta(seconds=1)
        start = last_prev.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return start, last_prev, f"за {start.strftime('%m.%Y')}"

    if re.search(r"за\s+этот\s+месяц|в\s+этом\s+месяце", low):
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        last_day = monthrange(now.year, now.month)[1]
        end = now.replace(day=last_day, hour=23, minute=59, second=59, microsecond=0)
        return start, end, f"за {start.strftime('%m.%Y')}"

    for prefix, month_num in _MONTHS.items():
        m = re.search(rf"\b(?:за|в)\s+{prefix}[а-я]*(?:\s+(\d{{4}}))?\b", low)
        if m:
            year = int(m.group(1)) if m.group(1) else now.year
            if not m.group(1) and month_num > now.month:
                year -= 1
            last_day = monthrange(year, month_num)[1]
            start = datetime(year, month_num, 1, 0, 0, 0)
            end = datetime(year, month_num, last_day, 23, 59, 59)
            return start, end, f"за {month_num:02d}.{year}"

    return None


def _extract_task_title(text: str, assignees: list[User]) -> str:
    quoted = re.search(r'[«"]([^«"]+)[»"]', text)
    if quoted:
        return quoted.group(1).strip()

    cleaned = re.sub(
        r"^\s*(?:назначь|назначить|создай|создать|поставь|поставить|добавь|добавить|поручи|поручить|заведи)"
        r"(?:\s+(?:мне|сотруднику|для|новую))?"
        r"(?:\s+(?:задачу|задание|поручение))?\s*",
        "",
        text.strip(),
        flags=re.IGNORECASE,
    )
    # Убираем упомянутые фамилии/имена исполнителей в начале фразы (включая кириллицу для латинских ФИО).
    assignee_stems_lat = set()
    for u in assignees:
        for part in (u.last_name, u.first_name, u.username):
            stem = _stem_ru(part or "")
            if len(stem) >= 3:
                cleaned = re.sub(rf"\b(?:и\s+)?{re.escape(stem)}[а-яёa-z]*\b", "", cleaned, flags=re.IGNORECASE)
                assignee_stems_lat.add(_to_lat(stem))
    if assignee_stems_lat:
        kept_words = []
        for token in cleaned.split():
            tok_lat = _to_lat(_stem_ru(token))
            if len(tok_lat) >= 4 and any(tok_lat.startswith(st) or st.startswith(tok_lat) for st in assignee_stems_lat if len(st) >= 4):
                continue
            kept_words.append(token)
        cleaned = " ".join(kept_words)

    # Убираем дату/срок в хвосте.
    cleaned = re.sub(
        r"\b(?:со\s+сроком\s+)?(?:до|на|к)\s+"
        r"(?:сегодня|завтра|послезавтра|конц[аеу]\s+недели|\d{1,2}\.\d{1,2}(?:\.\d{2,4})?|\d{1,2}\s+[а-яё]+|"
        r"понедельник[а-я]*|вторник[а-я]*|сред[а-я]*|четверг[а-я]*|пятниц[а-я]*|суббот[а-я]*|воскресень[а-я]*)\b",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\bчерез\s+\d{1,2}\s+дн[а-я]*\b", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^[\s,:\-–]+|[\s,:\-–.]+$", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if cleaned:
        return cleaned[0].upper() + cleaned[1:]
    return ""


def _resolve_course_candidates(db: Session, text: str) -> list[dict[str, Any]]:
    cached = db.query(MoodleCourseCache).order_by(MoodleCourseCache.id).all()
    courses = [{"id": c.id, "fullname": c.fullname, "shortname": c.shortname} for c in cached]
    if not courses and moodle_sync_enabled():
        try:
            courses = list_moodle_courses()
        except MoodleAPIError:
            courses = []
    if not courses:
        return []

    quoted = re.search(r'[«"]([^«"]+)[»"]', text)
    if quoted:
        query = quoted.group(1).strip().casefold()
    else:
        m = re.search(r"курс[ауе]?\s+(?:по\s+)?(.+)$", text, flags=re.IGNORECASE)
        query = (m.group(1) if m else text).strip(" .?!«»\"").casefold()

    if not query:
        return []

    scored: list[tuple[float, dict[str, Any]]] = []
    for c in courses:
        full = (c.get("fullname") or "").casefold()
        short = (c.get("shortname") or "").casefold()
        if query == full or query == short or query in full or (full and full in query):
            scored.append((1.0, c))
            continue
        ratio = max(SequenceMatcher(None, query, full).ratio(), SequenceMatcher(None, query, short).ratio())
        if ratio >= 0.58:
            scored.append((ratio, c))

    scored.sort(key=lambda item: item[0], reverse=True)
    if scored and scored[0][0] >= 0.99:
        top = [c for s, c in scored if s >= 0.99]
        return top
    return [c for _s, c in scored[:3]]


def _resolve_task_from_text(
    db: Session,
    actor: User,
    accessible_ids: set[int],
    text: str,
    context: dict[str, Any],
) -> tuple[Task | None, list[Task]]:
    low = text.lower().replace("ё", "е")
    m_id = re.search(r"(?:задач[ауеи]?\s*(?:№|#|номер\s*)?|#)(\d+)\b", low)
    if m_id:
        num = int(m_id.group(1))
        # Сначала пробуем как порядковый номер из последнего списка (если маленький), иначе как ID задачи.
        last_ids = context.get("last_task_ids") or []
        if 1 <= num <= len(last_ids) and "№" not in low and "#" not in low:
            task = db.query(Task).options(joinedload(Task.status), joinedload(Task.user)).filter(Task.id == last_ids[num - 1]).first()
            if task and task.user_id in accessible_ids:
                return task, []
        task = db.query(Task).options(joinedload(Task.status), joinedload(Task.user)).filter(Task.id == num).first()
        if task and task.user_id in accessible_ids:
            return task, []
        return None, []

    last_ids = context.get("last_task_ids") or []
    for prefix, idx in _ORDINALS.items():
        if re.search(rf"\b{prefix}[а-я]*\b", low) and idx < len(last_ids):
            task = db.query(Task).options(joinedload(Task.status), joinedload(Task.user)).filter(Task.id == last_ids[idx]).first()
            if task and task.user_id in accessible_ids:
                return task, []

    if context.get("selected_task_id") and re.search(r"\b(эт[ауой]|текущ|выбранн|подтверди\s+выполнение)\b", low):
        task = (
            db.query(Task)
            .options(joinedload(Task.status), joinedload(Task.user))
            .filter(Task.id == int(context["selected_task_id"]))
            .first()
        )
        if task and task.user_id in accessible_ids:
            return task, []

    # Поиск по подстроке заголовка.
    tasks = (
        db.query(Task)
        .options(joinedload(Task.status), joinedload(Task.user))
        .filter(Task.user_id.in_(accessible_ids), Task.is_archived.is_(False))
        .order_by(Task.id.desc())
        .limit(100)
        .all()
    )
    matches = [t for t in tasks if t.title and len(t.title) >= 4 and t.title.casefold() in text.casefold()]
    if len(matches) == 1:
        return matches[0], []
    if len(matches) > 1:
        return None, matches[:5]

    if context.get("selected_task_id"):
        task = (
            db.query(Task)
            .options(joinedload(Task.status), joinedload(Task.user))
            .filter(Task.id == int(context["selected_task_id"]))
            .first()
        )
        if task and task.user_id in accessible_ids:
            return task, []

    return None, []


# ---------- Опциональный LLM-fallback (2B: только когда локальный классификатор не уверен) ----------


def _llm_intent_fallback(text: str, known_intents: list[str]) -> IntentPrediction | None:
    """Опциональный вызов Ollama (если VOICE_AGENT_LLM_FALLBACK=true), с коротким таймаутом."""
    if os.getenv("VOICE_AGENT_LLM_FALLBACK", "false").strip().lower() != "true":
        return None
    ollama_host = (os.getenv("OLLAMA_HOST") or "").strip().rstrip("/")
    model = (os.getenv("OLLAMA_MODEL") or "gemma4:e2b").strip()
    if not ollama_host:
        return None
    prompt = (
        f"Определи одно намерение пользователя из списка: {', '.join(known_intents)}. "
        f'Верни строго JSON {{"intent": "...", "confidence": 0.0..1.0}}.\nЗапрос: {text}'
    )
    try:
        resp = httpx.post(
            f"{ollama_host}/api/chat",
            json={
                "model": model,
                "stream": False,
                "format": "json",
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=4.0,
        )
        resp.raise_for_status()
        content = resp.json().get("message", {}).get("content", "")
        parsed = json.loads(content)
        intent = str(parsed.get("intent") or "").strip()
        conf = float(parsed.get("confidence", 0.6))
        if intent in known_intents:
            return IntentPrediction(intent=intent, confidence=min(max(conf, 0.0), 1.0), alternatives=[(intent, conf)])
    except Exception as exc:
        logger.debug("LLM fallback skipped: %s", exc)
    return None


# ---------- Классификация намерения с учётом состояния диалога ----------


def _classify_with_context(
    db: Session,
    text: str,
    chat: AgentChat,
) -> IntentPrediction:
    classifier = _ensure_classifier_ready(db)
    has_pending = bool(chat.pending_action_json)

    if has_pending:
        if _CONFIRM_RE.match(text):
            return IntentPrediction(intent="confirm_action", confidence=0.99, alternatives=[("confirm_action", 0.99)])
        if _CANCEL_RE.match(text):
            return IntentPrediction(intent="cancel_action", confidence=0.99, alternatives=[("cancel_action", 0.99)])
        if _MODIFY_HINTS_RE.search(text):
            return IntentPrediction(intent="modify_pending", confidence=0.92, alternatives=[("modify_pending", 0.92)])

    pred = classifier.predict(text)

    # Контекстные уточнения для коротких фраз без pending_action.
    if not has_pending and pred.intent in {"confirm_action", "cancel_action", "modify_pending"}:
        for alt_intent, alt_score in pred.alternatives:
            if alt_intent not in {"confirm_action", "cancel_action", "modify_pending"}:
                pred = IntentPrediction(intent=alt_intent, confidence=alt_score, alternatives=pred.alternatives)
                break

    if pred.confidence < LOW_CONFIDENCE_THRESHOLD:
        fallback = _llm_intent_fallback(text, classifier.known_intents())
        if fallback is not None:
            return fallback

    return pred


# ---------- Исполнение подтверждённых мутаций (с идемпотентностью) ----------


def _execute_pending_action(
    db: Session,
    actor: User,
    chat: AgentChat,
    pending: dict[str, Any],
) -> tuple[str, list[dict[str, str]], dict[str, Any]]:
    idempotency_key = str(pending.get("idempotency_key") or uuid.uuid4().hex)
    existing_log = (
        db.query(AgentActionLog)
        .filter(AgentActionLog.idempotency_key == idempotency_key)
        .first()
    )
    if existing_log:
        saved = existing_log.result_json or {}
        return (
            saved.get("reply") or "Эта операция уже была выполнена ранее (повторное выполнение пропущено).",
            saved.get("links") or [],
            {"idempotent_replay": True, **(saved.get("payload") or {})},
        )

    intent = pending.get("intent")
    params = pending.get("params") or {}
    accessible = _accessible_users(db, actor)
    accessible_by_id = {u.id: u for u in accessible}

    if intent == "create_task":
        assignee_ids = [int(uid) for uid in params.get("assignee_ids") or []]
        title = str(params.get("title") or "").strip()
        due_iso = params.get("due_date")
        due_dt = datetime.fromisoformat(due_iso) if due_iso else None

        if any(uid != actor.id for uid in assignee_ids) and actor.role not in ("admin", "hr", "manager"):
            raise HTTPException(status_code=403, detail="Назначать задачи другим сотрудникам могут только руководители, HR и администраторы.")

        status_todo = db.query(TaskStatus).filter(TaskStatus.code == "todo").first() or db.query(TaskStatus).first()
        if not status_todo:
            status_todo = TaskStatus(code="todo", name="К выполнению")
            db.add(status_todo)
            db.flush()

        created: list[dict[str, Any]] = []
        errors: list[str] = []
        links: list[dict[str, str]] = []

        for uid in assignee_ids:
            target = accessible_by_id.get(uid)
            if not target:
                errors.append(f"Сотрудник ID={uid} недоступен")
                continue
            new_task = Task(
                user_id=target.id,
                status_id=status_todo.id,
                title=title,
                description=f"Поручение от {_full_name(actor)}: {title}",
                estimated_points=int(os.getenv("DIRECT_TASK_POINTS", "10")),
                due_date=due_dt,
                awarded_points=0,
            )
            db.add(new_task)
            db.flush()
            db.add(
                TaskStatusHistory(
                    task_id=new_task.id,
                    to_status_id=status_todo.id,
                    due_date_snapshot=due_dt,
                    changed_by_id=actor.id,
                )
            )
            created.append({"task_id": new_task.id, "user": _full_name(target)})
            links.append({"label": f"Задача #{new_task.id} ({_full_name(target)})", "to": f"/tasks/{new_task.id}"})
            if target.email:
                due_str = due_dt.strftime("%d.%m.%Y") if due_dt else "—"
                schedule_task_assigned_email(target.email, title, due_str, status_todo.name)

        if created:
            ctx = dict(chat.context_json or {})
            ctx["selected_task_id"] = created[0]["task_id"]
            ctx["last_task_ids"] = [c["task_id"] for c in created]
            chat.context_json = ctx

        reply_lines = [f"Поручение «{title}» создано ({len(created)} шт.)."]
        if due_dt:
            reply_lines.append(f"Срок: {due_dt.strftime('%d.%m.%Y')}.")
        if errors:
            reply_lines.append("Ошибки: " + "; ".join(errors))
        reply = "\n".join(reply_lines)
        payload = {"created": created, "errors": errors}
        status_label = "succeeded" if not errors else ("partial" if created else "failed")

    elif intent == "confirm_task":
        if actor.role not in ("admin", "manager"):
            raise HTTPException(status_code=403, detail="Подтверждать выполнение задач могут только руководители и администраторы.")
        task_id = int(params["task_id"])
        task = db.query(Task).options(joinedload(Task.status), joinedload(Task.user)).filter(Task.id == task_id).first()
        if not task or task.user_id not in accessible_by_id:
            return "Задача не найдена или недоступна.", [], {"error": "not_found"}

        done_status = db.query(TaskStatus).filter(TaskStatus.code == "done").first()
        hold_status = db.query(TaskStatus).filter(TaskStatus.code == "hold done").first()
        if not done_status:
            return "Статус 'done' не настроен в системе.", [], {"error": "status_missing"}
        if task.status_id == done_status.id:
            return (
                f"Задача «{task.title}» уже имеет статус «{done_status.name}». Повторное подтверждение не требуется.",
                [{"label": f"Задача #{task.id}", "to": f"/tasks/{task.id}"}],
                {"already_confirmed": True},
            )
        if hold_status and task.status_id != hold_status.id:
            cur_name = task.status.name if task.status else "неизвестен"
            return (
                f"Статус задачи «{task.title}» изменился ({cur_name}) — она не ожидает подтверждения.",
                [{"label": f"Задача #{task.id}", "to": f"/tasks/{task.id}"}],
                {"status_changed": cur_name},
            )

        old_status_id = task.status_id
        task.status_id = done_status.id
        task.completed_at = task.completed_at or _utcnow_naive()
        points = task.estimated_points or 0
        if task.due_date and _utcnow_naive() > task.due_date:
            points = 0
        task.awarded_points = points

        reward_type = db.query(RewardType).filter(RewardType.code == "bonus1").first() or db.query(RewardType).first()
        if reward_type and points > 0:
            db.add(Reward(user_id=task.user_id, type_id=reward_type.id, points_amount=points, reason=f"Выполнена задача (ID: {task.id})"))
            if task.competition_id:
                participant = (
                    db.query(Participant)
                    .filter(Participant.competition_id == task.competition_id, Participant.user_id == task.user_id)
                    .first()
                )
                if participant:
                    participant.score += points

        db.add(
            TaskStatusHistory(
                task_id=task.id,
                from_status_id=old_status_id,
                to_status_id=done_status.id,
                due_date_snapshot=task.due_date,
                changed_by_id=actor.id,
            )
        )
        db.add(
            TaskReview(
                task_id=task.id,
                reviewer_id=actor.id,
                accepted=True,
                returned_for_revision=False,
                grade=5.0,
                reviewed_at=_utcnow_naive(),
            )
        )
        try:
            from hr_roadmap_service import sync_roadmap_on_task_completed
            sync_roadmap_on_task_completed(db, task, actor.id)
        except Exception as exc:
            logger.warning("sync_roadmap_on_task_completed skipped: %s", exc)

        target_name = _full_name(task.user) if task.user else f"ID {task.user_id}"
        reply = f"Выполнение задачи «{task.title}» ({target_name}) подтверждено. Начислено баллов: {points}."
        links = [{"label": f"Открыть задачу #{task.id}", "to": f"/tasks/{task.id}"}]
        if task.user:
            links.append(_employee_link(actor, task.user))
        payload = {"task_id": task.id, "awarded_points": points}
        status_label = "succeeded"

    elif intent == "assign_course":
        if actor.role not in ("admin", "hr", "manager"):
            raise HTTPException(status_code=403, detail="Назначать курсы могут только руководители, HR и администраторы.")
        target = accessible_by_id.get(int(params["user_id"]))
        course_id = int(params["course_id"])
        course_name = str(params.get("course_name") or f"Курс #{course_id}")
        if not target:
            return "Сотрудник недоступен.", [], {"error": "forbidden"}

        existing_enrol = (
            db.query(MoodleEnrollment)
            .filter(MoodleEnrollment.user_id == target.id, MoodleEnrollment.course_id == course_id)
            .first()
        )
        if existing_enrol:
            return (
                f"{_full_name(target)} уже записан на курс «{course_name}». Повторное назначение и письмо не требуются.",
                [_employee_link(actor, target)],
                {"already_enrolled": True},
            )

        if moodle_sync_enabled() and target.moodle_id is not None:
            try:
                enrol_user_in_moodle_course(moodle_user_id=int(target.moodle_id), course_id=course_id)
            except MoodleAPIError as exc:
                return (
                    f"Не удалось записать сотрудника в Moodle: {exc}. Письмо не отправлено.",
                    [_employee_link(actor, target)],
                    {"error": str(exc)},
                )

        if not db.query(MoodleCourseCache).filter(MoodleCourseCache.id == course_id).first():
            db.add(MoodleCourseCache(id=course_id, fullname=course_name, shortname=f"course_{course_id}"))
            db.flush()

        db.add(
            MoodleEnrollment(
                user_id=target.id,
                course_id=course_id,
                enrolled_at=datetime.now(timezone.utc),
                status="not_started",
                progress=0.0,
            )
        )
        db.flush()

        # Автоматическая отправка письма после новой записи (UC-06).
        mail_status = "sent"
        mail_note = ""
        if not target.email:
            mail_status = "no_email"
            mail_note = "Уведомление не отправлено: у сотрудника не указан email."
        else:
            platform_url = (os.getenv("PLATFORM_URL") or "").strip().rstrip("/")
            course_link = f"{platform_url}/hr/employees/{target.id}" if platform_url else f"/hr/employees/{target.id}"
            try:
                invoke_mail_function(
                    to_email=target.email,
                    subject=f"Назначен курс: {course_name}",
                    message=(
                        f"Здравствуйте, {_full_name(target)}!\n"
                        f"Вам назначен учебный курс «{course_name}».\n"
                        f"Назначил: {_full_name(actor)}.\n"
                        f"Ссылка: {course_link}"
                    ),
                )
                mail_note = f"Уведомление автоматически отправлено на {target.email}."
            except MailFunctionError as exc:
                mail_status = "failed"
                mail_note = f"Запись сохранена, но уведомление на {target.email} не отправлено ({exc})."

        reply = f"Курс «{course_name}» назначен сотруднику {_full_name(target)}.\n{mail_note}"
        links = [_employee_link(actor, target)]
        if actor.role in ("admin", "hr", "manager"):
            links.append({"label": "MCP-ассистент Moodle", "to": "/assistant"})
        payload = {"course_id": course_id, "user_id": target.id, "mail_status": mail_status}
        status_label = "succeeded" if mail_status == "sent" else "partial"

    elif intent == "send_notification":
        if actor.role not in ("admin", "hr", "manager"):
            raise HTTPException(status_code=403, detail="Рассылка уведомлений доступна руководителям, HR и администраторам.")
        recipient_ids = [int(uid) for uid in params.get("recipient_ids") or []]
        message_text = str(params.get("message") or "").strip()
        subject = str(params.get("subject") or f"Уведомление от {_full_name(actor)}")

        sent: list[dict[str, str]] = []
        failed: list[dict[str, str]] = []
        links = []

        for uid in recipient_ids:
            target = accessible_by_id.get(uid)
            if not target:
                failed.append({"user": f"ID {uid}", "error": "Нет доступа"})
                continue
            if not target.email:
                failed.append({"user": _full_name(target), "error": "Email не указан"})
                continue
            try:
                invoke_mail_function(to_email=target.email, subject=subject, message=message_text)
                sent.append({"user": _full_name(target), "email": target.email})
            except MailFunctionError as exc:
                failed.append({"user": _full_name(target), "email": target.email, "error": str(exc)})
            links.append(_employee_link(actor, target))

        summary_parts = [f"Итог рассылки: отправлено {len(sent)} из {len(recipient_ids)}."]
        if sent:
            summary_parts.append("Доставлено: " + ", ".join(item["user"] for item in sent) + ".")
        if failed:
            summary_parts.append(
                "Ошибки: " + "; ".join(f"{item['user']} ({item['error']})" for item in failed) + "."
            )
        reply = "\n".join(summary_parts)
        payload = {"sent": sent, "failed": failed}
        status_label = "succeeded" if not failed else ("partial" if sent else "failed")

    else:
        return "Неизвестное подготовленное действие.", [], {"error": "unknown_pending"}

    log_entry = AgentActionLog(
        user_id=actor.id,
        chat_id=chat.id,
        idempotency_key=idempotency_key,
        intent=intent,
        status=status_label,
        result_json={"reply": reply, "links": links, "payload": payload},
    )
    db.add(log_entry)
    chat.pending_action_json = None
    db.flush()
    return reply, links, payload


# ---------- Изменение параметров черновика (pending_action) ----------


def _apply_pending_modification(
    db: Session,
    actor: User,
    chat: AgentChat,
    text: str,
) -> tuple[str, list[dict[str, str]], dict[str, Any]]:
    pending = dict(chat.pending_action_json or {})
    intent = pending.get("intent")
    params = dict(pending.get("params") or {})
    accessible = _accessible_users(db, actor)
    accessible_by_id = {u.id: u for u in accessible}
    low = text.lower().replace("ё", "е")

    changed = False
    if intent == "create_task":
        ids = list(params.get("assignee_ids") or [])
        mentioned, _ = _match_users_in_text(text, accessible, (chat.context_json or {}).get("selected_user_id"))
        if mentioned:
            if re.search(r"\b(убери|убрать|исключи)\b", low):
                remove_ids = {u.id for u in mentioned}
                ids = [uid for uid in ids if uid not in remove_ids]
            elif re.search(r"\b(замени|вместо)\b", low):
                ids = [u.id for u in mentioned]
            else:
                for u in mentioned:
                    if u.id not in ids:
                        ids.append(u.id)
            params["assignee_ids"] = ids
            changed = True

        new_due = _parse_russian_date(text)
        if new_due:
            params["due_date"] = new_due.isoformat()
            changed = True

        m_title = re.search(r"(?:название|текст|заголовок|содержание)\s+(?:на\s+)?[:«\"]?(.+?)[\"»]?$", text, flags=re.IGNORECASE)
        if m_title:
            params["title"] = m_title.group(1).strip(" «»\"")
            changed = True

        if not changed:
            return "Не удалось понять, какой параметр задачи изменить. Например: «Добавь Петрова» или «Перенеси срок на понедельник».", [], {"pending_action": pending}

        names = [_full_name(accessible_by_id[uid]) for uid in params["assignee_ids"] if uid in accessible_by_id]
        due_str = datetime.fromisoformat(params["due_date"]).strftime("%d.%m.%Y") if params.get("due_date") else "не указан"
        new_pending = {
            "idempotency_key": uuid.uuid4().hex,
            "intent": "create_task",
            "title": "Создание поручения",
            "summary": f"Задача «{params['title']}» → {', '.join(names) or 'не выбраны'}, срок: {due_str}",
            "params": params,
        }
        chat.pending_action_json = new_pending
        return (
            f"Параметры обновлены. Требуется новое подтверждение:\n"
            f"• Задача: «{params['title']}»\n"
            f"• Исполнители: {', '.join(names) or 'не выбраны'}\n"
            f"• Срок: {due_str}\n"
            "Подтвердить назначение?",
            [],
            {"pending_action": new_pending},
        )

    if intent == "send_notification":
        ids = list(params.get("recipient_ids") or [])
        mentioned, _ = _match_users_in_text(text, accessible, (chat.context_json or {}).get("selected_user_id"))
        if mentioned:
            if re.search(r"\b(убери|убрать|исключи)\b", low):
                remove_ids = {u.id for u in mentioned}
                ids = [uid for uid in ids if uid not in remove_ids]
            elif re.search(r"\b(замени|вместо)\b", low):
                ids = [u.id for u in mentioned]
            else:
                for u in mentioned:
                    if u.id not in ids:
                        ids.append(u.id)
            params["recipient_ids"] = ids
            changed = True

        m_msg = re.search(r"(?:текст|сообщение)\s+(?:на\s+)?[:«\"]?(.+?)[\"»]?$", text, flags=re.IGNORECASE)
        if m_msg:
            params["message"] = m_msg.group(1).strip(" «»\"")
            changed = True

        if not changed:
            return "Уточните, что изменить в рассылке: например «Добавь Петрова» или «Измени текст на Встреча в 11:00».", [], {"pending_action": pending}

        names = [_full_name(accessible_by_id[uid]) for uid in params["recipient_ids"] if uid in accessible_by_id]
        new_pending = {
            "idempotency_key": uuid.uuid4().hex,
            "intent": "send_notification",
            "title": "Отправка уведомления",
            "summary": f"Получатели ({len(names)}): {', '.join(names)}. Текст: {params['message']}",
            "params": params,
        }
        chat.pending_action_json = new_pending
        return (
            f"Параметры рассылки обновлены. Требуется новое подтверждение:\n"
            f"• Получатели: {', '.join(names) or 'не выбраны'}\n"
            f"• Сообщение: {params['message']}\n"
            "Отправить уведомление?",
            [],
            {"pending_action": new_pending},
        )

    return "Для текущего действия правка параметров не поддерживается — подтвердите или отмените его.", [], {"pending_action": pending}


# ---------- Обработчики намерений UC-01..UC-08 ----------


def _handle_navigate_section(actor: User, text: str) -> tuple[str, list[dict[str, str]], dict[str, Any]]:
    low = text.lower().replace("ё", "е")
    sections: list[tuple[str, str, str, set[str]]] = [
        ("статистик", "Статистика", "/statistics", {"admin", "hr", "manager", "user"}),
        ("лидер", "Список лидеров", "/leaderboards", {"admin", "hr", "manager", "user"}),
        ("соревнован", "Соревнования и управление задачами", "/manager", {"admin", "manager"}),
        ("задач", "Мои задачи" if actor.role == "user" else "Задачи и соревнования", "/" if actor.role == "user" else "/manager", {"admin", "manager", "user"}),
        ("сотрудник", "Сотрудники", "/hr/employees", {"admin", "hr", "manager"}),
        ("кадр", "Кадры и роли", "/hr/staffing", {"admin", "hr", "manager"}),
        ("штат", "Штатные роли", "/hr/staffing", {"admin", "hr", "manager"}),
        ("компетенц", "Компетенции", "/hr/competencies", {"admin", "hr", "manager"}),
        ("карт", "Карта развития" if actor.role == "user" else "Карты развития", "/roadmap" if actor.role == "user" else "/hr/roadmaps", {"admin", "hr", "manager", "user"}),
        ("админ", "Администрирование", "/admin", {"admin"}),
        ("ассистент", "MCP-ассистент", "/assistant", {"admin", "hr", "manager"}),
        ("профил", "Профиль", "/profile", {"admin", "hr", "manager", "user"}),
        ("главн", "Главная", "/" if actor.role == "user" else ("/manager" if actor.role == "manager" else "/hr/staffing"), {"admin", "hr", "manager", "user"}),
    ]
    for pattern, label, route, allowed_roles in sections:
        if pattern in low:
            if actor.role not in allowed_roles:
                return f"У вашей роли нет доступа к разделу «{label}».", [], {"access_denied": True}
            return f"Открыть раздел «{label}» можно по ссылке ниже.", [{"label": f"Перейти: {label}", "to": route}], {"route": route}

    return "Не удалось определить нужный раздел. Уточните, например: «Открой статистику», «Открой задачи» или «Открой сотрудников».", [], {}


def _handle_find_employee(
    db: Session,
    actor: User,
    chat: AgentChat,
    text: str,
) -> tuple[str, list[dict[str, str]], dict[str, Any]]:
    ctx = dict(chat.context_json or {})
    accessible = _accessible_users(db, actor)
    matched, _ = _match_users_in_text(text, accessible, ctx.get("selected_user_id"))

    if not matched:
        if actor.role == "user":
            return (
                "Вы можете просматривать только свой профиль.",
                [{"label": "Мой профиль", "to": "/profile"}],
                {},
            )
        return "Сотрудник не найден среди доступных вам подразделений. Уточните фамилию или имя.", [], {}

    if len(matched) > 1:
        ctx["last_candidate_user_ids"] = [u.id for u in matched[:5]]
        chat.context_json = ctx
        rows = [{"Сотрудник": _full_name(u), "Отдел": u.department or "—", "Должность": u.position or "—"} for u in matched[:5]]
        links = [_employee_link(actor, u) for u in matched[:5]]
        return "Найдено несколько сотрудников. Уточните, кого выбрать:", links, {"table": rows}

    target = matched[0]
    ctx["selected_user_id"] = target.id
    chat.context_json = ctx
    low = text.lower().replace("ё", "е")

    links = [_employee_link(actor, target)]
    if "статистик" in low:
        links.append({"label": "Статистика", "to": "/statistics"})
    if "обуч" in low or "курс" in low:
        return _handle_list_courses(db, actor, chat, text)

    reply = (
        f"Найден сотрудник: {_full_name(target)}\n"
        f"Отдел: {target.department or 'не указан'} · Должность: {target.position or 'не указана'} · Email: {target.email or 'не указан'}.\n"
        "Сотрудник сохранён в контексте диалога — вы можете спросить «Покажи его задачи» или «Открой его обучение»."
    )
    return reply, links, {"employee_id": target.id}


def _handle_create_task(
    db: Session,
    actor: User,
    chat: AgentChat,
    text: str,
) -> tuple[str, list[dict[str, str]], dict[str, Any]]:
    ctx = dict(chat.context_json or {})
    accessible = _accessible_users(db, actor)
    matched, dept_mentioned = _match_users_in_text(text, accessible, ctx.get("selected_user_id"))

    if not matched:
        if actor.role == "user" or re.search(r"\b(мне|себе)\b", text.lower()):
            matched = [actor]
        elif ctx.get("selected_user_id"):
            found = [u for u in accessible if u.id == ctx["selected_user_id"]]
            matched = found

    if not matched:
        return "Уточните исполнителя задачи (фамилию сотрудника) или выберите сотрудника сначала.", [], {}

    if any(u.id != actor.id for u in matched) and actor.role not in ("admin", "hr", "manager"):
        return "Назначать задачи другим сотрудникам могут только руководители, HR и администраторы.", [], {"access_denied": True}

    title = _extract_task_title(text, matched)
    if not title or len(title) < 3:
        return "Уточните содержание поручения (что именно нужно сделать).", [], {}

    due_dt = _parse_russian_date(text)
    if not due_dt:
        return (
            f"Поручение «{title}» для {', '.join(_full_name(u) for u in matched)}: укажите срок выполнения (например, «до пятницы» или «20.10.2026»).",
            [],
            {},
        )

    ctx["selected_user_id"] = matched[0].id
    chat.context_json = ctx

    pending = {
        "idempotency_key": uuid.uuid4().hex,
        "intent": "create_task",
        "title": "Создание поручения",
        "summary": f"Задача «{title}» → {', '.join(_full_name(u) for u in matched)}, срок: {due_dt.strftime('%d.%m.%Y')}",
        "params": {
            "title": title,
            "assignee_ids": [u.id for u in matched],
            "due_date": due_dt.isoformat(),
        },
    }
    chat.pending_action_json = pending

    reply = (
        "Подготовлено назначение задачи. Проверьте параметры и подтвердите:\n"
        f"• Содержание: «{title}»\n"
        f"• Исполнители ({len(matched)}): {', '.join(_full_name(u) for u in matched)}\n"
        f"• Срок: {due_dt.strftime('%d.%m.%Y')}\n"
        "Вы можете уточнить («Добавь Петрова», «Перенеси срок на понедельник») или нажать «Подтвердить»."
    )
    return reply, [], {"pending_action": pending}


def _handle_list_tasks(
    db: Session,
    actor: User,
    chat: AgentChat,
    text: str,
) -> tuple[str, list[dict[str, str]], dict[str, Any]]:
    ctx = dict(chat.context_json or {})
    accessible = _accessible_users(db, actor)
    accessible_ids = {u.id for u in accessible}
    low = text.lower().replace("ё", "е")

    # Если просят открыть конкретную задачу из списка.
    if re.search(r"\b(открой|покажи)\s+(?:перв|втор|трет|четверт|пят|задачу\s*(?:№|#|номер|\d))", low):
        task, ambiguous = _resolve_task_from_text(db, actor, accessible_ids, text, ctx)
        if task:
            ctx["selected_task_id"] = task.id
            ctx["selected_user_id"] = task.user_id
            chat.context_json = ctx
            status_name = task.status.name if task.status else "—"
            due_str = task.due_date.strftime("%d.%m.%Y") if task.due_date else "не указан"
            reply = (
                f"Карточка задачи #{task.id}: «{task.title}»\n"
                f"Исполнитель: {_full_name(task.user) if task.user else task.user_id} · Статус: {status_name} · Срок: {due_str}\n"
                f"Описание: {task.description or '—'}"
            )
            return reply, [{"label": f"Открыть задачу #{task.id}", "to": f"/tasks/{task.id}"}], {"task_id": task.id}
        if ambiguous:
            return "Найдено несколько похожих задач, уточните номер задачи.", [], {}

    matched_users, dept_mentioned = _match_users_in_text(text, accessible, ctx.get("selected_user_id"))
    query = (
        db.query(Task)
        .options(joinedload(Task.status), joinedload(Task.user))
        .filter(Task.user_id.in_(accessible_ids), Task.is_archived.is_(False))
    )

    filters_desc: list[str] = []
    if matched_users and not dept_mentioned:
        target_ids = [u.id for u in matched_users]
        query = query.filter(Task.user_id.in_(target_ids))
        filters_desc.append("исполнитель: " + ", ".join(_full_name(u) for u in matched_users))
        ctx["selected_user_id"] = matched_users[0].id
    elif "мои" in low or actor.role == "user":
        query = query.filter(Task.user_id == actor.id)
        filters_desc.append("мои задачи")

    now = _utcnow_naive()
    if re.search(r"просрочен", low):
        wasted_ids = [s.id for s in db.query(TaskStatus).filter(TaskStatus.code == "wasted").all()]
        done_ids = [s.id for s in db.query(TaskStatus).filter(TaskStatus.code.in_(["done", "hold done"])).all()]
        tasks_all = query.all()
        tasks = [
            t for t in tasks_all
            if (t.status_id in wasted_ids) or (t.due_date and t.due_date < now and t.status_id not in done_ids)
        ]
        filters_desc.append("просроченные")
    elif re.search(r"ожидающ\w*\s+подтвержден|ждут\s+подтвержден|на\s+проверк", low):
        hold = db.query(TaskStatus).filter(TaskStatus.code == "hold done").first()
        tasks = query.filter(Task.status_id == hold.id).all() if hold else []
        filters_desc.append("ожидающие подтверждения")
    elif re.search(r"на\s+этой\s+неделе|за\s+неделю", low):
        period = _parse_russian_period("на этой неделе", now)
        assert period is not None
        tasks = query.filter(Task.due_date >= period[0], Task.due_date <= period[1]).all()
        filters_desc.append("со сроком на этой неделе")
    else:
        tasks = query.order_by(Task.due_date.asc().nullslast(), Task.id.desc()).limit(15).all()

    if not tasks:
        scope_note = f" ({', '.join(filters_desc)})" if filters_desc else ""
        return f"Подходящих задач{scope_note} не найдено.", [], {"table": []}

    tasks = tasks[:15]
    ctx["last_task_ids"] = [t.id for t in tasks]
    ctx["selected_task_id"] = tasks[0].id
    chat.context_json = ctx

    rows = [
        {
            "№": idx + 1,
            "Задача": t.title,
            "Исполнитель": _full_name(t.user) if t.user else str(t.user_id),
            "Срок": t.due_date.strftime("%d.%m.%Y") if t.due_date else "—",
            "Статус": t.status.name if t.status else "—",
        }
        for idx, t in enumerate(tasks)
    ]
    links = [{"label": f"#{t.id}: {t.title[:36]}", "to": f"/tasks/{t.id}"} for t in tasks[:5]]
    scope_note = f" ({', '.join(filters_desc)})" if filters_desc else ""
    reply = f"Найдено задач{scope_note}: {len(tasks)}. Вы можете назвать номер задачи («Открой задачу 1») или перейти по ссылкам ниже."
    return reply, links, {"table": rows}


def _handle_view_task_result(
    db: Session,
    actor: User,
    chat: AgentChat,
    text: str,
) -> tuple[str, list[dict[str, str]], dict[str, Any]]:
    ctx = dict(chat.context_json or {})
    accessible_ids = {u.id for u in _accessible_users(db, actor)}
    task, ambiguous = _resolve_task_from_text(db, actor, accessible_ids, text, ctx)

    if ambiguous:
        return "Найдено несколько задач. Уточните номер задачи, результат которой нужно открыть.", [], {}
    if not task:
        return "Сначала выберите задачу (например, «Покажи задачи ожидающие подтверждения»), чтобы открыть её результат.", [], {}

    ctx["selected_task_id"] = task.id
    ctx["selected_user_id"] = task.user_id
    chat.context_json = ctx

    status_code = task.status.code if task.status else ""
    status_name = task.status.name if task.status else "—"
    if status_code not in ("hold done", "done") and not task.completed_at:
        return (
            f"По задаче «{task.title}» результат ещё не сдан (текущий статус: {status_name}).",
            [{"label": f"Открыть задачу #{task.id}", "to": f"/tasks/{task.id}"}],
            {"task_id": task.id},
        )

    latest_review = (
        db.query(TaskReview)
        .filter(TaskReview.task_id == task.id)
        .order_by(TaskReview.reviewed_at.desc())
        .first()
    )
    completed_str = task.completed_at.strftime("%d.%m.%Y %H:%M") if task.completed_at else "дата не указана"
    reply_lines = [
        f"Результат по задаче #{task.id} «{task.title}»:",
        f"• Исполнитель: {_full_name(task.user) if task.user else task.user_id}",
        f"• Статус: {status_name} (отправлено: {completed_str})",
        f"• Описание / итог: {task.description or 'Описание не заполнено'}",
    ]
    if latest_review:
        reply_lines.append(f"• Последняя проверка: {'принята' if latest_review.accepted else 'возвращена'}")
    elif status_code == "hold done" and actor.role in ("admin", "manager"):
        reply_lines.append("Задача ожидает подтверждения — скажите «Подтверди выполнение», чтобы зачесть её.")

    return (
        "\n".join(reply_lines),
        [{"label": f"Открыть карточку задачи #{task.id}", "to": f"/tasks/{task.id}"}],
        {"task_id": task.id},
    )


def _handle_confirm_task_request(
    db: Session,
    actor: User,
    chat: AgentChat,
    text: str,
) -> tuple[str, list[dict[str, str]], dict[str, Any]]:
    if actor.role not in ("admin", "manager"):
        return "Подтверждать выполнение задач могут только руководители и администраторы.", [], {"access_denied": True}

    ctx = dict(chat.context_json or {})
    accessible_ids = {u.id for u in _accessible_users(db, actor)}
    task, ambiguous = _resolve_task_from_text(db, actor, accessible_ids, text, ctx)
    if ambiguous:
        return "Уточните номер задачи, выполнение которой нужно подтвердить.", [], {}
    if not task:
        return "Не выбрана задача для подтверждения. Сначала откройте список задач, ожидающих подтверждения.", [], {}

    done_status = db.query(TaskStatus).filter(TaskStatus.code == "done").first()
    hold_status = db.query(TaskStatus).filter(TaskStatus.code == "hold done").first()
    if done_status and task.status_id == done_status.id:
        return (
            f"Задача «{task.title}» уже подтверждена (статус «{done_status.name}»).",
            [{"label": f"Открыть задачу #{task.id}", "to": f"/tasks/{task.id}"}],
            {},
        )
    if hold_status and task.status_id != hold_status.id:
        cur_name = task.status.name if task.status else "—"
        return (
            f"Задача «{task.title}» сейчас в статусе «{cur_name}» и не ожидает подтверждения.",
            [{"label": f"Открыть задачу #{task.id}", "to": f"/tasks/{task.id}"}],
            {},
        )

    target_name = _full_name(task.user) if task.user else f"ID {task.user_id}"
    pending = {
        "idempotency_key": uuid.uuid4().hex,
        "intent": "confirm_task",
        "title": "Подтверждение выполнения задачи",
        "summary": f"Задача #{task.id} «{task.title}» ({target_name}): статус «Ожидает подтверждения» → «Выполнено»",
        "params": {"task_id": task.id},
    }
    chat.pending_action_json = pending
    return (
        "Подтвердите изменение статуса задачи:\n"
        f"• Задача: #{task.id} «{task.title}»\n"
        f"• Исполнитель: {target_name}\n"
        "• Изменение статуса: Ожидает подтверждения → Выполнено\n"
        "Нажмите «Подтвердить» или скажите «Подтверждаю».",
        [{"label": f"Карточка задачи #{task.id}", "to": f"/tasks/{task.id}"}],
        {"pending_action": pending},
    )


def _handle_list_courses(
    db: Session,
    actor: User,
    chat: AgentChat,
    text: str,
) -> tuple[str, list[dict[str, str]], dict[str, Any]]:
    ctx = dict(chat.context_json or {})
    accessible = _accessible_users(db, actor)
    low = text.lower().replace("ё", "е")

    # Запрос по отделу: «У кого есть незавершённое обучение?»
    if re.search(r"у\s+кого|кто\s+не\s+заверш", low) and actor.role in ("admin", "hr", "manager"):
        accessible_ids = [u.id for u in accessible]
        rows_db = (
            db.query(MoodleEnrollment, User, MoodleCourseCache)
            .join(User, User.id == MoodleEnrollment.user_id)
            .join(MoodleCourseCache, MoodleCourseCache.id == MoodleEnrollment.course_id)
            .filter(MoodleEnrollment.user_id.in_(accessible_ids), MoodleEnrollment.status != "completed")
            .order_by(User.last_name, MoodleCourseCache.fullname)
            .limit(20)
            .all()
        )
        if not rows_db:
            return "Незавершённых курсов у доступных сотрудников не найдено.", [], {"table": []}
        table = [
            {
                "Сотрудник": _full_name(u),
                "Курс": c.fullname,
                "Статус": e.status,
                "Прогресс": f"{round(e.progress)}%" if e.progress is not None else "нет данных",
            }
            for e, u, c in rows_db
        ]
        unique_users = list({u.id: u for _e, u, _c in rows_db}.values())
        links = [_employee_link(actor, u) for u in unique_users[:5]]
        return f"Сотрудники с незавершённым обучением ({len(table)} записей):", links, {"table": table}

    matched, _ = _match_users_in_text(text, accessible, ctx.get("selected_user_id"))
    if not matched:
        if actor.role == "user" or "мои" in low or "мой" in low:
            matched = [actor]
        elif ctx.get("selected_user_id"):
            matched = [u for u in accessible if u.id == ctx["selected_user_id"]]

    if not matched:
        return "Уточните сотрудника, курсы которого нужно посмотреть (например: «Какие курсы назначены Иванову?»).", [], {}
    if len(matched) > 1:
        return "Найдено несколько сотрудников: " + ", ".join(_full_name(u) for u in matched[:5]) + ". Уточните, кого выбрать.", [], {}

    target = matched[0]
    ctx["selected_user_id"] = target.id
    chat.context_json = ctx

    only_incomplete = bool(re.search(r"незавершен", low))
    q = (
        db.query(MoodleEnrollment, MoodleCourseCache)
        .join(MoodleCourseCache, MoodleCourseCache.id == MoodleEnrollment.course_id)
        .filter(MoodleEnrollment.user_id == target.id)
    )
    if only_incomplete:
        q = q.filter(MoodleEnrollment.status != "completed")
    enrollments = q.order_by(MoodleCourseCache.fullname).all()

    sync_state = db.query(MoodleSyncState).filter(MoodleSyncState.id == 1).first()
    sync_note = ""
    if sync_state and sync_state.last_success_at:
        sync_note = f" Актуальность Moodle: {sync_state.last_success_at.strftime('%d.%m.%Y %H:%M')}."
    elif not moodle_sync_enabled():
        sync_note = " (Показаны локальные данные: интеграция Moodle не настроена.)"

    if not enrollments:
        suffix = " незавершённых" if only_incomplete else ""
        return (
            f"У сотрудника {_full_name(target)} нет{suffix} назначенных курсов.{sync_note}",
            [_employee_link(actor, target)],
            {"table": []},
        )

    table = []
    missing_progress = 0
    for enrol, course in enrollments:
        if enrol.progress is None:
            missing_progress += 1
        table.append(
            {
                "Курс": course.fullname,
                "Статус": "Завершён" if enrol.status == "completed" else ("В процессе" if enrol.status == "in_progress" else "Не начат"),
                "Прогресс": f"{round(enrol.progress)}%" if enrol.progress is not None else "нет данных",
            }
        )

    note_missing = f" По {missing_progress} курсам прогресс отсутствует." if missing_progress else ""
    reply = f"Курсы сотрудника {_full_name(target)} ({len(table)}):{note_missing}{sync_note}"
    return reply, [_employee_link(actor, target)], {"table": table}


def _handle_assign_course_request(
    db: Session,
    actor: User,
    chat: AgentChat,
    text: str,
) -> tuple[str, list[dict[str, str]], dict[str, Any]]:
    if actor.role not in ("admin", "hr", "manager"):
        return "Назначать курсы сотрудникам могут только руководители, HR и администраторы.", [], {"access_denied": True}

    ctx = dict(chat.context_json or {})
    accessible = _accessible_users(db, actor)
    matched, _ = _match_users_in_text(text, accessible, ctx.get("selected_user_id"))
    if not matched and ctx.get("selected_user_id"):
        matched = [u for u in accessible if u.id == ctx["selected_user_id"]]

    if not matched:
        return "Уточните сотрудника, которому нужно назначить курс.", [], {}
    if len(matched) > 1:
        return "Найдено несколько сотрудников (" + ", ".join(_full_name(u) for u in matched[:5]) + "). Уточните одного исполнителя.", [], {}

    target = matched[0]
    ctx["selected_user_id"] = target.id
    chat.context_json = ctx

    courses = _resolve_course_candidates(db, text)
    if not courses:
        return "Не удалось найти указанный курс в каталоге Moodle. Проверьте название курса.", [], {}
    if len(courses) > 1:
        return "Найдено несколько похожих курсов: " + ", ".join(f"«{c['fullname']}»" for c in courses) + ". Уточните название.", [], {}

    course = courses[0]
    existing = (
        db.query(MoodleEnrollment)
        .filter(MoodleEnrollment.user_id == target.id, MoodleEnrollment.course_id == course["id"])
        .first()
    )
    if existing:
        return (
            f"{_full_name(target)} уже записан на курс «{course['fullname']}». Повторное назначение и письмо не требуются.",
            [_employee_link(actor, target)],
            {"already_enrolled": True},
        )

    pending = {
        "idempotency_key": uuid.uuid4().hex,
        "intent": "assign_course",
        "title": "Назначение курса",
        "summary": f"Курс «{course['fullname']}» → {_full_name(target)} (+ автоматическое письмо)",
        "params": {
            "user_id": target.id,
            "course_id": course["id"],
            "course_name": course["fullname"],
        },
    }
    chat.pending_action_json = pending
    email_note = f"Письмо уйдёт автоматически на {target.email}." if target.email else "Внимание: у сотрудника не указан email — запись сохранится без отправки письма."
    return (
        "Подтвердите запись на курс:\n"
        f"• Сотрудник: {_full_name(target)}\n"
        f"• Курс: «{course['fullname']}»\n"
        f"• {email_note}",
        [_employee_link(actor, target)],
        {"pending_action": pending},
    )


def _handle_department_summary(
    db: Session,
    actor: User,
    chat: AgentChat,
    text: str,
) -> tuple[str, list[dict[str, str]], dict[str, Any]]:
    ctx = dict(chat.context_json or {})
    now = _utcnow_naive()
    period = _parse_russian_period(text, now)
    if period:
        start_dt, end_dt, period_label = period
        ctx["selected_period"] = {"start": start_dt.isoformat(), "end": end_dt.isoformat(), "label": period_label}
        chat.context_json = ctx
    elif ctx.get("selected_period"):
        saved = ctx["selected_period"]
        start_dt = datetime.fromisoformat(saved["start"])
        end_dt = datetime.fromisoformat(saved["end"])
        period_label = saved["label"]
    else:
        start_dt = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        end_dt = now
        period_label = f"за текущий месяц ({start_dt.strftime('%m.%Y')})"

    accessible = _accessible_users(db, actor)
    accessible_ids = [u.id for u in accessible]
    low = text.lower().replace("ё", "е")

    tasks = (
        db.query(Task)
        .options(joinedload(Task.status), joinedload(Task.user))
        .filter(
            Task.user_id.in_(accessible_ids),
            Task.is_archived.is_(False),
            ((Task.due_date >= start_dt) & (Task.due_date <= end_dt))
            | ((Task.created_at >= start_dt) & (Task.created_at <= end_dt)),
        )
        .all()
    )

    done_codes = {"done"}
    overdue_tasks = [
        t for t in tasks
        if (t.status and t.status.code == "wasted")
        or (t.due_date and t.due_date < now and (not t.status or t.status.code not in {"done", "hold done"}))
    ]
    completed_tasks = [t for t in tasks if t.status and t.status.code in done_codes]

    if re.search(r"сотрудник\w*\s+с\s+просрочен", low):
        if not overdue_tasks:
            return f"Сотрудников с просроченными задачами ({period_label}) не найдено.", [{"label": "Статистика", "to": "/statistics"}], {"table": []}
        by_user: dict[int, tuple[User, int]] = {}
        for t in overdue_tasks:
            if t.user:
                prev = by_user.get(t.user.id)
                by_user[t.user.id] = (t.user, (prev[1] + 1) if prev else 1)
        table = [{"Сотрудник": _full_name(u), "Просрочено задач": cnt} for u, cnt in by_user.values()]
        links = [_employee_link(actor, u) for u, _ in list(by_user.values())[:5]]
        return f"Сотрудники с просроченными задачами ({period_label}):", links, {"table": table}

    enrollments = (
        db.query(MoodleEnrollment)
        .filter(MoodleEnrollment.user_id.in_(accessible_ids))
        .all()
    )
    completed_courses = sum(1 for e in enrollments if e.status == "completed")
    incomplete_courses = len(enrollments) - completed_courses

    sync_state = db.query(MoodleSyncState).filter(MoodleSyncState.id == 1).first()
    if sync_state and sync_state.last_success_at:
        moodle_freshness = sync_state.last_success_at.strftime("%d.%m.%Y %H:%M")
    else:
        moodle_freshness = "синхронизация Moodle не выполнялась (данные могут быть неполными)"

    metrics = [
        {"Показатель": "Сотрудников в выборке", "Значение": len(accessible)},
        {"Показатель": "Всего задач за период", "Значение": len(tasks)},
        {"Показатель": "Завершено задач", "Значение": len(completed_tasks)},
        {"Показатель": "Просрочено задач", "Значение": len(overdue_tasks)},
        {"Показатель": "Курсов завершено / в процессе", "Значение": f"{completed_courses} / {incomplete_courses}"},
    ]
    reply = (
        f"Управленческая сводка ({period_label}):\n"
        f"• Задачи: всего {len(tasks)}, завершено {len(completed_tasks)}, просрочено {len(overdue_tasks)}.\n"
        f"• Обучение: завершено курсов {completed_courses}, незавершённых {incomplete_courses}.\n"
        f"• Актуальность данных: задачи — на {now.strftime('%d.%m.%Y %H:%M')}; Moodle — {moodle_freshness}."
    )
    links = [{"label": "Открыть статистику", "to": "/statistics"}]
    if actor.role in ("admin", "hr", "manager"):
        links.append({"label": "Сотрудники", "to": "/hr/employees"})
    return reply, links, {"table": metrics}


def _handle_send_notification_request(
    db: Session,
    actor: User,
    chat: AgentChat,
    text: str,
) -> tuple[str, list[dict[str, str]], dict[str, Any]]:
    if actor.role not in ("admin", "hr", "manager"):
        return "Отправка уведомлений сотрудникам доступна только руководителям, HR и администраторам.", [], {"access_denied": True}

    ctx = dict(chat.context_json or {})
    accessible = _accessible_users(db, actor)

    # Разделяем получателей и текст сообщения (по двоеточию или после ключевого слова).
    if ":" in text:
        head, body = text.split(":", 1)
        body = body.strip()
    else:
        head = text
        m_body = re.search(r"(?:сообщение|текст|о\s+том\s+что|что)\s+(.+)$", text, flags=re.IGNORECASE)
        body = m_body.group(1).strip() if m_body else ""

    matched, _dept = _match_users_in_text(head, accessible, ctx.get("selected_user_id"))
    if not matched:
        return "Уточните получателей уведомления (например: «Отправь моему отделу: встреча завтра в 10» или «Отправь Иванову и Петрову: подготовьте отчёты»).", [], {}
    if not body:
        return "Уточните текст сообщения после двоеточия (например: «Отправь Иванову: подготовьте отчёт»).", [], {}

    missing_email = [_full_name(u) for u in matched if not u.email]
    warning = f"\nВнимание: нет email у {', '.join(missing_email)} — вы можете скорректировать список перед отправкой." if missing_email else ""

    pending = {
        "idempotency_key": uuid.uuid4().hex,
        "intent": "send_notification",
        "title": "Отправка уведомления",
        "summary": f"Получатели ({len(matched)}): {', '.join(_full_name(u) for u in matched)}. Текст: {body}",
        "params": {
            "recipient_ids": [u.id for u in matched],
            "message": body,
            "subject": f"Уведомление от {_full_name(actor)}",
        },
    }
    chat.pending_action_json = pending

    reply = (
        "Подготовлена рассылка уведомления. Проверьте и подтвердите:\n"
        f"• Получатели ({len(matched)}): {', '.join(_full_name(u) for u in matched)}\n"
        f"• Текст: {body}{warning}\n"
        "Нажмите «Подтвердить» или уточните состав/текст."
    )
    return reply, [], {"pending_action": pending}


def _build_next_suggestions(
    db: Session,
    actor: User,
    chat: AgentChat,
    intent: str,
    last_user_text: str = "",
) -> list[str]:
    """Генерирует ровно 3 следующих запроса на основе контекста чата, намерения и роли."""
    ctx = chat.context_json or {}
    pending = chat.pending_action_json
    is_mgr = actor.role in ("admin", "hr", "manager")
    can_confirm = actor.role in ("admin", "manager")

    selected_user: User | None = None
    if ctx.get("selected_user_id"):
        selected_user = db.query(User).filter(User.id == int(ctx["selected_user_id"])).first()

    selected_task: Task | None = None
    if ctx.get("selected_task_id"):
        selected_task = (
            db.query(Task)
            .options(joinedload(Task.status))
            .filter(Task.id == int(ctx["selected_task_id"]))
            .first()
        )

    candidates: list[str] = []

    if pending:
        p_intent = pending.get("intent")
        if p_intent == "create_task":
            candidates = ["Подтверждаю", "Перенеси срок на понедельник", "Отмена"]
        elif p_intent == "send_notification":
            candidates = ["Подтверждаю", "Измени текст на Встреча перенесена на 11:00", "Отмена"]
        else:
            candidates = ["Подтверждаю", "Отмена"]
    elif intent == "find_employee" and selected_user:
        candidates = (
            [
                "Покажи его задачи",
                "Открой его обучение",
                f"Назначь {selected_user.last_name} подготовить отчёт до пятницы",
            ]
            if is_mgr
            else ["Покажи мои задачи", "Покажи мои курсы", "Открой раздел статистики"]
        )
    elif intent == "list_tasks":
        if selected_task and selected_task.status and selected_task.status.code == "hold done":
            candidates.append("Открой результат этой задачи")
        elif ctx.get("last_task_ids"):
            candidates.append("Открой задачу 1")
        if is_mgr:
            candidates.extend(["Покажи задачи ожидающие подтверждения", "Покажи просроченные задачи"])
        else:
            candidates.extend(["Покажи просроченные задачи", "Открой раздел статистики"])
    elif intent == "view_task_result":
        if can_confirm and selected_task and selected_task.status and selected_task.status.code == "hold done":
            candidates.append("Подтверди выполнение")
        if is_mgr:
            candidates.extend(["Покажи задачи ожидающие подтверждения", "Покажи задачи моего отдела"])
        else:
            candidates.extend(["Покажи мои задачи", "Открой раздел статистики"])
    elif intent == "confirm_task":
        if is_mgr:
            candidates = [
                "Покажи задачи ожидающие подтверждения",
                f"Назначь {selected_user.last_name} новую задачу до пятницы" if selected_user else "Назначь Иванову подготовить отчёт до пятницы",
                "Покажи сводку по задачам и обучению моего отдела за этот месяц",
            ]
    elif intent == "list_courses":
        if is_mgr and selected_user:
            candidates = [
                "Покажи только незавершённые",
                "Какой у него прогресс?",
                "Покажи его задачи",
            ]
        elif is_mgr:
            candidates = [
                "У кого есть незавершённое обучение?",
                "Покажи сводку по задачам и обучению моего отдела за этот месяц",
                "Покажи задачи моего отдела",
            ]
        else:
            candidates = ["Покажи только незавершённые", "Покажи мои задачи", "Открой раздел статистики"]
    elif intent == "assign_course":
        if selected_user and is_mgr:
            candidates = [
                "Открой его обучение",
                "Покажи его задачи",
                "Покажи сводку по задачам и обучению моего отдела за этот месяц",
            ]
    elif intent == "department_summary":
        if is_mgr:
            candidates = [
                "Покажи сотрудников с просроченными задачами",
                "У кого есть незавершённое обучение?",
                "Покажи задачи моего отдела",
            ]
        else:
            candidates = ["Покажи мои задачи", "Покажи мои курсы", "Открой раздел статистики"]
    elif intent == "create_task":
        if is_mgr:
            candidates = [
                "Покажи его задачи" if selected_user else "Покажи задачи моего отдела",
                "Покажи задачи ожидающие подтверждения",
                "Покажи сводку по задачам и обучению моего отдела за этот месяц",
            ]
        else:
            candidates = ["Покажи мои задачи", "Открой раздел статистики", "Покажи мои курсы"]
    elif intent == "send_notification":
        if is_mgr:
            candidates = [
                "Покажи задачи моего отдела",
                "Покажи сводку по задачам и обучению моего отдела за этот месяц",
                "Открой раздел статистики",
            ]
    else:
        if selected_user and is_mgr:
            candidates = ["Покажи его задачи", "Открой его обучение"]
        elif is_mgr:
            candidates = ["Покажи задачи моего отдела", "Покажи сводку по задачам и обучению моего отдела за этот месяц"]
        else:
            candidates = ["Покажи мои задачи", "Покажи мои курсы"]

    # Дополняем до ровно 3 уникальных подсказок из каталога намерений по роли, исключая только что отправленный запрос.
    last_norm = re.sub(r"\s+", " ", (last_user_text or "")).strip().casefold()
    result: list[str] = []
    seen: set[str] = set()
    if last_norm:
        seen.add(last_norm)

    def _push(items: list[str]) -> None:
        for item in items:
            clean = re.sub(r"\s+", " ", (item or "")).strip()
            key = clean.casefold()
            if clean and key not in seen:
                seen.add(key)
                result.append(clean)
                if len(result) == 3:
                    return

    _push(candidates)
    if len(result) < 3:
        classifier = _ensure_classifier_ready(db)
        _push(classifier.default_prompts_for_role(actor.role))
    if len(result) < 3:
        _push(["Покажи мои задачи", "Открой раздел статистики", "Открой профиль"])
    return result[:3]


# ---------- Главная точка входа обработки хода диалога ----------


def process_user_message(
    db: Session,
    actor: User,
    chat: AgentChat,
    text: str,
) -> tuple[AgentMessage, AgentMessage, AgentChat]:
    clean_text = re.sub(r"\s+", " ", (text or "")).strip()
    if not clean_text:
        raise HTTPException(status_code=400, detail="Текст сообщения не может быть пустым")

    # Авто-название чата по первому сообщению пользователя.
    if chat.title == "Новый чат" and not chat.messages:
        chat.title = clean_text[:72] + ("…" if len(clean_text) > 72 else "")

    user_msg = AgentMessage(
        chat_id=chat.id,
        role="user",
        content=clean_text,
        links_json=[],
    )
    db.add(user_msg)
    db.flush()

    prediction = _classify_with_context(db, clean_text, chat)
    intent = prediction.intent
    confidence = prediction.confidence

    links: list[dict[str, str]] = []
    payload: dict[str, Any] = {}

    if intent == "confirm_action" and chat.pending_action_json:
        reply, links, payload = _execute_pending_action(db, actor, chat, dict(chat.pending_action_json))
    elif intent == "cancel_action" and chat.pending_action_json:
        chat.pending_action_json = None
        reply = "Действие отменено. Данные остались без изменений."
        payload = {"cancelled": True}
    elif intent == "modify_pending" and chat.pending_action_json:
        reply, links, payload = _apply_pending_modification(db, actor, chat, clean_text)
    elif confidence < LOW_CONFIDENCE_THRESHOLD:
        reply = (
            "Команда распознана неоднозначно. Попробуйте переформулировать, например:\n"
            "• «Покажи задачи моего отдела»\n"
            "• «Назначь Иванову подготовить отчёт до пятницы»\n"
            "• «Покажи сводку отдела за этот месяц»"
        )
        payload = {"needs_clarification": True, "alternatives": prediction.alternatives}
    elif intent == "navigate_section":
        reply, links, payload = _handle_navigate_section(actor, clean_text)
    elif intent == "find_employee":
        reply, links, payload = _handle_find_employee(db, actor, chat, clean_text)
    elif intent == "create_task":
        reply, links, payload = _handle_create_task(db, actor, chat, clean_text)
    elif intent == "list_tasks":
        reply, links, payload = _handle_list_tasks(db, actor, chat, clean_text)
    elif intent == "view_task_result":
        reply, links, payload = _handle_view_task_result(db, actor, chat, clean_text)
    elif intent == "confirm_task":
        reply, links, payload = _handle_confirm_task_request(db, actor, chat, clean_text)
    elif intent == "list_courses":
        reply, links, payload = _handle_list_courses(db, actor, chat, clean_text)
    elif intent == "assign_course":
        reply, links, payload = _handle_assign_course_request(db, actor, chat, clean_text)
    elif intent == "department_summary":
        reply, links, payload = _handle_department_summary(db, actor, chat, clean_text)
    elif intent == "send_notification":
        reply, links, payload = _handle_send_notification_request(db, actor, chat, clean_text)
    else:
        reply = "Я пока не поддерживаю эту команду. Попробуйте уточнить запрос."

    payload = dict(payload or {})
    payload["follow_up_suggestions"] = _build_next_suggestions(db, actor, chat, intent, clean_text)

    assistant_msg = AgentMessage(
        chat_id=chat.id,
        role="assistant",
        content=reply,
        intent=intent,
        confidence=confidence,
        links_json=links,
        payload_json=payload,
    )
    db.add(assistant_msg)
    chat.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user_msg)
    db.refresh(assistant_msg)
    db.refresh(chat)
    return user_msg, assistant_msg, chat


def confirm_or_cancel_pending(
    db: Session,
    actor: User,
    chat: AgentChat,
    *,
    action: str,
    idempotency_key: str | None = None,
) -> tuple[AgentMessage, AgentChat]:
    pending = chat.pending_action_json
    if action == "cancel":
        chat.pending_action_json = None
        follow_ups = _build_next_suggestions(db, actor, chat, "cancel_action")
        msg = AgentMessage(
            chat_id=chat.id,
            role="assistant",
            content="Действие отменено. Изменения не вносились.",
            intent="cancel_action",
            confidence=1.0,
            links_json=[],
            payload_json={"cancelled": True, "follow_up_suggestions": follow_ups},
        )
        db.add(msg)
        chat.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(msg)
        db.refresh(chat)
        return msg, chat

    # Подтверждение (с проверкой идемпотентности даже при повторном клике после очистки pending_action).
    if idempotency_key:
        existing_log = (
            db.query(AgentActionLog)
            .filter(AgentActionLog.idempotency_key == idempotency_key, AgentActionLog.user_id == actor.id)
            .first()
        )
        if existing_log:
            saved = existing_log.result_json or {}
            follow_ups = _build_next_suggestions(db, actor, chat, existing_log.intent)
            msg = AgentMessage(
                chat_id=chat.id,
                role="assistant",
                content=saved.get("reply") or "Команда уже выполнена ранее; повторная отправка не выполнялась.",
                intent=existing_log.intent,
                confidence=1.0,
                links_json=saved.get("links") or [],
                payload_json={
                    "idempotent_replay": True,
                    **(saved.get("payload") or {}),
                    "follow_up_suggestions": follow_ups,
                },
            )
            db.add(msg)
            db.commit()
            db.refresh(msg)
            db.refresh(chat)
            return msg, chat

    if not pending:
        raise HTTPException(status_code=400, detail="Нет ожидающего подтверждения действия")

    if idempotency_key and pending.get("idempotency_key") != idempotency_key:
        raise HTTPException(status_code=409, detail="Параметры действия были изменены — требуется подтвердить актуальный черновик")

    reply, links, payload = _execute_pending_action(db, actor, chat, dict(pending))
    executed_intent = str(pending.get("intent") or "confirm_action")
    payload = dict(payload or {})
    payload["follow_up_suggestions"] = _build_next_suggestions(db, actor, chat, executed_intent)
    msg = AgentMessage(
        chat_id=chat.id,
        role="assistant",
        content=reply,
        intent=executed_intent,
        confidence=1.0,
        links_json=links,
        payload_json=payload,
    )
    db.add(msg)
    chat.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(msg)
    db.refresh(chat)
    return msg, chat
