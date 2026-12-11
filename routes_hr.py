import csv
from datetime import date, datetime
import io
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from database import Department, HrSignal, HrSignalEvent, Skill, SkillEvidence, SkillRequirement, Task, User
from db import get_db
from dependencies import get_current_user
from hr_analytics import (
    _to_aware_utc,
    _to_naive_utc,
    build_overview,
    cohort_query,
    effective_skill_level,
    matching_skill_requirements,
    resolve_period,
)
from hr_moodle_sync import sync_moodle_analytics

router = APIRouter(prefix="/hr/analytics", tags=["hr-analytics"])

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(value):
    if isinstance(value, str) and value.startswith(_CSV_FORMULA_PREFIXES):
        return "'" + value
    return value


def _csv_row(values) -> list:
    return [_csv_safe(v) for v in values]


def require_hr(current_user: dict = Depends(get_current_user)) -> User:
    user = current_user["user"]
    if user.role not in {"admin", "hr", "manager"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="HR-аналитика доступна только администраторам, HR и руководителям",
        )
    return user


class SignalAction(BaseModel):
    action: Literal["resolve", "reopen", "snooze", "assign", "comment", "hide"]
    comment: str | None = Field(default=None, max_length=2000)
    assignee_id: int | None = None
    snoozed_until: datetime | None = None


def _params(date_from, date_to, timezone_name, department, position, grade, manager_id, grouping):
    return dict(
        date_from=date_from,
        date_to=date_to,
        timezone_name=timezone_name,
        department=department,
        position=position,
        grade=grade,
        manager_id=manager_id,
        grouping=grouping,
    )


@router.get("/overview")
def overview(
    date_from: date | None = None,
    date_to: date | None = None,
    timezone_name: str = Query("Asia/Irkutsk", alias="timezone"),
    department: str | None = None,
    position: str | None = None,
    grade: str | None = None,
    manager_id: int | None = None,
    grouping: Literal["day", "week", "month"] | None = None,
    actor: User = Depends(require_hr),
    db: Session = Depends(get_db),
):
    try:
        return build_overview(
            db, actor, **_params(date_from, date_to, timezone_name, department, position, grade, manager_id, grouping)
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/filters")
def available_filters(actor: User = Depends(require_hr), db: Session = Depends(get_db)):
    period = resolve_period(None, None, "Asia/Irkutsk")
    users = cohort_query(db, actor, {}, period).all()
    if actor.role == "manager":
        managers = [actor]
        dept_names = [
            name for (name,) in db.query(Department.name).filter(Department.manager_id == actor.id).all()
        ]
    else:
        managers = (
            db.query(User)
            .filter(User.role.in_(["manager", "hr", "admin"]), User.is_active.is_(True))
            .order_by(User.last_name)
            .all()
        )
        dept_names = [name for (name,) in db.query(Department.name).all()]
    distinct = lambda values: sorted({value for value in values if value})
    return {
        "departments": distinct([*dept_names, *(user.department for user in users)]),
        "positions": distinct(user.position for user in users),
        "grades": distinct(user.grade for user in users),
        "managers": [{"id": user.id, "name": user.name} for user in managers],
    }


@router.get("/kpis/{metric_name}/details")
def kpi_details(
    metric_name: Literal["active", "tasks", "ontime", "quality", "learning", "attention"],
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    date_from: date | None = None,
    date_to: date | None = None,
    timezone_name: str = Query("Asia/Irkutsk", alias="timezone"),
    department: str | None = None,
    position: str | None = None,
    grade: str | None = None,
    manager_id: int | None = None,
    actor: User = Depends(require_hr),
    db: Session = Depends(get_db),
):
    try:
        payload = build_overview(
            db, actor, **_params(date_from, date_to, timezone_name, department, position, grade, manager_id, None)
        )
        period = resolve_period(date_from, date_to, timezone_name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    users = cohort_query(
        db, actor, {"department": department, "position": position, "grade": grade, "manager_id": manager_id}, period
    ).all()
    user_ids = [user.id for user in users]
    items = []
    if metric_name in {"tasks", "ontime"}:
        if user_ids:
            query = (
                db.query(Task)
                .options(joinedload(Task.status))
                .filter(
                    Task.user_id.in_(user_ids),
                    Task.is_archived.is_(False),
                    Task.due_date >= period.start,
                    Task.due_date < period.end,
                )
                .order_by(Task.due_date)
            )
            total = query.count()
            for task in query.offset((page - 1) * page_size).limit(page_size).all():
                items.append({
                    "id": task.id,
                    "type": "task",
                    "title": task.title,
                    "user_id": task.user_id,
                    "due_date": task.due_date.isoformat() if task.due_date else None,
                    "completed_at": task.completed_at.isoformat() if task.completed_at else None,
                    "status": task.status.code if task.status else None,
                })
        else:
            total = 0
    else:
        total = len(users)
        for user in users[(page - 1) * page_size : page * page_size]:
            items.append({
                "id": user.id,
                "type": "employee",
                "name": user.name,
                "department": user.department,
                "position": user.position,
                "grade": user.grade,
            })
    return {
        "metric": metric_name,
        "formula_version": payload["meta"]["formula_version"],
        "period": payload["meta"]["period"],
        "kpi": payload["kpis"][metric_name],
        "page": page,
        "page_size": page_size,
        "total": total,
        "items": items,
    }


@router.get("/skills/{skill_id}")
def skill_details(
    skill_id: int,
    date_from: date | None = None,
    date_to: date | None = None,
    timezone_name: str = Query("Asia/Irkutsk", alias="timezone"),
    department: str | None = None,
    position: str | None = None,
    grade: str | None = None,
    manager_id: int | None = None,
    actor: User = Depends(require_hr),
    db: Session = Depends(get_db),
):
    skill = db.query(Skill).filter(Skill.id == skill_id).first()
    if not skill:
        raise HTTPException(status_code=404, detail="Навык не найден")
    try:
        period = resolve_period(date_from, date_to, timezone_name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    users = cohort_query(
        db, actor, {"department": department, "position": position, "grade": grade, "manager_id": manager_id}, period
    ).all()
    ids = [user.id for user in users]
    requirements = db.query(SkillRequirement).filter(SkillRequirement.skill_id == skill_id).all()
    evidence = (
        db.query(SkillEvidence)
        .filter(
            SkillEvidence.skill_id == skill_id,
            SkillEvidence.user_id.in_(ids),
            SkillEvidence.confirmed_at < _to_aware_utc(period.end),
        )
        .all()
        if ids
        else []
    )
    evidence_by_user: dict[int, list[SkillEvidence]] = {}
    for item in evidence:
        evidence_by_user.setdefault(item.user_id, []).append(item)

    items = []
    for user in users:
        matching = matching_skill_requirements(requirements, user, period, skill_id=skill_id)
        if not matching:
            continue
        target = max(r.required_level for r in matching)
        user_evidence = evidence_by_user.get(user.id, [])
        level = max((effective_skill_level(item, period.end) for item in user_evidence), default=0)
        is_developing = level < target and any(
            period.start <= _to_naive_utc(item.confirmed_at) < period.end for item in user_evidence
        )
        items.append({
            "id": user.id,
            "type": "employee",
            "name": user.name,
            "department": user.department,
            "position": user.position,
            "required_level": target,
            "current_level": level,
            "status": "reached" if level >= target else "developing" if is_developing else "gap",
            "evidence": [
                {
                    "source_type": item.source_type,
                    "source_id": item.source_id,
                    "level": item.level,
                    "score": item.score,
                    "confirmed_at": item.confirmed_at.isoformat(),
                }
                for item in user_evidence
            ],
        })
    return {
        "id": skill.id,
        "name": skill.name,
        "period": {"start": period.start.isoformat(), "end": period.end.isoformat()},
        "employees": items,
    }


@router.patch("/signals/{signal_id}")
def update_signal(
    signal_id: str,
    body: SignalAction,
    actor: User = Depends(require_hr),
    db: Session = Depends(get_db),
):
    signal = db.query(HrSignal).filter(HrSignal.id == signal_id).first()
    if not signal:
        raise HTTPException(status_code=404, detail="Сигнал не найден")
    if actor.role == "manager":
        managed_dept_ids = [
            did for (did,) in db.query(Department.id).filter(Department.manager_id == actor.id).all()
        ]
        target_user = db.query(User).filter(User.id == signal.user_id).first() if signal.user_id else None
        in_scope = bool(
            target_user
            and (
                target_user.manager_id == actor.id
                or (managed_dept_ids and target_user.department_id in managed_dept_ids)
            )
        )
        if not in_scope:
            raise HTTPException(status_code=403, detail="Сигнал недоступен")

    previous = signal.status
    if body.action == "resolve":
        signal.status = "resolved"
    elif body.action == "reopen":
        signal.status = "open"
        signal.snoozed_until = None
        signal.hidden_reason = None
    elif body.action == "snooze":
        if not body.snoozed_until:
            raise HTTPException(status_code=422, detail="Укажите дату отложения")
        signal.status = "snoozed"
        signal.snoozed_until = body.snoozed_until
    elif body.action == "assign":
        if body.assignee_id is None:
            raise HTTPException(status_code=422, detail="Укажите ответственного")
        if not db.query(User).filter(User.id == body.assignee_id, User.role.in_(["admin", "hr", "manager"])).first():
            raise HTTPException(status_code=422, detail="Ответственный не найден")
        signal.assignee_id = body.assignee_id
        signal.status = "in_progress"
    elif body.action == "hide":
        signal.status = "hidden"
        signal.hidden_reason = body.comment

    db.add(
        HrSignalEvent(
            signal_id=signal.id,
            actor_id=actor.id,
            action=body.action,
            previous_status=previous,
            new_status=signal.status,
            comment=body.comment,
        )
    )
    db.commit()
    db.refresh(signal)
    return {
        "id": signal.id,
        "status": signal.status,
        "assignee_id": signal.assignee_id,
        "snoozed_until": signal.snoozed_until,
    }


@router.post("/moodle/sync")
def synchronize_moodle(actor: User = Depends(require_hr), db: Session = Depends(get_db)):
    if actor.role not in {"admin", "hr"}:
        raise HTTPException(status_code=403, detail="Ручная синхронизация Moodle доступна администратору и HR")
    return sync_moodle_analytics(db)


@router.get("/export")
def export_csv(
    date_from: date | None = None,
    date_to: date | None = None,
    timezone_name: str = Query("Asia/Irkutsk", alias="timezone"),
    department: str | None = None,
    position: str | None = None,
    grade: str | None = None,
    manager_id: int | None = None,
    actor: User = Depends(require_hr),
    db: Session = Depends(get_db),
):
    try:
        payload = build_overview(
            db, actor, **_params(date_from, date_to, timezone_name, department, position, grade, manager_id, None)
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    output = io.StringIO()
    writer = csv.writer(output, delimiter=";")
    writer.writerow(_csv_row(["HR-аналитика", "Сформировано", payload["meta"]["calculated_at"]]))
    writer.writerow(_csv_row(["Фильтры", json.dumps(payload["meta"]["filters"], ensure_ascii=False)]))
    writer.writerow([])
    writer.writerow(["Показатель", "Значение", "Числитель", "Знаменатель", "Предыдущий период", "Статус", "Версия формулы"])
    for name, value in payload["kpis"].items():
        writer.writerow(_csv_row([
            name,
            value["value"],
            value["numerator"],
            value["denominator"],
            value["previous_value"],
            value["data_status"],
            value["formula_version"],
        ]))
    writer.writerow([])
    writer.writerow(["Навык", "Целевой уровень", "Требуется", "Достигли", "Развивают", "Дефицит", "Покрытие"])
    for row in payload["skills"]:
        writer.writerow(_csv_row([
            row["name"],
            row["required_level"],
            row["required_count"],
            row["reached"],
            row["developing"],
            row["gap"],
            row["coverage"],
        ]))
    writer.writerow([])
    writer.writerow(["Сигнал", "Сотрудник", "Срочность", "Причина", "Статус"])
    for row in payload["signals"]:
        writer.writerow(_csv_row([row["title"], row["name"], row["urgency"], row["explanation"], row["status"]]))
    return Response(
        content="\ufeff" + output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="hr-analytics-{date.today().isoformat()}.csv"'},
    )
