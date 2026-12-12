from datetime import datetime, timezone
import re

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from auth import get_password_hash
from database import (
    Competition,
    Department,
    Participant,
    Reward,
    RewardType,
    Tag,
    Task,
    TaskReview,
    TaskStatus,
    TaskStatusHistory,
    User,
)
from db import get_db
from dependencies import VALID_ROLES, get_current_user, require_admin, require_manager
from schemas import (
    CompetitionResponse,
    CompetitionUpdate,
    ParticipantResponse,
    ParticipantUpdate,
    RewardResponse,
    RewardTypeResponse,
    RewardTypeUpdate,
    RewardUpdate,
    TagResponse,
    TagUpdate,
    TaskResponse,
    TaskStatusResponse,
    TaskStatusUpdate,
    TaskUpdate,
    UserResponse,
    UserUpdate,
)

router = APIRouter(prefix="", tags=["PUT"])

_USER_EDITABLE_TASK_FIELDS = {"title", "description"}


def _to_naive_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _apply_user_updates(user: User, payload: UserUpdate, db: Session, *, allow_role: bool) -> None:
    fields = payload.model_fields_set
    if payload.first_name is not None:
        user.first_name = payload.first_name
    if payload.last_name is not None:
        user.last_name = payload.last_name
    user.name = f"{user.first_name} {user.last_name}".strip()

    if payload.email and payload.email != user.email:
        if db.query(User).filter(User.email == payload.email).first():
            raise HTTPException(status_code=400, detail="Пользователь с таким email уже существует")
        user.email = payload.email

    if payload.password:
        user.password_hash = get_password_hash(payload.password)

    if allow_role:
        if "role" in fields and payload.role is not None:
            if payload.role not in VALID_ROLES:
                raise HTTPException(
                    status_code=400,
                    detail="Недопустимая роль. Используйте 'admin', 'hr', 'manager' или 'user'",
                )
            user.role = payload.role
        if "department_id" in fields:
            if payload.department_id is None:
                user.department_id = None
                user.department = ""
            else:
                dept = db.query(Department).filter(Department.id == payload.department_id).first()
                if not dept:
                    raise HTTPException(status_code=404, detail="Подразделение не найдено")
                user.department_id = dept.id
                user.department = dept.name
        if "position" in fields:
            user.position = (payload.position or "").strip() or None
        if "manager_id" in fields:
            if payload.manager_id is None:
                user.manager_id = None
            elif payload.manager_id == user.id:
                raise HTTPException(status_code=400, detail="Пользователь не может быть собственным руководителем")
            else:
                mgr = db.query(User).filter(User.id == payload.manager_id).first()
                if not mgr:
                    raise HTTPException(status_code=404, detail="Руководитель не найден")
                user.manager_id = mgr.id


def _ensure_competition_started(db: Session, competition_id: int | None, action_label: str) -> None:
    if not competition_id:
        return
    competition = db.query(Competition).filter(Competition.id == competition_id).first()
    if not competition or not competition.start_date:
        return
    start_date = _to_naive_utc(competition.start_date)
    if start_date and datetime.utcnow() < start_date:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Нельзя {action_label} до начала соревнования. "
                f"Соревнование начинается {start_date.strftime('%d.%m.%Y %H:%M')}"
            ),
        )


def _user_response_with_competition(db: Session, user: User) -> UserResponse:
    p = (
        db.query(Participant)
        .filter(Participant.user_id == user.id)
        .order_by(Participant.competition_id.desc())
        .first()
    )
    return UserResponse(
        id=user.id,
        first_name=user.first_name,
        last_name=user.last_name,
        username=user.username,
        email=user.email,
        role=user.role,
        department_id=user.department_id,
        department=user.department,
        position=user.position,
        manager_id=user.manager_id,
        current_competition_id=p.competition_id if p else None,
        moodle_id=user.moodle_id,
    )


@router.put("/users/me", response_model=UserResponse)
def update_own_user(
    payload: UserUpdate,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user: User = current_user["user"]
    _apply_user_updates(user, payload, db, allow_role=False)
    db.commit()
    db.refresh(user)
    return _user_response_with_competition(db, user)


@router.put("/admin/users/{user_id}", response_model=UserResponse)
def update_user_by_admin(
    user_id: int,
    payload: UserUpdate,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    _apply_user_updates(user, payload, db, allow_role=True)
    db.commit()
    db.refresh(user)
    return _user_response_with_competition(db, user)


@router.put("/task-statuses/{status_id}", response_model=TaskStatusResponse)
def update_task_status(
    status_id: int,
    update_data: TaskStatusUpdate,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    status_obj = db.query(TaskStatus).filter(TaskStatus.id == status_id).first()
    if not status_obj:
        raise HTTPException(status_code=404, detail="TaskStatus не найден")

    if update_data.code and update_data.code != status_obj.code:
        if db.query(TaskStatus).filter(TaskStatus.code == update_data.code).first():
            raise HTTPException(status_code=400, detail="TaskStatus с таким code уже существует")

    for field, value in update_data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(status_obj, field, value)

    db.commit()
    db.refresh(status_obj)
    return status_obj


@router.put("/tags/{tag_id}", response_model=TagResponse)
def update_tag(
    tag_id: int,
    update_data: TagUpdate,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    tag = db.query(Tag).filter(Tag.id == tag_id).first()
    if not tag:
        raise HTTPException(status_code=404, detail="Tag не найден")

    if update_data.name and update_data.name != tag.name:
        if db.query(Tag).filter(Tag.name == update_data.name).first():
            raise HTTPException(status_code=400, detail="Tag с таким именем уже существует")

    for field, value in update_data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(tag, field, value)

    db.commit()
    db.refresh(tag)
    return tag


@router.put("/tasks/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: int,
    update_data: TaskUpdate,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = (
        db.query(Task)
        .filter(Task.id == task_id, Task.user_id == current_user["user"].id)
        .first()
    )
    if not task:
        raise HTTPException(status_code=404, detail="Task не найдена или не принадлежит вам")

    is_privileged = current_user["role"] in ("admin", "manager")
    new_status_id = update_data.status_id
    old_status_id = task.status_id
    old_status = db.query(TaskStatus).filter(TaskStatus.id == old_status_id).first()

    if new_status_id and new_status_id != task.status_id:
        new_status = db.query(TaskStatus).filter(TaskStatus.id == new_status_id).first()
        if not new_status:
            raise HTTPException(status_code=400, detail="Недопустимый status_id")

        if new_status.code in ("done", "hold done"):
            _ensure_competition_started(db, task.competition_id, "пометить задачу выполненной")

        if new_status.code == "done" and not is_privileged:
            hold_status = db.query(TaskStatus).filter(TaskStatus.code == "hold done").first()
            if not hold_status:
                raise HTTPException(status_code=403, detail="Подтверждение задачи доступно только менеджеру")
            task.status_id = hold_status.id
        else:
            task.status_id = new_status.id

        effective_status = db.query(TaskStatus).filter(TaskStatus.id == task.status_id).first()
        if effective_status and effective_status.code == "in_progress" and not task.started_at:
            task.started_at = datetime.utcnow()
        if old_status and old_status.code == "done" and effective_status and effective_status.code != "done":
            task.reopened_count = (task.reopened_count or 0) + 1
            task.completed_at = None

    for field, value in update_data.model_dump(exclude_unset=True).items():
        if field == "status_id" or value is None:
            continue
        if not is_privileged and field not in _USER_EDITABLE_TASK_FIELDS:
            continue
        if field in ("due_date", "completed_at"):
            value = _to_naive_utc(value)
        setattr(task, field, value)

    if task.status_id != old_status_id:
        db.add(
            TaskStatusHistory(
                task_id=task.id,
                from_status_id=old_status_id,
                to_status_id=task.status_id,
                due_date_snapshot=task.due_date,
                changed_by_id=current_user["user"].id,
            )
        )
    db.commit()
    db.refresh(task)
    return task


@router.put("/manager/tasks/{task_id}/confirm", response_model=TaskResponse)
def confirm_task_completion(
    task_id: int,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    """Менеджер подтверждает выполнение задачи в статусе 'hold done' и начисляет баллы."""
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task не найдена")

    hold_status = db.query(TaskStatus).filter(TaskStatus.code == "hold done").first()
    done_status = db.query(TaskStatus).filter(TaskStatus.code == "done").first()

    if not done_status:
        raise HTTPException(status_code=400, detail="Статус 'done' не настроен в системе")

    if task.status_id == done_status.id:
        raise HTTPException(status_code=400, detail="Задача уже подтверждена")

    if hold_status and task.status_id != hold_status.id:
        raise HTTPException(status_code=400, detail="Задача не ожидает подтверждения")

    _ensure_competition_started(db, task.competition_id, "подтвердить задачу")

    old_status_id = task.status_id
    task.status_id = done_status.id
    if not task.completed_at:
        task.completed_at = datetime.utcnow()

    points_to_award = task.estimated_points or 0
    if task.due_date:
        due_date = _to_naive_utc(task.due_date)
        if due_date and datetime.utcnow() > due_date:
            points_to_award = 0

    task.awarded_points = points_to_award

    reward_type = db.query(RewardType).filter(RewardType.code == "bonus1").first()
    if not reward_type:
        reward_type = db.query(RewardType).first()

    if reward_type and points_to_award > 0:
        db.add(
            Reward(
                user_id=task.user_id,
                type_id=reward_type.id,
                points_amount=points_to_award,
                reason=f"Выполнена задача (ID: {task.id})",
            )
        )
        if task.competition_id:
            participant = (
                db.query(Participant)
                .filter(
                    Participant.competition_id == task.competition_id,
                    Participant.user_id == task.user_id,
                )
                .first()
            )
            if participant:
                participant.score += points_to_award

    db.add(
        TaskStatusHistory(
            task_id=task.id,
            from_status_id=old_status_id,
            to_status_id=done_status.id,
            due_date_snapshot=task.due_date,
            changed_by_id=current_user["user"].id,
        )
    )
    db.add(
        TaskReview(
            task_id=task.id,
            reviewer_id=current_user["user"].id,
            accepted=True,
            returned_for_revision=False,
            grade=5.0,
            reviewed_at=datetime.utcnow(),
        )
    )
    from hr_roadmap_service import sync_roadmap_on_task_completed

    sync_roadmap_on_task_completed(db, task, current_user["user"].id)
    db.commit()
    db.refresh(task)
    return task


@router.put("/reward-types/{type_id}", response_model=RewardTypeResponse)
def update_reward_type(
    type_id: int,
    update_data: RewardTypeUpdate,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rt = db.query(RewardType).filter(RewardType.id == type_id).first()
    if not rt:
        raise HTTPException(status_code=404, detail="RewardType не найден")

    if update_data.code and update_data.code != rt.code:
        if db.query(RewardType).filter(RewardType.code == update_data.code).first():
            raise HTTPException(status_code=400, detail="RewardType с таким code уже существует")

    for field, value in update_data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(rt, field, value)

    db.commit()
    db.refresh(rt)
    return rt


@router.put("/rewards/{reward_id}", response_model=RewardResponse)
def update_reward(
    reward_id: int,
    update_data: RewardUpdate,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    reward = db.query(Reward).filter(Reward.id == reward_id).first()
    if not reward:
        raise HTTPException(status_code=404, detail="Reward не найден")

    old_points = reward.points_amount

    if update_data.type_id and update_data.type_id != reward.type_id:
        if not db.query(RewardType).filter(RewardType.id == update_data.type_id).first():
            raise HTTPException(status_code=400, detail="Недопустимый type_id")

    for field, value in update_data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(reward, field, value)

    if update_data.points_amount is not None and update_data.points_amount != old_points:
        delta = update_data.points_amount - old_points
        if reward.reason and "Выполнена задача" in reward.reason:
            task_id_match = re.search(r"ID:\s*(\d+)", reward.reason)
            if task_id_match:
                t = db.query(Task).filter(Task.id == int(task_id_match.group(1))).first()
                if t and t.competition_id:
                    participant = (
                        db.query(Participant)
                        .filter(
                            Participant.competition_id == t.competition_id,
                            Participant.user_id == reward.user_id,
                        )
                        .first()
                    )
                    if participant:
                        participant.score += delta

    db.commit()
    db.refresh(reward)
    return reward


@router.put("/competitions/{competition_id}", response_model=CompetitionResponse)
def update_competition(
    competition_id: int,
    competition_update: CompetitionUpdate,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    competition = db.query(Competition).filter(Competition.id == competition_id).first()
    if not competition:
        raise HTTPException(status_code=404, detail="Соревнование не найдено")

    update_data = competition_update.model_dump(exclude_unset=True)

    new_title = update_data.get("title")
    if new_title and new_title != competition.title:
        if db.query(Competition).filter(Competition.title == new_title).first():
            raise HTTPException(status_code=400, detail="Соревнование с таким названием уже существует")

    if "start_date" in update_data and update_data["start_date"] is not None:
        update_data["start_date"] = _to_naive_utc(update_data["start_date"])
    if "end_date" in update_data and update_data["end_date"] is not None:
        update_data["end_date"] = _to_naive_utc(update_data["end_date"])

    effective_start = update_data.get("start_date", competition.start_date)
    effective_end = update_data.get("end_date", competition.end_date)
    if effective_start and effective_end and effective_end <= effective_start:
        raise HTTPException(status_code=400, detail="Дата окончания должна быть позже даты начала")

    for field, value in update_data.items():
        if value is not None:
            setattr(competition, field, value)

    db.commit()
    db.refresh(competition)
    return competition


@router.put("/participants/{participant_id}", response_model=ParticipantResponse)
def update_participant(
    participant_id: int,
    update_data: ParticipantUpdate,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    """Обновляет score участника соревнования."""
    participant = db.query(Participant).filter(Participant.id == participant_id).first()
    if not participant:
        raise HTTPException(status_code=404, detail="Участник не найден")

    if update_data.score is not None:
        participant.score = update_data.score

    db.commit()
    db.refresh(participant)
    return participant
