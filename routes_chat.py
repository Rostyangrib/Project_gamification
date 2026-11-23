import re  # Импорт модуля для работы с регулярными выражениями
import os
import sys
from typing import Optional, List  # Импорт типов для аннотаций: Optional (опциональное значение) и List (список)
from datetime import datetime, timezone  # Импорт класса datetime для работы с датами и временем
from fastapi import APIRouter, Depends, HTTPException  # Импорт компонентов FastAPI: роутер, зависимости и исключения
from sqlalchemy.orm import Session  # Импорт сессии SQLAlchemy для работы с базой данных
from pydantic import BaseModel  # Импорт базового класса для создания моделей данных с валидацией
import requests  # Импорт библиотеки для HTTP-запросов
from ml.ai_analyzer import (
    YandexAPIError,
    YandexRateLimitError,
    analyze_task,
    analyze_task_with_commands,
    direct_task_points as _direct_task_points,
    task_evaluation_enabled,
)
from db import get_db  # Импорт функции для получения сессии базы данных
from database import User, Task, TaskStatus, Tag, TaskTag, \
    Competition  # Импорт моделей базы данных: пользователь, задача, статус, тег, связь задачи с тегом, соревнование
from schemas import TaskResponse  # Импорт схемы ответа для задачи
from dependencies import get_current_user  # Импорт функции для получения текущего авторизованного пользователя
from mail_yc_function import schedule_task_assigned_email

router = APIRouter()  # Создание роутера для группировки эндпоинтов


class ChatMessage(BaseModel):  # Определение модели данных для входящего сообщения чата
    message: str  # Текст сообщения от пользователя

    user_ids: Optional[List[
        int]] = None  # Опциональный список ID пользователей, для которых создается задача (если None, то для текущего пользователя)
    due_date: Optional[
        datetime] = None  # Опциональная дата выполнения задачи, передаётся клиентом (например, из календаря на фронтенде)
    competition_id: Optional[int] = None  # ID соревнования, для которого создаётся задача (с страницы менеджера)
    tag_ids: Optional[List[int]] = None  # ID тегов из таблицы tags для привязки к задаче через task_tags (с страницы менеджера)



class ChatResponse(BaseModel):  # Определение модели данных для ответа чата
    reply: str  # Текст ответа от AI или системы
    task_created: TaskResponse | None = None  # Опциональный объект созданной задачи (если задача была создана)


def _direct_task_mode() -> bool:
    """Whether task creation parses the form request locally."""
    return os.getenv("TASK_CREATION_MODE", "ai").strip().lower() == "direct"


def _direct_task_title(message: str) -> str:
    text = re.sub(r"\s+", " ", message).strip()
    quoted = re.search(r'[«"]\s*(.+?)\s*[»"]', text)
    if quoted:
        return quoted.group(1).strip()

    # Calendar forms currently send phrases such as "Создай задачу ...".
    # Strip only that command shell; arbitrary user text remains the title.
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


@router.post("/api/chat", response_model=ChatResponse)  # Регистрация POST-эндпоинта /api/chat с указанием модели ответа
@router.post("/chat",
             response_model=ChatResponse)  # Регистрация альтернативного POST-эндпоинта /chat с указанием модели ответа
def chat_with_ai(  # Определение функции обработки запроса на создание задачи через чат
        chat: ChatMessage,  # Параметр: входящее сообщение чата (валидируется через Pydantic)
        current_user: dict = Depends(get_current_user),
        db: Session = Depends(get_db)  # Параметр: сессия базы данных (получается через зависимость)
):
    """
    Принимает естественный язык и создаёт задачу.
    Пример: "Создай задачу 'Купить фрукты' на 12.12.2025, статус В работе, тег срочно"
    """
    statuses = [{"code": s.code, "name": s.name} for s in db.query(
        TaskStatus).all()]  # Получение всех статусов задач из БД и преобразование в список словарей с кодом и названием
    tags = [t.name for t in db.query(Tag).all()]  # Получение всех тегов из БД и преобразование в список названий

    direct_mode = _direct_task_mode()
    try:  # Начало блока обработки исключений при обращении к AI
        ai_response = _task_command_response(chat.message, statuses, tags)
    except YandexRateLimitError as e:  # Обработка исключения превышения лимита запросов к Yandex API
        # Специальная обработка ошибки rate limit - пробрасываем HTTP 429
        # Это позволит тестам фиксировать ошибку
        raise HTTPException(  # Выброс HTTP-исключения с кодом 429 (Too Many Requests)
            status_code=429,  # Установка HTTP-кода статуса 429
            detail="Слишком много запросов к AI. Пожалуйста, подождите несколько секунд и попробуйте снова."
            # Сообщение об ошибке для пользователя
        )
    except YandexAPIError as e:  # Обработка других ошибок Yandex Cloud API
        # Обработка других ошибок Yandex Cloud API
        raise HTTPException(  # Выброс HTTP-исключения с кодом 503 (Service Unavailable)
            status_code=503,  # Установка HTTP-кода статуса 503
            detail=f"Ошибка при обращении к AI сервису: {str(e)}"  # Сообщение об ошибке с деталями исключения
        )
    except requests.exceptions.HTTPError as e:  # Обработка HTTP-ошибок из библиотеки requests (на случай если они не были перехвачены)
        # Обработка других HTTP ошибок (на случай если они не были перехвачены)
        if e.response.status_code == 429:  # Проверка, является ли ошибка превышением лимита запросов
            raise HTTPException(  # Выброс HTTP-исключения с кодом 429
                status_code=429,  # Установка HTTP-кода статуса 429
                detail="Слишком много запросов к AI. Пожалуйста, подождите несколько секунд и попробуйте снова."
                # Сообщение об ошибке
            )
        raise HTTPException(  # Выброс HTTP-исключения с кодом 500 для других HTTP-ошибок
            status_code=500,  # Установка HTTP-кода статуса 500 (Internal Server Error)
            detail=f"Ошибка при обращении к AI сервису: {str(e)}"  # Сообщение об ошибке с деталями
        )
    except Exception as e:  # Обработка всех остальных неожиданных исключений
        # Обработка всех остальных ошибок
        raise HTTPException(  # Выброс HTTP-исключения с кодом 500
            status_code=500,  # Установка HTTP-кода статуса 500
            detail=f"Внутренняя ошибка сервера: {str(e)}"  # Сообщение об общей внутренней ошибке с деталями
        )

    if not ai_response.get(
            "commands"):  # Проверка наличия команд в ответе AI (если команд нет, значит AI просто ответил, но не создал задачу)
        return ChatResponse(reply=ai_response["reply"])  # Возврат ответа только с текстом от AI, без создания задачи

    cmd = ai_response["commands"][0]  # Извлечение первой команды из списка команд (обычно команда создания задачи)
    if cmd.get("action") != "create_task":  # Проверка, что действие команды - создание задачи
        return ChatResponse(
            reply="Я пока умею только создавать задачи.")  # Возврат сообщения, если команда не для создания задачи

    task_data = cmd.get("task_data", {})  # Извлечение данных задачи из команды (словарь с полями задачи)
    title = str(task_data.get("title",
                              "")).strip()  # Получение названия задачи, преобразование в строку и удаление пробелов по краям
    if not title:  # Проверка, что название задачи не пустое
        return ChatResponse(
            reply="Не удалось определить название задачи.")  # Возврат ошибки, если название не определено

    status_code = str(task_data.get("status_code",
                                    "todo")).strip()  # Получение кода статуса задачи (по умолчанию "todo"), преобразование в строку и удаление пробелов
    status_obj = db.query(TaskStatus).filter(
        TaskStatus.code == status_code).first()  # Поиск объекта статуса в БД по коду
    if not status_obj:  # Проверка, найден ли статус в БД
        fallback_status = db.query(
            TaskStatus).first()  # Получение первого доступного статуса из БД как запасной вариант
        if fallback_status:  # Проверка, есть ли хотя бы один статус в БД
            status_obj = fallback_status  # Использование первого найденного статуса
        else:  # Если в БД нет ни одного статуса
            status_obj = TaskStatus(code="todo", name="К выполнению")  # Создание нового статуса по умолчанию
            db.add(status_obj)  # Добавление статуса в сессию БД
            db.commit()  # Сохранение изменений в БД
            db.refresh(status_obj)  # Обновление объекта статуса из БД (получение ID)

    # Дата выполнения задачи теперь всегда должна приходить явно от клиента (например, из календаря),
    # мы больше не используем и не парсим дату из текста команды AI.
    due_date = chat.due_date

    # Нормализуем дату: если она с таймзоной (offset-aware), переводим в UTC и делаем naive,
    # чтобы можно было корректно сравнивать с датами соревнований из БД (которые без таймзоны).
    if due_date and isinstance(due_date, datetime) and due_date.tzinfo is not None:
        due_date = due_date.astimezone(timezone.utc).replace(tzinfo=None)

    if not due_date:  # Проверка наличия даты выполнения задачи
        return ChatResponse(  # Возврат ответа с ошибкой, если дата не указана
            reply="Дата выполнения задачи не указана. Пожалуйста, выберите дату в календаре и повторите запрос."
        )

    description = str(task_data.get("description",
                                    "")).strip()  # Получение описания задачи, преобразование в строку и удаление пробелов по краям

    normalized_title = re.sub(r"\s+", " ",
                              title.lower())  # Нормализация названия: приведение к нижнему регистру и замена множественных пробелов одним
    normalized_desc = re.sub(r"\s+", " ",
                             description.lower())  # Нормализация описания: приведение к нижнему регистру и замена множественных пробелов одним

    banned_fragments = [  # Определение списка запрещенных фрагментов текста
        "покур", "раскур", "курить", "курев", "сигарет", "кальян",  # Слова, связанные с курением
    ]
    if any(frag in normalized_title or frag in normalized_desc for frag in
           banned_fragments):  # Проверка наличия запрещенных фрагментов в названии или описании
        return ChatResponse(  # Возврат ответа с ошибкой, если найдены запрещенные слова
            reply=(
                    ai_response.get("reply", "")  # Получение ответа от AI
                    + " Я не могу создавать задачи, связанные с курением или подобными действиями. "  # Добавление сообщения о запрете
                      "Пожалуйста, переформулируйте запрос в безопасном и рабочем контексте."
            # Добавление инструкции по переформулировке
            ).strip()  # Удаление лишних пробелов
        )

    if not description:  # Проверка наличия описания задачи (не пустое ли оно)
        return ChatResponse(  # Возврат ответа с ошибкой, если описание отсутствует
            reply=(
                    ai_response.get("reply", "")  # Получение ответа от AI
                    + " Описание задачи отсутствует или получилось пустым. "  # Добавление сообщения об отсутствии описания
                      "Пожалуйста, добавьте краткое, понятное описание: что именно нужно сделать и к какому результату прийти."
            # Добавление инструкции по заполнению описания
            ).strip()  # Удаление лишних пробелов
        )

    if normalized_desc == normalized_title and len(
            normalized_desc.split()) <= 3:  # Проверка, что описание не отличается от названия и содержит не более 3 слов
        return ChatResponse(  # Возврат ответа с ошибкой, если описание слишком короткое и повторяет заголовок
            reply=(
                    ai_response.get("reply", "")  # Получение ответа от AI
                    + " Описание задачи слишком короткое и повторяет заголовок. "  # Добавление сообщения о недостаточности описания
                      "Пожалуйста, уточните, что именно нужно сделать, где и к какому результату прийти."
            # Добавление инструкции по уточнению описания
            ).strip()  # Удаление лишних пробелов
        )

    # Используем estimated_points из первого AI запроса, чтобы избежать дублирования вызовов
    estimated_points = task_data.get("estimated_points",
                                     50)  # Получение оценки сложности задачи из данных команды (по умолчанию 50 баллов)

    # Если estimated_points не был установлен в первом запросе, вызываем analyze_task
    # Это может произойти только если analyze_task_with_commands не смог определить сложность
    if estimated_points == 50 and "estimated_points" not in task_data:  # Проверка, что оценка не была установлена (значение по умолчанию и отсутствие в данных)
        try:  # Начало блока обработки исключений при анализе задачи
            # The direct form supplies a title. Use it without the generated description.
            ai_analysis = analyze_task(
                title, "" if direct_mode else description, generate_details=direct_mode
            )
            # Проверяем, является ли задача бессмысленной
            if ai_analysis.get("estimated_points") is None or ai_analysis.get(
                    "is_meaningless"):  # Проверка, что задача не бессмысленна и оценка определена
                return ChatResponse(  # Возврат ответа с ошибкой, если задача бессмысленна
                    reply=f"Задача бессмысленна или неконкретна: {ai_analysis.get('explanation', 'Не удалось оценить задачу')}"
                    # Сообщение с объяснением от AI
                )
            estimated_points = ai_analysis["estimated_points"]  # Сохранение оценки сложности из анализа
            if direct_mode:
                title = ai_analysis["title"]
                description = ai_analysis["description"]
                if any(frag in title.lower() or frag in description.lower() for frag in banned_fragments):
                    return ChatResponse(reply="Сформулируйте задачу в рабочем контексте.")
        except YandexRateLimitError as exc:
            raise HTTPException(
                status_code=429,
                detail="Слишком много запросов к AI. Пожалуйста, повторите попытку позже.",
            ) from exc
        except YandexAPIError as exc:
            raise HTTPException(
                status_code=503,
                detail="Не удалось сформировать и оценить задачу через YandexGPT.",
            ) from exc
    else:  # Если оценка уже была получена из первого запроса
        # Создаем минимальный ai_analysis для совместимости
        ai_analysis = {  # Создание словаря с метаданными анализа для совместимости с остальным кодом
            "estimated_points": estimated_points,  # Сохранение оценки сложности
            "explanation": (
                "Фиксированная оценка тестового режима"
                if direct_mode
                else "Оценка получена из первичного анализа"
            ),
            "model_used": "direct" if direct_mode else "cached",
            "confidence": 1.0 if direct_mode else 0.8
        }

    user_ids_to_create = chat.user_ids if chat.user_ids else [current_user[
                                                                  "user"].id]  # Определение списка ID пользователей: если указаны в запросе - используем их, иначе - текущий пользователь

    users = db.query(User).filter(
        User.id.in_(user_ids_to_create)).all()  # Получение всех пользователей из БД по списку ID
    if len(users) != len(user_ids_to_create):  # Проверка, что все указанные пользователи найдены в БД
        return ChatResponse(
            reply="Один или несколько указанных пользователей не найдены.")  # Возврат ошибки, если не все пользователи найдены

    # Проверка, что дата выполнения задачи находится в рамках дедлайна соревнования (если передан competition_id)
    competition_id = chat.competition_id
    if competition_id and due_date:
        competition = db.query(Competition).filter(Competition.id == competition_id).first()
        if competition:
            if due_date < competition.start_date or due_date > competition.end_date:
                return ChatResponse(
                    reply=(
                        ai_response.get("reply", "")
                        + f" Дата выполнения задачи ({due_date.strftime('%d.%m.%Y') if isinstance(due_date, datetime) else str(due_date)}) выходит за рамки "
                        f"соревнования «{competition.title}» (с {competition.start_date.strftime('%d.%m.%Y')} "
                        f"по {competition.end_date.strftime('%d.%m.%Y')}). "
                        "Пожалуйста, укажите дату в пределах периода соревнования."
                    ).strip()
                )

    created_tasks = []  # Инициализация списка созданных задач
    attached_tags = []  # Инициализация списка прикрепленных тегов

    for user_id in user_ids_to_create:  # Перебор всех пользователей, для которых создается задача
        new_task = Task(  # Создание нового объекта задачи
            user_id=user_id,  # Установка ID пользователя-владельца задачи
            competition_id=competition_id,  # ID соревнования (со страницы менеджера)
            status_id=status_obj.id,  # Установка ID статуса задачи
            title=title,  # Установка названия задачи
            description=description,  # Установка описания задачи
            estimated_points=estimated_points,  # Установка оценки сложности задачи
            ai_analysis_metadata=ai_analysis,  # Установка метаданных анализа AI
            due_date=due_date,  # Установка даты выполнения задачи
            awarded_points=0  # Установка начисленных баллов (по умолчанию 0)
        )
        db.add(new_task)  # Добавление задачи в сессию БД
        db.flush()  # Принудительная отправка SQL-запроса в БД для получения ID задачи (без коммита)

        for tag_name in task_data.get("tags", []):  # Перебор всех тегов из данных команды
            if not isinstance(tag_name, str) or not tag_name.strip():  # Проверка, что тег - непустая строка
                continue  # Пропуск некорректных тегов
            tag_name = tag_name.strip()  # Удаление пробелов по краям названия тега
            tag = db.query(Tag).filter(Tag.name == tag_name).first()  # Поиск тега в БД по названию
            if not tag:  # Проверка, существует ли тег в БД
                tag = Tag(name=tag_name)  # Создание нового тега, если его нет
                db.add(tag)  # Добавление тега в сессию БД
                db.flush()  # Принудительная отправка SQL-запроса для получения ID тега
            existing = db.query(TaskTag).filter(  # Поиск существующей связи задачи с тегом
                TaskTag.task_id == new_task.id,  # Фильтр по ID задачи
                TaskTag.tag_id == tag.id  # Фильтр по ID тега
            ).first()
            if not existing:  # Проверка, что связь еще не существует
                db.add(TaskTag(task_id=new_task.id, tag_id=tag.id))  # Создание связи задачи с тегом
                if tag_name not in attached_tags:  # Проверка, что тег еще не добавлен в список
                    attached_tags.append(tag_name)  # Добавление названия тега в список для отчета

        # Привязка тегов по ID от клиента (например, с страницы менеджера)
        for tag_id in (chat.tag_ids or []):  # Перебор переданных ID тегов
            tag = db.query(Tag).filter(Tag.id == tag_id).first()  # Поиск тега в БД
            if not tag:  # Пропуск несуществующего тега
                continue
            existing = db.query(TaskTag).filter(
                TaskTag.task_id == new_task.id, TaskTag.tag_id == tag.id
            ).first()
            if not existing:  # Проверка, что связь еще не существует
                db.add(TaskTag(task_id=new_task.id, tag_id=tag.id))  # Создание связи задачи с тегом
                if tag.name not in attached_tags:
                    attached_tags.append(tag.name)

        created_tasks.append(new_task)  # Добавление созданной задачи в список

    db.commit()  # Сохранение всех изменений в БД (задачи, теги, связи)

    for task in created_tasks:  # Перебор всех созданных задач
        db.refresh(task)  # Обновление объектов задач из БД (получение актуальных данных, включая ID)

    print(
        f"[mail] chat: после создания задач, штук={len(created_tasks)} "
        f"(если 0 — AI не вернул create_task или сработала ранняя проверка)",
        file=sys.stderr,
        flush=True,
    )
    by_id = {u.id: u for u in users}
    for task in created_tasks:
        u = by_id.get(task.user_id)
        if u and u.email:
            due_str = task.due_date.strftime("%d.%m.%Y") if task.due_date else "—"
            print(f"[mail] chat: поток почты → {u.email!r}", file=sys.stderr, flush=True)
            schedule_task_assigned_email(u.email, title, due_str, status_obj.name)
        elif u:
            print(f"[mail] chat: у user_id={task.user_id} нет email, пропуск", file=sys.stderr, flush=True)

    reply = f" Задача «{title}» создана"  # Начало формирования ответа с названием задачи
    if len(created_tasks) > 1:  # Проверка, создана ли задача для нескольких пользователей
        reply += f" для {len(created_tasks)} пользователей"  # Добавление информации о количестве пользователей
    if due_date:  # Проверка наличия даты выполнения
        reply += f" Срок: {due_date}."  # Добавление информации о сроке выполнения
    if attached_tags:  # Проверка наличия прикрепленных тегов
        reply += f" Теги: {', '.join(attached_tags)}."  # Добавление списка тегов через запятую
    reply += f" Статус: {status_obj.name}."  # Добавление информации о статусе задачи

    first_task = created_tasks[
        0] if created_tasks else None  # Получение первой созданной задачи (или None, если задач нет)

    return ChatResponse(  # Возврат ответа с результатом создания задачи
        reply=ai_response["reply"] + " " + reply,  # Объединение ответа AI с информацией о созданной задаче
        task_created=TaskResponse.from_orm(first_task) if first_task else None
        # Преобразование первой задачи в схему ответа (или None)
    )
