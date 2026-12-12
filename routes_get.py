import hmac
import os
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from database import Competition, Participant, Reward, RewardType, Tag, Task, TaskStatus, TaskTag, User
from db import get_db
from dependencies import get_current_user, require_admin, require_management_or_hr, require_manager
from moodle_api import (
    MoodleAPIError,
    list_moodle_courses_for_editing_teacher,
    list_moodle_user_courses,
    moodle_completion_pie_rows,
    moodle_completion_summary,
    moodle_sync_enabled,
)
from schemas import (
    CompetitionDatesResponse,
    CompetitionPendingTasksCount,
    CompetitionResponse,
    MoodleCourseCompletionResponse,
    MoodleCourseResponse,
    RewardResponse,
    RewardTypeResponse,
    TagResponse,
    TaskResponse,
    TaskStatusResponse,
    TaskTitleAndDate,
    UserLeaderboard,
    UserResponse,
    UserStatisticsResponse,
)

router = APIRouter()


def _grafana_infinity_key() -> str:
    return (os.getenv("GRAFANA_INFINITY_KEY") or "").strip()


def _resolve_moodle_user(
    db: Session,
    current: User,
    user_id: Optional[int],
) -> tuple[User, int]:
    """Пользователь, для которого запрашиваем Moodle: сам пользователь или выбранный руководителем/HR."""
    if user_id is not None and current.role in ("admin", "hr", "manager"):
        target = db.query(User).filter(User.id == user_id, User.role == "user").first()
        if not target:
            raise HTTPException(status_code=404, detail="Пользователь не найден")
    else:
        target = current

    if target.moodle_id is None:
        raise HTTPException(
            status_code=400,
            detail="У пользователя нет привязки к Moodle (moodle_id).",
        )
    return target, int(target.moodle_id)


def _user_current_competition(db: Session, user_id: int) -> Optional[int]:
    p = (
        db.query(Participant)
        .filter(Participant.user_id == user_id)
        .order_by(Participant.competition_id.desc())
        .first()
    )
    return p.competition_id if p else None


def _latest_competitions_map(db: Session, user_ids: list[int]) -> dict[int, Optional[int]]:
    if not user_ids:
        return {}
    rows = (
        db.query(Participant.user_id, func.max(Participant.competition_id))
        .filter(Participant.user_id.in_(user_ids))
        .group_by(Participant.user_id)
        .all()
    )
    return {uid: cid for uid, cid in rows}


@router.get("/tasks/latest", response_model=list[TaskTitleAndDate])
def get_latest_tasks(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tasks = (
        db.query(Task.title, Task.due_date)
        .filter(Task.user_id == current_user["user"].id)
        .all()
    )
    return [{"title": task.title, "due_date": task.due_date} for task in tasks]


@router.get("/users", response_model=List[UserResponse])
def get_all_users(
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return db.query(User).all()


@router.get("/competitions/{competition_id}/dates", response_model=CompetitionDatesResponse)
def get_competition_dates(
    competition_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    competition = db.query(Competition).filter(Competition.id == competition_id).first()
    if not competition:
        raise HTTPException(status_code=404, detail="Соревнование не найдено")
    return CompetitionDatesResponse(start_date=competition.start_date, end_date=competition.end_date)


@router.get("/users/only", response_model=List[UserResponse])
def get_only_users(
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    return db.query(User).filter(User.role == "user").all()


@router.get("/moodle/courses", response_model=List[MoodleCourseResponse])
def get_moodle_courses(current_user: dict = Depends(require_management_or_hr)):
    """Курсы Moodle, где текущий пользователь зачислен с правами преподавателя с редактированием."""
    if not moodle_sync_enabled():
        raise HTTPException(
            status_code=503,
            detail="Интеграция с Moodle не настроена (MOODLE_URL / MOODLE_TOKEN)",
        )
    user = current_user["user"]
    if user.moodle_id is None:
        raise HTTPException(
            status_code=400,
            detail="У вашей учётной записи нет привязки к Moodle (moodle_id). "
            "Список курсов доступен только при наличии профиля в Moodle.",
        )
    try:
        raw = list_moodle_courses_for_editing_teacher(int(user.moodle_id))
        return [MoodleCourseResponse(**c) for c in raw]
    except MoodleAPIError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e


@router.get("/moodle/user-courses", response_model=List[MoodleCourseResponse])
def get_moodle_enrolled_courses_for_user(
    user_id: Optional[int] = Query(
        default=None,
        description="Локальный id пользователя (только для admin/manager); иначе — курсы текущего пользователя",
    ),
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """core_enrol_get_users_courses по users.moodle_id выбранного (или текущего) пользователя."""
    if not moodle_sync_enabled():
        raise HTTPException(
            status_code=503,
            detail="Интеграция с Moodle не настроена (MOODLE_URL / MOODLE_TOKEN)",
        )
    current = current_user["user"]
    _target, moodle_user_id = _resolve_moodle_user(db, current, user_id)
    try:
        raw = list_moodle_user_courses(moodle_user_id)
        return [MoodleCourseResponse(**c) for c in raw]
    except MoodleAPIError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e


@router.get("/moodle/course-completion", response_model=MoodleCourseCompletionResponse)
def get_moodle_course_completion(
    course_id: int = Query(..., ge=1),
    user_id: Optional[int] = Query(
        default=None,
        description="Локальный id пользователя (только для admin/manager)",
    ),
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """core_completion_get_course_completion_status — сводка для UI и согласованная с Grafana."""
    if not moodle_sync_enabled():
        raise HTTPException(
            status_code=503,
            detail="Интеграция с Moodle не настроена (MOODLE_URL / MOODLE_TOKEN)",
        )
    current = current_user["user"]
    _target, moodle_user_id = _resolve_moodle_user(db, current, user_id)
    try:
        pct, done, total, overall = moodle_completion_summary(moodle_user_id, course_id)
    except MoodleAPIError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    return MoodleCourseCompletionResponse(
        completion_percent=pct,
        completed_criteria=done,
        total_criteria=total,
        moodle_completed=overall,
        course_id=course_id,
        moodle_user_id=moodle_user_id,
    )


@router.get("/internal/grafana/moodle-completion-pie")
def grafana_infinity_moodle_completion_pie(
    moodle_user_id: int = Query(..., ge=1),
    course_id: int = Query(..., ge=1),
    key: str | None = Query(default=None),
    grafana_key: str | None = Header(default=None, alias="X-Grafana-Key"),
):
    """JSON для датасорса Grafana Infinity (круговая диаграмма). Защита общим ключом GRAFANA_INFINITY_KEY."""
    expected_key = _grafana_infinity_key()
    provided_key = grafana_key or key or ""
    if not expected_key or not hmac.compare_digest(provided_key, expected_key):
        raise HTTPException(status_code=404, detail="Not Found")
    if not moodle_sync_enabled():
        raise HTTPException(status_code=503, detail="Moodle disabled")
    try:
        return moodle_completion_pie_rows(moodle_user_id, course_id)
    except MoodleAPIError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e


@router.get("/users/me", response_model=UserResponse)
def read_own_info(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = current_user["user"]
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
        current_competition_id=_user_current_competition(db, user.id),
        moodle_id=user.moodle_id,
    )


@router.get("/task-statuses", response_model=List[TaskStatusResponse])
def get_task_statuses(db: Session = Depends(get_db)):
    return db.query(TaskStatus).all()


@router.get("/tags", response_model=List[TagResponse])
def get_tags(db: Session = Depends(get_db)):
    return db.query(Tag).all()


@router.get("/tasks", response_model=List[TaskResponse])
def get_tasks(current_user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    return (
        db.query(Task)
        .filter(Task.user_id == current_user["user"].id)
        .options(joinedload(Task.tags))
        .all()
    )


@router.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task_by_id(
    task_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Возвращает задачу по ID: владельцу, администратору, HR или руководителю."""
    task = db.query(Task).options(joinedload(Task.tags)).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Задание не найдено")

    actor = current_user["user"]
    if actor.role not in ("admin", "hr", "manager") and task.user_id != actor.id:
        raise HTTPException(status_code=403, detail="Нет доступа к этому заданию")
    return task


@router.get("/manager/competitions/{competition_id}/tasks", response_model=List[TaskResponse])
def get_competition_tasks_for_manager(
    competition_id: int,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    """Возвращает все задачи конкретного соревнования для менеджера по всем пользователям."""
    competition = db.query(Competition).filter(Competition.id == competition_id).first()
    if not competition:
        raise HTTPException(status_code=404, detail="Соревнование не найдено")

    return (
        db.query(Task)
        .filter(Task.competition_id == competition_id)
        .options(joinedload(Task.tags))
        .all()
    )


@router.get("/reward-types", response_model=List[RewardTypeResponse])
def get_reward_types(db: Session = Depends(get_db)):
    return db.query(RewardType).all()


@router.get("/rewards", response_model=List[RewardResponse])
def get_rewards(current_user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Reward).filter(Reward.user_id == current_user["user"].id).all()


@router.get("/competitions", response_model=List[CompetitionResponse])
def get_competitions(
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    return db.query(Competition).all()


@router.get("/manager/competitions-overview")
def get_competitions_overview(
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    """Compact, real-data dashboard projection for the management screen."""
    competitions = db.query(Competition).order_by(Competition.start_date.desc()).all()
    participant_rows = (
        db.query(Participant.competition_id, func.count(Participant.id))
        .group_by(Participant.competition_id)
        .all()
    )
    task_rows = (
        db.query(
            Task.competition_id,
            func.count(Task.id),
            func.sum(func.coalesce(Task.awarded_points, 0)),
        )
        .filter(Task.competition_id.isnot(None))
        .group_by(Task.competition_id)
        .all()
    )
    done_status = db.query(TaskStatus).filter(TaskStatus.code == "done").first()
    pending_status = db.query(TaskStatus).filter(TaskStatus.code == "hold done").first()

    def count_by_status(status_id):
        if not status_id:
            return {}
        return dict(
            db.query(Task.competition_id, func.count(Task.id))
            .filter(Task.competition_id.isnot(None), Task.status_id == status_id)
            .group_by(Task.competition_id)
            .all()
        )

    participants = dict(participant_rows)
    tasks = {row[0]: {"count": row[1], "points": int(row[2] or 0)} for row in task_rows}
    completed = count_by_status(done_status.id if done_status else None)
    pending = count_by_status(pending_status.id if pending_status else None)

    items = []
    for competition in competitions:
        task_count = tasks.get(competition.id, {}).get("count", 0)
        completed_count = completed.get(competition.id, 0)
        items.append({
            "id": competition.id,
            "title": competition.title,
            "start_date": competition.start_date,
            "end_date": competition.end_date,
            "created_at": competition.created_at,
            "updated_at": competition.updated_at,
            "participants_count": participants.get(competition.id, 0),
            "tasks_count": task_count,
            "completed_tasks_count": completed_count,
            "pending_tasks_count": pending.get(competition.id, 0),
            "awarded_points": tasks.get(competition.id, {}).get("points", 0),
            "completion_percent": round(completed_count * 100 / task_count) if task_count else 0,
        })

    return {
        "items": items,
        "totals": {
            "competitions": len(items),
            "users": db.query(func.count(User.id)).filter(User.role == "user").scalar() or 0,
            "completed_tasks": sum(completed.values()),
        },
    }


@router.get("/competitions/pending-tasks-counts", response_model=List[CompetitionPendingTasksCount])
def get_competitions_pending_tasks_counts(
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    """Количество задач в статусе 'Ожидает подтверждения' по каждому соревнованию."""
    hold_status = db.query(TaskStatus).filter(TaskStatus.code == "hold done").first()
    if not hold_status:
        return []

    rows = (
        db.query(Task.competition_id, func.count(Task.id))
        .filter(Task.competition_id.isnot(None), Task.status_id == hold_status.id)
        .group_by(Task.competition_id)
        .all()
    )

    return [
        CompetitionPendingTasksCount(competition_id=competition_id, pending_count=count)
        for competition_id, count in rows
    ]


@router.get("/competitions/{competition_id}", response_model=CompetitionResponse)
def get_competition(
    competition_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    competition = db.query(Competition).filter(Competition.id == competition_id).first()
    if not competition:
        raise HTTPException(status_code=404, detail="Соревнование не найдено")
    return competition


@router.get("/competitions/{competition_id}/pending-tasks", response_model=List[TaskResponse])
def get_competition_pending_tasks(
    competition_id: int,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    """Задачи соревнования в статусе 'Ожидает подтверждения'."""
    competition = db.query(Competition).filter(Competition.id == competition_id).first()
    if not competition:
        raise HTTPException(status_code=404, detail="Соревнование не найдено")

    hold_status = db.query(TaskStatus).filter(TaskStatus.code == "hold done").first()
    if not hold_status:
        return []

    return (
        db.query(Task)
        .filter(Task.competition_id == competition_id, Task.status_id == hold_status.id)
        .options(joinedload(Task.tags))
        .all()
    )


@router.get("/leaderboard/{competition_id}", response_model=List[UserLeaderboard])
def get_leaderboard(
    competition_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Лидерборд по соревнованию, использует таблицу participants и поле score."""
    comp = db.query(Competition).filter(Competition.id == competition_id).first()
    if not comp:
        raise HTTPException(status_code=404, detail="Соревнование не найдено")

    participants = (
        db.query(Participant, User.first_name, User.last_name, User.role)
        .join(User, Participant.user_id == User.id)
        .filter(Participant.competition_id == competition_id)
        .order_by(Participant.score.desc())
        .all()
    )
    return [
        UserLeaderboard(
            user_id=participant.user_id,
            first_name=first_name,
            last_name=last_name,
            score=participant.score,
            role=role or "user",
        )
        for participant, first_name, last_name, role in participants
    ]


@router.get("/users/me/competitions", response_model=List[CompetitionResponse])
def get_my_competitions(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Соревнования, в которых участвует текущий пользователь."""
    user = current_user["user"]
    return (
        db.query(Competition)
        .join(Participant, Participant.competition_id == Competition.id)
        .filter(Participant.user_id == user.id)
        .order_by(Competition.start_date.desc())
        .all()
    )


@router.get("/participants/competition/{competition_id}")
def get_competition_participants(
    competition_id: int,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    """Участники соревнования вместе с базовой информацией о пользователях."""
    comp = db.query(Competition).filter(Competition.id == competition_id).first()
    if not comp:
        raise HTTPException(status_code=404, detail="Соревнование не найдено")

    rows = (
        db.query(Participant, User)
        .join(User, Participant.user_id == User.id)
        .filter(Participant.competition_id == competition_id)
        .all()
    )
    latest_comp = _latest_competitions_map(db, [user.id for _, user in rows])

    return [
        {
            "participant_id": participant.id,
            "competition_id": participant.competition_id,
            "user_id": user.id,
            "score": participant.score,
            "user": {
                "id": user.id,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "email": user.email,
                "role": user.role,
                "current_competition_id": latest_comp.get(user.id),
            },
        }
        for participant, user in rows
    ]


@router.get("/participants/users")
def get_users_with_participations(
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    """Пользователи (role == 'user') и их участия в соревнованиях."""
    users = db.query(User).filter(User.role == "user").all()
    participations = db.query(Participant).all()

    parts_by_user: dict[int, list[dict]] = {}
    latest_comp: dict[int, int] = {}
    for p in participations:
        parts_by_user.setdefault(p.user_id, []).append(
            {
                "id": p.id,
                "competition_id": p.competition_id,
                "score": p.score,
            }
        )
        prev = latest_comp.get(p.user_id)
        if prev is None or p.competition_id > prev:
            latest_comp[p.user_id] = p.competition_id

    return [
        {
            "id": u.id,
            "first_name": u.first_name,
            "last_name": u.last_name,
            "email": u.email,
            "role": u.role,
            "current_competition_id": latest_comp.get(u.id),
            "participants": parts_by_user.get(u.id, []),
        }
        for u in users
    ]


@router.get("/users/me/statistics", response_model=UserStatisticsResponse)
def get_user_statistics(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
    user_id: Optional[int] = Query(
        default=None,
        description="ID пользователя (для админа/менеджера, чтобы смотреть статистику любого пользователя)",
    ),
    tag_ids: Optional[List[int]] = Query(
        default=None,
        description="ID тегов для фильтрации выполненных задач (задачи, имеющие хотя бы один из тегов)",
    ),
):
    """Статистика по пользователю."""
    current = current_user["user"]

    if user_id is not None and current.role in ("admin", "hr", "manager"):
        target_user = db.query(User).filter(User.id == user_id, User.role == "user").first()
        if not target_user:
            raise HTTPException(status_code=404, detail="Пользователь не найден")
    else:
        target_user = current

    participations = db.query(Participant).filter(Participant.user_id == target_user.id).all()
    total_competitions = len(participations)
    total_score = sum(p.score or 0 for p in participations)

    done_status = db.query(TaskStatus).filter(TaskStatus.code == "done").first()
    wasted_status = db.query(TaskStatus).filter(TaskStatus.code == "wasted").first()

    completed_tasks_count = 0
    wasted_tasks_count = 0
    easy_tasks_count = 0
    medium_tasks_count = 0
    hard_tasks_count = 0
    completed_with_tags_count = 0

    if done_status:
        completed_tasks_q = db.query(Task).filter(
            Task.user_id == target_user.id,
            Task.status_id == done_status.id,
        )
        completed_tasks_count = completed_tasks_q.count()
        easy_tasks_count = completed_tasks_q.filter(Task.estimated_points < 25).count()
        medium_tasks_count = completed_tasks_q.filter(
            Task.estimated_points >= 25,
            Task.estimated_points <= 75,
        ).count()
        hard_tasks_count = completed_tasks_q.filter(Task.estimated_points > 75).count()

    if wasted_status:
        wasted_tasks_count = (
            db.query(Task)
            .filter(Task.user_id == target_user.id, Task.status_id == wasted_status.id)
            .count()
        )

    if done_status and tag_ids:
        completed_with_tags_count = (
            db.query(Task)
            .join(TaskTag, TaskTag.task_id == Task.id)
            .filter(
                Task.user_id == target_user.id,
                Task.status_id == done_status.id,
                TaskTag.tag_id.in_(tag_ids),
            )
            .distinct(Task.id)
            .count()
        )

    return UserStatisticsResponse(
        total_competitions=total_competitions,
        total_score=total_score,
        completed_tasks_count=completed_tasks_count,
        wasted_tasks_count=wasted_tasks_count,
        easy_tasks_count=easy_tasks_count,
        medium_tasks_count=medium_tasks_count,
        hard_tasks_count=hard_tasks_count,
        completed_with_tags_count=completed_with_tags_count,
    )
