import re

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import (
    AuditLog,
    Competition,
    Department,
    DevelopmentPlan,
    DevelopmentPlanItem,
    EmployeeCriterionRecord,
    EmployeeDocument,
    HrSignal,
    HrSignalEvent,
    MoodleEnrollment,
    Participant,
    Reward,
    RewardType,
    Skill,
    SkillEvidence,
    Tag,
    Task,
    TaskReview,
    TaskStatus,
    TaskStatusHistory,
    TaskTag,
    User,
)
from db import get_db
from dependencies import get_current_user, require_admin, require_manager
from moodle_activity import MoodleActivityCompletion

router = APIRouter(prefix="", tags=["DELETE"])


def _delete_task_cascade(db: Session, task: Task) -> None:
    db.query(DevelopmentPlanItem).filter(DevelopmentPlanItem.linked_task_id == task.id).update(
        {DevelopmentPlanItem.linked_task_id: None}, synchronize_session=False
    )
    db.query(TaskTag).filter(TaskTag.task_id == task.id).delete(synchronize_session=False)
    db.query(TaskStatusHistory).filter(TaskStatusHistory.task_id == task.id).delete(synchronize_session=False)
    db.query(TaskReview).filter(TaskReview.task_id == task.id).delete(synchronize_session=False)
    db.delete(task)


def _delete_user_cascade(db: Session, user: User) -> None:
    task_ids = [tid for (tid,) in db.query(Task.id).filter(Task.user_id == user.id).all()]
    if task_ids:
        db.query(DevelopmentPlanItem).filter(DevelopmentPlanItem.linked_task_id.in_(task_ids)).update(
            {DevelopmentPlanItem.linked_task_id: None}, synchronize_session=False
        )
        db.query(TaskTag).filter(TaskTag.task_id.in_(task_ids)).delete(synchronize_session=False)
        db.query(TaskStatusHistory).filter(TaskStatusHistory.task_id.in_(task_ids)).delete(synchronize_session=False)
        db.query(TaskReview).filter(TaskReview.task_id.in_(task_ids)).delete(synchronize_session=False)
        db.query(Task).filter(Task.id.in_(task_ids)).delete(synchronize_session=False)

    plan_ids = [pid for (pid,) in db.query(DevelopmentPlan.id).filter(DevelopmentPlan.user_id == user.id).all()]
    if plan_ids:
        db.query(DevelopmentPlanItem).filter(DevelopmentPlanItem.plan_id.in_(plan_ids)).delete(
            synchronize_session=False
        )
        db.query(DevelopmentPlan).filter(DevelopmentPlan.id.in_(plan_ids)).delete(
            synchronize_session=False
        )
    db.query(DevelopmentPlan).filter(DevelopmentPlan.created_by_id == user.id).update(
        {DevelopmentPlan.created_by_id: None}, synchronize_session=False
    )
    db.query(DevelopmentPlan).filter(DevelopmentPlan.activated_by_id == user.id).update(
        {DevelopmentPlan.activated_by_id: None}, synchronize_session=False
    )
    db.query(DevelopmentPlanItem).filter(DevelopmentPlanItem.mentor_id == user.id).update(
        {DevelopmentPlanItem.mentor_id: None}, synchronize_session=False
    )
    db.query(DevelopmentPlanItem).filter(DevelopmentPlanItem.confirmed_by_id == user.id).update(
        {DevelopmentPlanItem.confirmed_by_id: None}, synchronize_session=False
    )

    db.query(TaskStatusHistory).filter(TaskStatusHistory.changed_by_id == user.id).update(
        {TaskStatusHistory.changed_by_id: None}, synchronize_session=False
    )
    db.query(TaskReview).filter(TaskReview.reviewer_id == user.id).update(
        {TaskReview.reviewer_id: None}, synchronize_session=False
    )
    db.query(User).filter(User.manager_id == user.id).update(
        {User.manager_id: None}, synchronize_session=False
    )
    db.query(Department).filter(Department.manager_id == user.id).update(
        {Department.manager_id: None}, synchronize_session=False
    )
    db.query(EmployeeCriterionRecord).filter(EmployeeCriterionRecord.confirmed_by_id == user.id).update(
        {EmployeeCriterionRecord.confirmed_by_id: None}, synchronize_session=False
    )
    db.query(EmployeeDocument).filter(EmployeeDocument.verified_by_id == user.id).update(
        {EmployeeDocument.verified_by_id: None}, synchronize_session=False
    )
    db.query(EmployeeCriterionRecord).filter(EmployeeCriterionRecord.user_id == user.id).delete(
        synchronize_session=False
    )
    user_doc_ids = [did for (did,) in db.query(EmployeeDocument.id).filter(EmployeeDocument.user_id == user.id).all()]
    if user_doc_ids:
        db.query(EmployeeCriterionRecord).filter(EmployeeCriterionRecord.document_id.in_(user_doc_ids)).update(
            {EmployeeCriterionRecord.document_id: None}, synchronize_session=False
        )
        db.query(EmployeeDocument).filter(EmployeeDocument.id.in_(user_doc_ids)).delete(
            synchronize_session=False
        )
    db.query(HrSignal).filter(HrSignal.assignee_id == user.id).update(
        {HrSignal.assignee_id: None}, synchronize_session=False
    )
    db.query(HrSignalEvent).filter(HrSignalEvent.actor_id == user.id).delete(
        synchronize_session=False
    )

    signal_ids = [sid for (sid,) in db.query(HrSignal.id).filter(HrSignal.user_id == user.id).all()]
    if signal_ids:
        db.query(HrSignalEvent).filter(HrSignalEvent.signal_id.in_(signal_ids)).delete(synchronize_session=False)
        db.query(HrSignal).filter(HrSignal.id.in_(signal_ids)).delete(synchronize_session=False)

    db.query(AuditLog).filter(AuditLog.user_id == user.id).delete(synchronize_session=False)
    db.query(SkillEvidence).filter(SkillEvidence.user_id == user.id).delete(synchronize_session=False)
    db.query(MoodleEnrollment).filter(MoodleEnrollment.user_id == user.id).delete(synchronize_session=False)
    db.query(MoodleActivityCompletion).filter(MoodleActivityCompletion.user_id == user.id).delete(synchronize_session=False)
    db.query(Participant).filter(Participant.user_id == user.id).delete(synchronize_session=False)
    db.query(Reward).filter(Reward.user_id == user.id).delete(synchronize_session=False)
    db.delete(user)


def _commit_or_conflict(db: Session, detail: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail) from exc


@router.delete("/users/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_own_account(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _delete_user_cascade(db, current_user["user"])
    _commit_or_conflict(db, "Не удалось удалить учётную запись из-за связанных данных")


@router.delete("/admin/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user_by_admin(
    user_id: int,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    _delete_user_cascade(db, user)
    _commit_or_conflict(db, "Не удалось удалить пользователя из-за связанных данных")


@router.delete("/task-statuses/{status_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task_status(
    status_id: int,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    status_obj = db.query(TaskStatus).filter(TaskStatus.id == status_id).first()
    if not status_obj:
        raise HTTPException(status_code=404, detail="TaskStatus не найден")

    db.delete(status_obj)
    _commit_or_conflict(db, "Нельзя удалить статус, который используется в задачах")


@router.delete("/tags/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_tag(
    tag_id: int,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    tag = db.query(Tag).filter(Tag.id == tag_id).first()
    if not tag:
        raise HTTPException(status_code=404, detail="Tag не найден")

    db.query(TaskTag).filter(TaskTag.tag_id == tag_id).delete(synchronize_session=False)
    db.query(Skill).filter(Skill.tag_id == tag_id).update({Skill.tag_id: None}, synchronize_session=False)
    db.delete(tag)
    _commit_or_conflict(db, "Нельзя удалить тег из-за связанных записей")


@router.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    task_id: int,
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

    _delete_task_cascade(db, task)
    db.commit()


@router.delete("/manager/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task_by_manager(
    task_id: int,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    """Удаление любой задачи менеджером или администратором."""
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task не найдена")

    _delete_task_cascade(db, task)
    db.commit()


@router.delete("/reward-types/{type_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reward_type(
    type_id: int,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rt = db.query(RewardType).filter(RewardType.id == type_id).first()
    if not rt:
        raise HTTPException(status_code=404, detail="RewardType не найден")

    db.delete(rt)
    _commit_or_conflict(db, "Нельзя удалить тип награды, который используется в наградах")


@router.delete("/rewards/{reward_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reward(
    reward_id: int,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    reward = db.query(Reward).filter(Reward.id == reward_id).first()
    if not reward:
        raise HTTPException(status_code=404, detail="Reward не найден")

    if reward.points_amount and reward.reason and "Выполнена задача" in reward.reason:
        task_id_match = re.search(r"ID:\s*(\d+)", reward.reason)
        if task_id_match:
            task = db.query(Task).filter(Task.id == int(task_id_match.group(1))).first()
            if task and task.competition_id:
                participant = (
                    db.query(Participant)
                    .filter(
                        Participant.competition_id == task.competition_id,
                        Participant.user_id == reward.user_id,
                    )
                    .first()
                )
                if participant:
                    participant.score = max(0, participant.score - reward.points_amount)

    db.delete(reward)
    db.commit()


@router.delete("/competitions/{competition_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_competition(
    competition_id: int,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    competition = db.query(Competition).filter(Competition.id == competition_id).first()
    if not competition:
        raise HTTPException(status_code=404, detail="Соревнование не найдено")

    db.query(Task).filter(Task.competition_id == competition_id).update(
        {Task.competition_id: None}, synchronize_session=False
    )
    db.query(Participant).filter(Participant.competition_id == competition_id).delete(
        synchronize_session=False
    )
    db.delete(competition)
    db.commit()


@router.delete("/participants/{participant_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_participant(
    participant_id: int,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    """Удаляет участника из соревнования по participant_id."""
    participant = db.query(Participant).filter(Participant.id == participant_id).first()
    if not participant:
        raise HTTPException(status_code=404, detail="Участник не найден")

    db.delete(participant)
    db.commit()


@router.delete("/participants/competition/{competition_id}/user/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_participant_by_competition_and_user(
    competition_id: int,
    user_id: int,
    current_user: dict = Depends(require_manager),
    db: Session = Depends(get_db),
):
    """Удаляет участника из соревнования по competition_id и user_id."""
    participant = (
        db.query(Participant)
        .filter(Participant.competition_id == competition_id, Participant.user_id == user_id)
        .first()
    )
    if not participant:
        raise HTTPException(status_code=404, detail="Участник не найден")

    db.delete(participant)
    db.commit()
