import re
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from datetime import datetime

from db import get_db
from database import TaskStatus, TaskStatusHistory, Tag, Task, TaskTag, RewardType, Reward, User, Competition, Participant, TaskReview
from schemas import (
    TaskStatusUpdate, TaskStatusResponse,
    TagUpdate, TagResponse,
    TaskUpdate, TaskResponse,
    RewardTypeUpdate, RewardTypeResponse,
    RewardUpdate, RewardResponse,
    UserUpdate, UserResponse, CompetitionResponse, CompetitionUpdate,
    UserCompetitionAssign, ParticipantUpdate, ParticipantResponse
)
from dependencies import get_current_user, require_admin, require_manager
from auth import get_password_hash

router = APIRouter(prefix="", tags=["PUT"])

@router.put("/users/me", response_model=UserResponse)
def update_own_user(
    payload: UserUpdate,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    user: User = current_user["user"]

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

    db.commit()
    db.refresh(user)
    return user

@router.put("/admin/users/{user_id}", response_model=UserResponse)
def update_user_by_admin(
    user_id: int,
    payload: UserUpdate,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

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

    if payload.role:
        if payload.role not in ['user', 'manager', 'admin']:
            raise HTTPException(status_code=400, detail="Недопустимая роль. Используйте 'user', 'manager' или 'admin'")
        user.role = payload.role

    db.commit()
    db.refresh(user)
    return user


# @router.put("/boards/{board_id}", response_model=BoardResponse)
# def update_board(
#     board_id: int,
#     update_data: BoardUpdate,
#     current_user: dict = Depends(get_current_user),
#     db: Session = Depends(get_db)
# ):
#     board = db.query(Board).filter(
#         Board.id == board_id,
#         Board.user_id == current_user["user"].id
#     ).first()
#     if not board:
#         raise HTTPException(status_code=404, detail="Board не найден или не принадлежит вам")
#
#     for field, value in update_data.dict(exclude_unset=True).items():
#         if value is not None:
#             setattr(board, field, value)
#
#     db.commit()
#     db.refresh(board)
#     return board

@router.put("/task-statuses/{status_id}", response_model=TaskStatusResponse)
def update_task_status(
    status_id: int,
    update_data: TaskStatusUpdate,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db)
):
    status_obj = db.query(TaskStatus).filter(TaskStatus.id == status_id).first()
    if not status_obj:
        raise HTTPException(status_code=404, detail="TaskStatus не найден")

    if update_data.code and update_data.code != status_obj.code:
        if db.query(TaskStatus).filter(TaskStatus.code == update_data.code).first():
            raise HTTPException(status_code=400, detail="TaskStatus с таким code уже существует")

    for field, value in update_data.dict(exclude_unset=True).items():
        if value is not None:
            setattr(status_obj, field, value)

    db.commit()
    db.refresh(status_obj)
    return status_obj

# @router.put("/categories/{category_id}", response_model=CategoryResponse)
# def update_category(
#     category_id: int,
#     update_data: CategoryUpdate,
#     current_user: dict = Depends(get_current_user),
#     db: Session = Depends(get_db)
# ):
#     category = db.query(Category).filter(
#         Category.id == category_id,
#         Category.user_id == current_user["user"].id
#     ).first()
#     if not category:
#         raise HTTPException(status_code=404, detail="Category не найдена или не принадлежит вам")
#
#     for field, value in update_data.dict(exclude_unset=True).items():
#         if value is not None:
#             setattr(category, field, value)
#
#     db.commit()
#     db.refresh(category)
#     return category

@router.put("/tags/{tag_id}", response_model=TagResponse)
def update_tag(
    tag_id: int,
    update_data: TagUpdate,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db)
):
    tag = db.query(Tag).filter(Tag.id == tag_id).first()
    if not tag:
        raise HTTPException(status_code=404, detail="Tag не найден")

    if update_data.name and update_data.name != tag.name:
        if db.query(Tag).filter(Tag.name == update_data.name).first():
            raise HTTPException(status_code=400, detail="Tag с таким именем уже существует")

    for field, value in update_data.dict(exclude_unset=True).items():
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
    db: Session = Depends(get_db)
):
    task = db.query(Task).filter(
        Task.id == task_id,
        Task.user_id == current_user["user"].id
    ).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task не найдена или не принадлежит вам")

    # if update_data.board_id and update_data.board_id != task.board_id:
    #     board = db.query(Board).filter(
    #         Board.id == update_data.board_id,
    #         Board.user_id == current_user["user"].id
    #     ).first()
    #     if not board:
    #         raise HTTPException(status_code=400, detail="Недопустимый board_id")
    #
    # if update_data.category_id and update_data.category_id != task.category_id:
    #     category = db.query(Category).filter(
    #         Category.id == update_data.category_id,
    #         Category.user_id == current_user["user"].id
    #     ).first()
    #     if not category:
    #         raise HTTPException(status_code=400, detail="Недопустимый category_id")

    new_status_id = update_data.status_id
    old_status_id = task.status_id
    old_status = db.query(TaskStatus).filter(TaskStatus.id == old_status_id).first()

    if new_status_id and new_status_id != task.status_id:
        new_status = db.query(TaskStatus).filter(TaskStatus.id == new_status_id).first()
        if not new_status:
            raise HTTPException(status_code=400, detail="Недопустимый status_id")

        # Запрещаем отмечать задачу выполненной/отправленной на подтверждение до начала соревнования
        if new_status.code in ("done", "hold done") and task.competition_id:
            competition = db.query(Competition).filter(Competition.id == task.competition_id).first()
            if competition:
                now = datetime.utcnow()
                start_date = competition.start_date
                if hasattr(start_date, 'replace') and start_date.tzinfo is not None:
                    start_date = start_date.replace(tzinfo=None)
                if now < start_date:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Нельзя пометить задачу выполненной до начала соревнования. Соревнование начинается {start_date.strftime('%d.%m.%Y %H:%M')}"
                    )

        # Обычный пользователь не может сразу ставить статус "done" — переводим в "hold done"
        if new_status.code == "done" and current_user["user"].role not in ("admin", "manager"):
            hold_status = db.query(TaskStatus).filter(TaskStatus.code == "hold done").first()
            task.status_id = hold_status.id if hold_status else new_status.id
        else:
            task.status_id = new_status.id

        effective_status = db.query(TaskStatus).filter(TaskStatus.id == task.status_id).first()
        if effective_status and effective_status.code == "in_progress" and not task.started_at:
            task.started_at = datetime.utcnow()
        if old_status and old_status.code == "done" and effective_status and effective_status.code != "done":
            task.reopened_count = (task.reopened_count or 0) + 1
            task.completed_at = None

    for field, value in update_data.dict(exclude_unset=True).items():
        if field == "status_id":
            continue
        if value is not None:
            setattr(task, field, value)

    if task.status_id != old_status_id:
        db.add(TaskStatusHistory(task_id=task.id, from_status_id=old_status_id, to_status_id=task.status_id, due_date_snapshot=task.due_date, changed_by_id=current_user["user"].id))
    db.commit()
    db.refresh(task)
    return task


@router.put("/manager/tasks/{task_id}/confirm", response_model=TaskResponse)
def confirm_task_completion(
    task_id: int,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db)
):
    """
    Менеджер подтверждает выполнение задачи:
    - задача должна быть в статусе 'hold done'
    - после подтверждения статус меняется на 'done'
    - пользователю начисляются баллы за задачу
    """
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task не найдена")

    hold_status = db.query(TaskStatus).filter(TaskStatus.code == "hold done").first()
    done_status = db.query(TaskStatus).filter(TaskStatus.code == "done").first()

    if not done_status:
        raise HTTPException(status_code=400, detail="Статус 'done' не настроен в системе")

    if hold_status and task.status_id != hold_status.id:
        if task.status_id == done_status.id:
            raise HTTPException(status_code=400, detail="Задача уже подтверждена")
        raise HTTPException(status_code=400, detail="Задача не ожидает подтверждения")

    # Дополнительная проверка начала соревнования (аналогичная обычному обновлению статуса)
    if task.competition_id:
        competition = db.query(Competition).filter(Competition.id == task.competition_id).first()
        if competition:
            now = datetime.utcnow()
            start_date = competition.start_date
            if hasattr(start_date, 'replace') and start_date.tzinfo is not None:
                start_date = start_date.replace(tzinfo=None)
            if now < start_date:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Нельзя подтвердить задачу до начала соревнования. "
                        f"Соревнование начинается {start_date.strftime('%d.%m.%Y %H:%M')}"
                    ),
                )

    # Меняем статус на 'done' и фиксируем время завершения (если ещё не установлено)
    old_status_id = task.status_id
    task.status_id = done_status.id
    if not task.completed_at:
        task.completed_at = datetime.utcnow()

    # Расчёт баллов с учётом дедлайна
    points_to_award = task.estimated_points or 0
    if task.due_date:
        now = datetime.utcnow()
        due_date = task.due_date
        if hasattr(due_date, 'replace') and due_date.tzinfo is not None:
            due_date = due_date.replace(tzinfo=None)
        if now > due_date:
            points_to_award = 0

    # Подбираем тип награды: сначала по коду 'bonus1', иначе любой доступный
    reward_type = db.query(RewardType).filter(RewardType.code == "bonus1").first()
    if not reward_type:
        reward_type = db.query(RewardType).first()

    if reward_type and points_to_award > 0:
        reward = Reward(
            user_id=task.user_id,
            type_id=reward_type.id,
            points_amount=points_to_award,
            reason=f"Выполнена задача (ID: {task.id})",
        )
        db.add(reward)

        # Обновляем score участника соревнования
        if task.competition_id:
            participant = db.query(Participant).filter(
                Participant.competition_id == task.competition_id,
                Participant.user_id == task.user_id,
            ).first()
            if participant:
                participant.score += points_to_award

    db.add(TaskStatusHistory(task_id=task.id, from_status_id=old_status_id, to_status_id=done_status.id, due_date_snapshot=task.due_date, changed_by_id=current_user["user"].id))
    db.add(TaskReview(
        task_id=task.id,
        reviewer_id=current_user["user"].id,
        accepted=True,
        returned_for_revision=False,
        grade=5.0,
        reviewed_at=datetime.utcnow(),
    ))
    db.commit()
    db.refresh(task)
    return task

@router.put("/reward-types/{type_id}", response_model=RewardTypeResponse)
def update_reward_type(
    type_id: int,
    update_data: RewardTypeUpdate,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db)
):
    rt = db.query(RewardType).filter(RewardType.id == type_id).first()
    if not rt:
        raise HTTPException(status_code=404, detail="RewardType не найден")

    if update_data.code and update_data.code != rt.code:
        if db.query(RewardType).filter(RewardType.code == update_data.code).first():
            raise HTTPException(status_code=400, detail="RewardType с таким code уже существует")

    for field, value in update_data.dict(exclude_unset=True).items():
        if value is not None:
            setattr(rt, field, value)

    db.commit()
    db.refresh(rt)
    return rt

@router.put("/rewards/{reward_id}", response_model=RewardResponse)
def update_reward(
    reward_id: int,
    update_data: RewardUpdate,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    reward = db.query(Reward).filter(
        Reward.id == reward_id,
        Reward.user_id == current_user["user"].id
    ).first()
    if not reward:
        raise HTTPException(status_code=404, detail="Reward не найден или не принадлежит вам")

    old_points = reward.points_amount

    if update_data.type_id and update_data.type_id != reward.type_id:
        if not db.query(RewardType).filter(RewardType.id == update_data.type_id).first():
            raise HTTPException(status_code=400, detail="Недопустимый type_id")

    for field, value in update_data.dict(exclude_unset=True).items():
        if value is not None:
            setattr(reward, field, value)

    if update_data.points_amount is not None and update_data.points_amount != old_points:
        delta = update_data.points_amount - old_points
        # Обновляем score в participants по привязке награды к задаче (reason содержит task id)
        if reward.reason and "Выполнена задача" in reward.reason:
            task_id_match = re.search(r'ID:\s*(\d+)', reward.reason)
            if task_id_match:
                try:
                    tid = int(task_id_match.group(1))
                    t = db.query(Task).filter(Task.id == tid, Task.user_id == current_user["user"].id).first()
                    if t and t.competition_id:
                        participant = db.query(Participant).filter(
                            Participant.competition_id == t.competition_id,
                            Participant.user_id == current_user["user"].id
                        ).first()
                        if participant:
                            participant.score += delta
                except (ValueError, AttributeError):
                    pass

    db.commit()
    db.refresh(reward)
    return reward

@router.put("/competitions/{competition_id}", response_model=CompetitionResponse)
def update_competition(
    competition_id: int,
    competition_update: CompetitionUpdate,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db)
):
    competition = db.query(Competition).filter(Competition.id == competition_id).first()
    if not competition:
        raise HTTPException(status_code=404, detail="Соревнование не найдено")

    update_data = competition_update.model_dump(exclude_unset=True)

    if 'start_date' in update_data and update_data['start_date'] is not None:
        start_date = update_data['start_date']
        if start_date.tzinfo is not None:
            update_data['start_date'] = start_date.replace(tzinfo=None)
    
    if 'end_date' in update_data and update_data['end_date'] is not None:
        end_date = update_data['end_date']
        if end_date.tzinfo is not None:
            update_data['end_date'] = end_date.replace(tzinfo=None)
    
    for field, value in update_data.items():
        setattr(competition, field, value)

    db.commit()
    db.refresh(competition)

    return competition

@router.put("/participants/{participant_id}", response_model=ParticipantResponse)
def update_participant(
    participant_id: int,
    update_data: ParticipantUpdate,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db)
):
    """Обновляет score участника соревнования"""
    participant = db.query(Participant).filter(Participant.id == participant_id).first()
    if not participant:
        raise HTTPException(status_code=404, detail="Участник не найден")
    
    if update_data.score is not None:
        participant.score = update_data.score
    
    db.commit()
    db.refresh(participant)
    return participant
