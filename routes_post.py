from datetime import datetime, timezone
import os
import re

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.services.abac import AbacEngine
from auth import create_access_token, get_password_hash, verify_password
from database import (
    Competition,
    Department,
    Participant,
    Reward,
    RewardType,
    Tag,
    Task,
    TaskStatus,
    TaskStatusHistory,
    TaskTag,
    User,
)
from db import get_db
from dependencies import VALID_ROLES, get_current_user, require_admin, require_management_or_hr, require_manager
from mail_yc_function import schedule_task_assigned_email
from ml.ai_analyzer import YandexAPIError, YandexRateLimitError, analyze_task
from moodle_api import (
    MoodleAPIError,
    enrol_user_in_moodle_course,
    ensure_moodle_user,
    moodle_sync_enabled,
)
from schemas import (
    CompetitionCreate,
    CompetitionResponse,
    MoodleEnrolRequest,
    ParticipantCreate,
    ParticipantResponse,
    RewardCreate,
    RewardResponse,
    RewardTypeCreate,
    RewardTypeResponse,
    TagCreate,
    TagResponse,
    TaskCreate,
    TaskResponse,
    TaskStatusCreate,
    TaskStatusResponse,
    TaskTagCreate,
    Token,
    UserCreate,
    UserLogin,
    UserResponse,
)

router = APIRouter()


def _to_naive_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _assign_moodle_id(db_user: User, password: str, db: Session) -> None:
    """Автоматически привязывает новую общую учётную запись к Moodle."""
    if os.getenv("TESTING", "false").lower() == "true" or not moodle_sync_enabled():
        return
    try:
        moodle_id = ensure_moodle_user(
            username=db_user.username,
            email=db_user.email,
            password=password,
            first_name=db_user.first_name,
            last_name=db_user.last_name,
        )
        if moodle_id is not None:
            db_user.moodle_id = moodle_id
            db.commit()
            db.refresh(db_user)
    except MoodleAPIError as exc:
        db.delete(db_user)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Ошибка регистрации в Moodle: {exc}",
        ) from exc


def _create_user_record(user: UserCreate, db: Session, *, allow_admin_fields: bool = False) -> User:
    if db.query(User).filter(User.email == user.email).first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Пользователь с таким email уже существует",
        )
    if db.query(User).filter(User.username == user.username).first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Пользователь с таким именем пользователя уже существует",
        )

    role = "user"
    department_id = None
    department_name = ""
    position = None
    manager_id = None

    if allow_admin_fields:
        if user.role is not None:
            if user.role not in VALID_ROLES:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Недопустимая роль. Используйте 'admin', 'hr', 'manager' или 'user'",
                )
            role = user.role
        if user.department_id is not None:
            dept = db.query(Department).filter(Department.id == user.department_id).first()
            if not dept:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Подразделение не найдено")
            department_id = dept.id
            department_name = dept.name
        if user.position is not None:
            position = user.position.strip() or None
        if user.manager_id is not None:
            mgr = db.query(User).filter(User.id == user.manager_id).first()
            if not mgr:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Руководитель не найден")
            manager_id = mgr.id

    db_user = User(
        first_name=user.first_name,
        last_name=user.last_name,
        name=f"{user.first_name} {user.last_name}".strip(),
        username=user.username,
        email=user.email,
        password_hash=get_password_hash(user.password),
        role=role,
        department_id=department_id,
        department=department_name,
        position=position,
        manager_id=manager_id,
    )
    try:
        db.add(db_user)
        db.commit()
        db.refresh(db_user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Пользователь с таким email или именем пользователя уже существует",
        ) from None

    _assign_moodle_id(db_user, user.password, db)
    return db_user


def _analyze_task_or_raise(title: str, description: str) -> dict:
    try:
        ai_result = analyze_task(title, description, generate_details=True)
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

    if ai_result.get("estimated_points") is None or ai_result.get("is_meaningless"):
        raise HTTPException(
            status_code=400,
            detail=f"Задача бессмысленна или неконкретна: {ai_result.get('explanation', 'Не удалось оценить задачу')}",
        )
    return ai_result


def _persist_task_and_notify(
    db: Session,
    *,
    target_user: User,
    actor_id: int,
    status_obj: TaskStatus,
    title: str,
    description: str | None,
    estimated_points: int,
    ai_analysis_metadata: dict | None,
    due_date: datetime | None,
    competition_id: int | None,
) -> Task:
    db_task = Task(
        user_id=target_user.id,
        competition_id=competition_id,
        status_id=status_obj.id,
        title=title,
        description=description,
        estimated_points=estimated_points,
        ai_analysis_metadata=ai_analysis_metadata,
        due_date=_to_naive_utc(due_date),
        awarded_points=0,
    )
    db.add(db_task)
    db.flush()
    db.add(
        TaskStatusHistory(
            task_id=db_task.id,
            to_status_id=db_task.status_id,
            due_date_snapshot=db_task.due_date,
            changed_by_id=actor_id,
        )
    )
    db.commit()
    db.refresh(db_task)
    due_str = db_task.due_date.strftime("%d.%m.%Y") if db_task.due_date else "—"
    schedule_task_assigned_email(target_user.email, db_task.title, due_str, status_obj.name)
    return db_task


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(user: UserCreate, db: Session = Depends(get_db)):
    return _create_user_record(user, db)


@router.post("/moodle/enrol", status_code=status.HTTP_204_NO_CONTENT)
def moodle_enrol_user(
    body: MoodleEnrolRequest,
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    """Зачисление выбранного пользователя (moodle_id) на курс Moodle (ручное зачисление)."""
    if not moodle_sync_enabled():
        raise HTTPException(
            status_code=503,
            detail="Интеграция с Moodle не настроена (MOODLE_URL / MOODLE_TOKEN)",
        )
    target = db.query(User).filter(User.id == body.user_id).first()
    if not target or target.role != "user":
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    if target.moodle_id is None:
        raise HTTPException(
            status_code=400,
            detail="У пользователя нет учётной записи в Moodle (moodle_id). Зарегистрируйте его через систему.",
        )
    try:
        enrol_user_in_moodle_course(moodle_user_id=target.moodle_id, course_id=body.course_id)
    except MoodleAPIError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    user: UserCreate,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return _create_user_record(user, db, allow_admin_fields=True)


@router.post("/login", response_model=Token)
def login(user: UserLogin, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.email == user.email).first()
    if not db_user or not verify_password(user.password, db_user.password_hash):
        raise HTTPException(
            status_code=401,
            detail="Неверный email или пароль",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not db_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"detail": "Вход запрещён", "reason": "Учётная запись деактивирована"},
        )
    if os.getenv("TESTING", "false").lower() != "true":
        decision = AbacEngine(db).evaluate_access(db_user, "login")
        if not decision.allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"detail": "Вход запрещён", "reason": decision.reason},
            )
    access_token = create_access_token(str(db_user.id), db_user.role)
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "id": db_user.id,
            "email": db_user.email,
            "username": db_user.username,
            "first_name": db_user.first_name,
            "last_name": db_user.last_name,
            "role": db_user.role,
            "department_id": db_user.department_id,
            "department": db_user.department,
            "position": db_user.position,
            "manager_id": db_user.manager_id,
        },
    }


@router.post("/task-statuses", response_model=TaskStatusResponse, status_code=status.HTTP_201_CREATED)
def create_task_status(
    status_data: TaskStatusCreate,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if db.query(TaskStatus).filter(TaskStatus.code == status_data.code).first():
        raise HTTPException(status_code=400, detail="TaskStatus с таким code уже существует")
    db_status = TaskStatus(code=status_data.code, name=status_data.name)
    db.add(db_status)
    db.commit()
    db.refresh(db_status)
    return db_status


@router.post("/tags", response_model=TagResponse, status_code=status.HTTP_201_CREATED)
def create_tag(
    tag: TagCreate,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if db.query(Tag).filter(Tag.name == tag.name).first():
        raise HTTPException(status_code=400, detail="Tag с таким именем уже существует")
    db_tag = Tag(name=tag.name)
    db.add(db_tag)
    db.commit()
    db.refresh(db_tag)
    return db_tag


@router.post("/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    task: TaskCreate,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    status_obj = db.query(TaskStatus).filter(TaskStatus.id == task.status_id).first()
    if not status_obj:
        raise HTTPException(status_code=404, detail="TaskStatus не найден")
    if status_obj.code == "done" and current_user["role"] not in ("admin", "manager"):
        raise HTTPException(status_code=403, detail="Нельзя создать задачу сразу в статусе 'done'")

    ai_result = _analyze_task_or_raise(task.title, task.description or "")
    return _persist_task_and_notify(
        db,
        target_user=current_user["user"],
        actor_id=current_user["user"].id,
        status_obj=status_obj,
        title=ai_result.get("title", task.title),
        description=ai_result.get("description", task.description),
        estimated_points=ai_result["estimated_points"],
        ai_analysis_metadata=ai_result,
        due_date=task.due_date,
        competition_id=task.competition_id,
    )


@router.post("/tasks/{user_id}", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task_for_user(
    user_id: int,
    task: TaskCreate,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target_user = db.query(User).filter(User.id == user_id).first()
    if not target_user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    status_obj = db.query(TaskStatus).filter(TaskStatus.id == task.status_id).first()
    if not status_obj:
        raise HTTPException(status_code=404, detail="TaskStatus не найден")

    ai_result = _analyze_task_or_raise(task.title, task.description or "")
    return _persist_task_and_notify(
        db,
        target_user=target_user,
        actor_id=current_user["user"].id,
        status_obj=status_obj,
        title=ai_result.get("title", task.title),
        description=ai_result.get("description", task.description),
        estimated_points=ai_result["estimated_points"],
        ai_analysis_metadata=ai_result,
        due_date=task.due_date,
        competition_id=task.competition_id,
    )


@router.post("/task-tags", status_code=status.HTTP_201_CREATED)
def create_task_tag(
    task_tag: TaskTagCreate,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = (
        db.query(Task)
        .filter(Task.id == task_tag.task_id, Task.user_id == current_user["user"].id)
        .first()
    )
    if not task:
        raise HTTPException(status_code=404, detail="Task не найдена или не принадлежит пользователю")

    if not db.query(Tag).filter(Tag.id == task_tag.tag_id).first():
        raise HTTPException(status_code=404, detail="Tag не найден")

    existing = (
        db.query(TaskTag)
        .filter(TaskTag.task_id == task_tag.task_id, TaskTag.tag_id == task_tag.tag_id)
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Связь Task-Tag уже существует")

    db.add(TaskTag(task_id=task_tag.task_id, tag_id=task_tag.tag_id))
    db.commit()
    return {"message": "Tag успешно привязан к задаче"}


@router.post("/reward-types", response_model=RewardTypeResponse, status_code=status.HTTP_201_CREATED)
def create_reward_type(
    reward_type: RewardTypeCreate,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if db.query(RewardType).filter(RewardType.code == reward_type.code).first():
        raise HTTPException(status_code=400, detail="RewardType с таким code уже существует")
    db_rt = RewardType(
        code=reward_type.code,
        name=reward_type.name,
        description=reward_type.description,
    )
    db.add(db_rt)
    db.commit()
    db.refresh(db_rt)
    return db_rt


@router.post("/rewards", response_model=RewardResponse, status_code=status.HTTP_201_CREATED)
def create_reward(
    reward: RewardCreate,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    if not db.query(RewardType).filter(RewardType.id == reward.type_id).first():
        raise HTTPException(status_code=404, detail="RewardType не найден")

    points_to_award = reward.points_amount
    linked_task = None
    if reward.reason and "Выполнена задача" in reward.reason:
        task_id_match = re.search(r"ID:\s*(\d+)", reward.reason)
        if task_id_match:
            linked_task = (
                db.query(Task)
                .filter(Task.id == int(task_id_match.group(1)))
                .first()
            )
            if linked_task and linked_task.due_date:
                due_date = _to_naive_utc(linked_task.due_date)
                if due_date and datetime.utcnow() > due_date:
                    points_to_award = 0

    target_user_id = linked_task.user_id if linked_task else current_user["user"].id
    db_reward = Reward(
        user_id=target_user_id,
        type_id=reward.type_id,
        points_amount=points_to_award,
        reason=reward.reason,
    )
    db.add(db_reward)

    if linked_task and linked_task.competition_id:
        participant = (
            db.query(Participant)
            .filter(
                Participant.competition_id == linked_task.competition_id,
                Participant.user_id == target_user_id,
            )
            .first()
        )
        if participant:
            participant.score += points_to_award

    db.commit()
    db.refresh(db_reward)
    return db_reward


@router.post("/competitions", response_model=CompetitionResponse, status_code=status.HTTP_201_CREATED)
def create_competition(
    competition: CompetitionCreate,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    if db.query(Competition).filter(Competition.title == competition.title).first():
        raise HTTPException(status_code=400, detail="Соревнование с таким названием уже существует")

    competition_data = competition.model_dump()
    start_date = _to_naive_utc(competition_data.get("start_date"))
    end_date = _to_naive_utc(competition_data.get("end_date"))
    if start_date and end_date and end_date <= start_date:
        raise HTTPException(status_code=400, detail="Дата окончания должна быть позже даты начала")
    competition_data["start_date"] = start_date
    competition_data["end_date"] = end_date

    db_competition = Competition(**competition_data)
    db.add(db_competition)
    db.commit()
    db.refresh(db_competition)
    return db_competition


@router.post("/task", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task_single(
    task: TaskCreate,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Создает новую задачу для текущего пользователя."""
    status_obj = db.query(TaskStatus).filter(TaskStatus.id == task.status_id).first()
    if not status_obj:
        raise HTTPException(status_code=404, detail="TaskStatus не найден")

    is_privileged = current_user["role"] in ("admin", "manager")
    if status_obj.code == "done" and not is_privileged:
        raise HTTPException(status_code=403, detail="Нельзя создать задачу сразу в статусе 'done'")

    return _persist_task_and_notify(
        db,
        target_user=current_user["user"],
        actor_id=current_user["user"].id,
        status_obj=status_obj,
        title=task.title,
        description=task.description,
        estimated_points=(task.estimated_points or 0) if is_privileged else 0,
        ai_analysis_metadata=task.ai_analysis_metadata if is_privileged else None,
        due_date=task.due_date,
        competition_id=task.competition_id,
    )


@router.post("/participants", response_model=ParticipantResponse, status_code=status.HTTP_201_CREATED)
def create_participant(
    participant: ParticipantCreate,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    """Создает запись участника соревнования и назначает пользователя на соревнование."""
    if not db.query(Competition).filter(Competition.id == participant.competition_id).first():
        raise HTTPException(status_code=404, detail="Соревнование не найдено")

    if not db.query(User).filter(User.id == participant.user_id).first():
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    existing = (
        db.query(Participant)
        .filter(
            Participant.competition_id == participant.competition_id,
            Participant.user_id == participant.user_id,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Участник уже зарегистрирован на это соревнование")

    db_participant = Participant(
        competition_id=participant.competition_id,
        user_id=participant.user_id,
        score=participant.score or 0,
    )
    db.add(db_participant)
    db.commit()
    db.refresh(db_participant)
    return db_participant
