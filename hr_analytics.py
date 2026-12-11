"""Server-side HR analytics over the platform's real persisted facts."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from database import (
    Department,
    HrSignal,
    MoodleEnrollment,
    MoodleSyncState,
    Skill,
    SkillEvidence,
    SkillRequirement,
    Task,
    TaskReview,
    User,
)
from moodle_activity import MoodleActivityCompletion

FORMULA_VERSION = "2026.09.1"
NO_ACTIVITY_WARNING_DAYS = 14
NO_ACTIVITY_CRITICAL_DAYS = 30
NO_COURSE_PROGRESS_DAYS = 14
FAILED_TEST_ATTEMPTS_THRESHOLD = 3
SKILL_STALE_DAYS = 365
MOODLE_STALE_HOURS = 24


def _to_naive_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _to_aware_utc(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc)
    return dt.replace(tzinfo=timezone.utc)


def _with_previous(current: dict[str, Any], previous_value: float | None) -> dict[str, Any]:
    val = current.get("value")
    absolute_change = round(val - previous_value, 1) if val is not None and previous_value is not None else None
    percent_change = round(100 * absolute_change / previous_value, 1) if absolute_change is not None and previous_value else None
    current.update(
        previous_value=previous_value,
        absolute_change=absolute_change,
        percent_change=percent_change,
    )
    return current


@dataclass(frozen=True)
class Period:
    start: datetime
    end: datetime
    previous_start: datetime
    previous_end: datetime
    timezone_name: str


def resolve_period(date_from: date | None, date_to: date | None, timezone_name: str) -> Period:
    try:
        zone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError("Неизвестный часовой пояс") from exc
    today = datetime.now(zone).date()
    end_day = date_to or today
    start_day = date_from or (end_day - timedelta(days=29))
    if start_day > end_day:
        raise ValueError("Начало периода не может быть позже окончания")
    if (end_day - start_day).days > 730:
        raise ValueError("Период не может превышать 731 день")
    local_start = datetime.combine(start_day, time.min, zone)
    local_end = datetime.combine(end_day + timedelta(days=1), time.min, zone)
    duration = local_end - local_start
    previous_end = local_start
    previous_start = previous_end - duration
    return Period(
        _to_naive_utc(local_start),
        _to_naive_utc(local_end),
        _to_naive_utc(previous_start),
        _to_naive_utc(previous_end),
        timezone_name,
    )


def percent(numerator: float | int, denominator: float | int) -> float | None:
    return round(100.0 * numerator / denominator, 1) if denominator else None


def metric(
    numerator: float | int | None,
    denominator: float | int | None,
    *,
    unit: str = "%",
    previous: float | None = None,
    reason: str | None = None,
    extras: dict[str, Any] | None = None,
    partial: bool = False,
) -> dict[str, Any]:
    value = percent(numerator, denominator) if numerator is not None and denominator is not None else None
    status = "partial" if partial and value is not None else "sufficient" if value is not None else "insufficient"
    absolute_change = round(value - previous, 1) if value is not None and previous is not None else None
    relative_change = round(100 * absolute_change / previous, 1) if absolute_change is not None and previous else None
    return {
        "value": value,
        "numerator": numerator,
        "denominator": denominator,
        "unit": unit,
        "previous_value": previous,
        "absolute_change": absolute_change,
        "percent_change": relative_change,
        "data_status": status,
        "insufficient_reason": reason if value is None else None,
        "formula_version": FORMULA_VERSION,
        **(extras or {}),
    }


def value_metric(
    value: float | int | None,
    *,
    unit: str,
    previous: float | None = None,
    numerator: float | int | None = None,
    denominator: float | int | None = None,
    reason: str | None = None,
    extras: dict[str, Any] | None = None,
    partial: bool = False,
) -> dict[str, Any]:
    status = "partial" if partial and value is not None else "sufficient" if value is not None else "insufficient"
    absolute_change = round(value - previous, 1) if value is not None and previous is not None else None
    relative_change = round(100 * absolute_change / previous, 1) if absolute_change is not None and previous else None
    return {
        "value": round(value, 1) if isinstance(value, float) else value,
        "numerator": numerator,
        "denominator": denominator,
        "unit": unit,
        "previous_value": previous,
        "absolute_change": absolute_change,
        "percent_change": relative_change,
        "data_status": status,
        "insufficient_reason": reason if value is None else None,
        "formula_version": FORMULA_VERSION,
        **(extras or {}),
    }


def cohort_query(db: Session, actor: User, filters: dict[str, Any], period: Period):
    start_aware = _to_aware_utc(period.start)
    end_aware = _to_aware_utc(period.end)
    query = db.query(User).filter(User.role == "user", User.is_active.is_(True))
    query = query.filter(or_(User.employment_started_at.is_(None), User.employment_started_at < end_aware))
    query = query.filter(or_(User.employment_ended_at.is_(None), User.employment_ended_at >= start_aware))
    query = query.filter(or_(User.absence_until.is_(None), User.absence_until < start_aware))
    if actor.role == "manager":
        managed_dept_ids = [
            did for (did,) in db.query(Department.id).filter(Department.manager_id == actor.id).all()
        ]
        if managed_dept_ids:
            query = query.filter(
                or_(User.manager_id == actor.id, User.department_id.in_(managed_dept_ids))
            )
        else:
            query = query.filter(User.manager_id == actor.id)
    if filters.get("department"):
        query = query.filter(User.department == filters["department"])
    if filters.get("position"):
        query = query.filter(User.position == filters["position"])
    if filters.get("grade"):
        query = query.filter(User.grade == filters["grade"])
    if filters.get("manager_id"):
        query = query.filter(User.manager_id == filters["manager_id"])
    return query.order_by(User.last_name, User.first_name)


def _tasks(db: Session, user_ids: list[int], start: datetime, end: datetime) -> list[Task]:
    if not user_ids:
        return []
    return (
        db.query(Task)
        .options(joinedload(Task.status), joinedload(Task.tags))
        .filter(
            Task.user_id.in_(user_ids),
            Task.is_archived.is_(False),
            Task.due_date.isnot(None),
            Task.due_date >= start,
            Task.due_date < end,
        )
        .all()
    )


def _active_user_ids(db: Session, user_ids: list[int], start: datetime, end: datetime) -> set[int]:
    if not user_ids:
        return set()

    completed_tasks = (
        db.query(Task.user_id)
        .filter(
            Task.user_id.in_(user_ids),
            Task.is_archived.is_(False),
            Task.completed_at >= start,
            Task.completed_at < end,
        )
        .distinct()
    )
    completed_activities = (
        db.query(MoodleActivityCompletion.user_id)
        .filter(
            MoodleActivityCompletion.user_id.in_(user_ids),
            MoodleActivityCompletion.completed_at >= _to_aware_utc(start),
            MoodleActivityCompletion.completed_at < _to_aware_utc(end),
        )
        .distinct()
    )
    return {user_id for (user_id,) in completed_tasks} | {
        user_id for (user_id,) in completed_activities
    }


def _task_kpis(tasks: list[Task]) -> tuple[dict[str, Any], dict[str, Any]]:
    now = datetime.utcnow()
    eligible = [task for task in tasks if getattr(task.status, "code", "") not in {"cancelled", "canceled"}]
    completed = [task for task in eligible if getattr(task.status, "code", "") == "done" and task.completed_at]
    completion = metric(
        len(completed),
        len(eligible),
        reason="Нет назначенных задач со сроком в выбранном периоде",
        extras={
            "assigned": len(eligible),
            "started": sum(getattr(task.status, "code", "") in {"in_progress", "hold done", "done"} for task in eligible),
            "completed": len(completed),
            "overdue": sum(getattr(task.status, "code", "") == "wasted" for task in eligible),
            "cancelled": len(tasks) - len(eligible),
        },
    )
    completed_with_due = [task for task in completed if task.due_date]
    on_time = [task for task in completed_with_due if _to_naive_utc(task.completed_at) <= _to_naive_utc(task.due_date)]
    late_days = [
        (_to_naive_utc(task.completed_at) - _to_naive_utc(task.due_date)).total_seconds() / 86400
        for task in completed_with_due
        if _to_naive_utc(task.completed_at) > _to_naive_utc(task.due_date)
    ]
    timeliness = metric(
        len(on_time),
        len(completed_with_due),
        reason="Нет завершённых задач со сроком",
        extras={
            "overdue_open": sum(
                _to_naive_utc(task.due_date) < now
                and getattr(task.status, "code", "") not in {"done", "cancelled", "canceled"}
                for task in eligible
            ),
            "completed_late": len(late_days),
            "median_overdue_days": round(median(late_days), 1) if late_days else 0,
        },
    )
    return completion, timeliness


def _quality_from_reviews(reviews: list[TaskReview]) -> dict[str, Any]:
    first_pass = sum(review.accepted and not review.returned_for_revision for review in reviews)
    grades = [review.grade for review in reviews if review.grade is not None]
    return metric(
        first_pass if reviews else None,
        len(reviews) if reviews else None,
        reason="В системе нет проверок задач за выбранный период",
        extras={
            "average_grade": round(sum(grades) / len(grades), 2) if grades else None,
            "graded_count": len(grades),
            "reviewed_count": len(reviews),
        },
    )


def _quality(db: Session, user_ids: list[int], start: datetime, end: datetime) -> dict[str, Any]:
    reviews = (
        db.query(TaskReview)
        .join(Task, Task.id == TaskReview.task_id)
        .filter(
            Task.user_id.in_(user_ids),
            TaskReview.reviewed_at >= _to_aware_utc(start),
            TaskReview.reviewed_at < _to_aware_utc(end),
        )
        .all()
        if user_ids
        else []
    )
    return _quality_from_reviews(reviews)


def _learning_from_rows(rows: list[MoodleEnrollment], sync: MoodleSyncState | None) -> dict[str, Any]:
    now = datetime.utcnow()
    known = [row for row in rows if row.progress is not None]
    avg = round(sum(row.progress for row in known) / len(known), 1) if known else None
    completed = [row for row in rows if row.completed_at or row.status == "completed"]
    due_completed = [row for row in completed if row.due_at and row.completed_at]
    last_sync_naive = _to_naive_utc(sync.last_success_at) if sync and sync.last_success_at else None
    stale = not last_sync_naive or (now - last_sync_naive) > timedelta(hours=MOODLE_STALE_HOURS)
    return value_metric(
        avg,
        unit="%",
        numerator=sum(row.progress for row in known) if known else None,
        denominator=len(known) if known else None,
        reason="Нет синхронизированных назначений Moodle",
        partial=bool(rows) and len(known) != len(rows),
        extras={
            "assigned": len(rows),
            "not_started": sum(row.status == "not_started" for row in rows),
            "started": sum(row.status in {"started", "in_progress"} for row in rows),
            "completed": len(completed),
            "on_time_completion_percent": percent(
                sum(_to_naive_utc(row.completed_at) <= _to_naive_utc(row.due_at) for row in due_completed),
                len(due_completed),
            ),
            "overdue_mandatory": sum(
                bool(
                    row.mandatory
                    and row.due_at
                    and _to_naive_utc(row.due_at) < now
                    and not row.completed_at
                    and row.status != "completed"
                )
                for row in rows
            ),
            "missing_current_data": len(rows) - len(known),
            "source_stale": stale,
            "last_sync_at": sync.last_success_at.isoformat() if sync and sync.last_success_at else None,
        },
    )


def _learning(
    db: Session,
    user_ids: list[int],
    start: datetime,
    end: datetime,
    sync: MoodleSyncState | None = None,
) -> dict[str, Any]:
    rows = (
        db.query(MoodleEnrollment)
        .filter(
            MoodleEnrollment.user_id.in_(user_ids),
            or_(MoodleEnrollment.enrolled_at.is_(None), MoodleEnrollment.enrolled_at < _to_aware_utc(end)),
            or_(MoodleEnrollment.due_at.is_(None), MoodleEnrollment.due_at >= _to_aware_utc(start)),
        )
        .all()
        if user_ids
        else []
    )
    if sync is None:
        sync = db.query(MoodleSyncState).filter(MoodleSyncState.id == 1).first()
    return _learning_from_rows(rows, sync)


def effective_skill_level(evidence: SkillEvidence, at: datetime) -> int:
    confirmed = _to_naive_utc(evidence.confirmed_at)
    age_days = max(0, (at - confirmed).days) if confirmed else 0
    return max(0, evidence.level - age_days // SKILL_STALE_DAYS)


def matching_skill_requirements(
    requirements: list[SkillRequirement],
    user: User,
    period: Period,
    *,
    skill_id: int | None = None,
) -> list[SkillRequirement]:
    matched = []
    for r in requirements:
        if skill_id is not None and r.skill_id != skill_id:
            continue
        if r.department is not None and r.department != user.department:
            continue
        if r.position is not None and r.position != user.position:
            continue
        if r.grade is not None and r.grade != user.grade:
            continue
        valid_from = _to_naive_utc(r.valid_from)
        valid_to = _to_naive_utc(r.valid_to)
        if valid_from and valid_from >= period.end:
            continue
        if valid_to is not None and valid_to < period.start:
            continue
        matched.append(r)
    return matched


def _skill_matrix(db: Session, users: list[User], period: Period) -> list[dict[str, Any]]:
    if not users:
        return []
    requirements = db.query(SkillRequirement).all()
    skills = {skill.id: skill for skill in db.query(Skill).filter(Skill.is_key.is_(True)).all()}
    evidence = (
        db.query(SkillEvidence)
        .filter(
            SkillEvidence.user_id.in_([u.id for u in users]),
            SkillEvidence.confirmed_at < _to_aware_utc(period.end),
        )
        .all()
    )
    by_user_skill: dict[tuple[int, int], list[SkillEvidence]] = defaultdict(list)
    for item in evidence:
        by_user_skill[(item.user_id, item.skill_id)].append(item)

    result = []
    for skill_id, skill in skills.items():
        targets: list[tuple[User, int]] = []
        for user in users:
            matching = matching_skill_requirements(requirements, user, period, skill_id=skill_id)
            if matching:
                targets.append((user, max(r.required_level for r in matching)))
        if not targets:
            result.append({
                "id": skill.id,
                "name": skill.name,
                "required_level": None,
                "required_count": 0,
                "reached": 0,
                "developing": 0,
                "gap": 0,
                "coverage": None,
                "previous_coverage": None,
                "coverage_change": None,
                "data_status": "insufficient",
                "insufficient_reason": "Целевой уровень не задан",
            })
            continue

        reached = developing = previous_reached = 0
        for user, target in targets:
            items = by_user_skill.get((user.id, skill_id), [])
            current = max((effective_skill_level(item, period.end) for item in items), default=0)
            previous = max(
                (
                    effective_skill_level(item, period.previous_end)
                    for item in items
                    if _to_naive_utc(item.confirmed_at) < period.previous_end
                ),
                default=0,
            )
            reached += current >= target
            previous_reached += previous >= target
            developing += current < target and any(
                period.start <= _to_naive_utc(item.confirmed_at) < period.end for item in items
            )

        coverage = percent(reached, len(targets))
        previous_coverage = percent(previous_reached, len(targets))
        result.append({
            "id": skill.id,
            "name": skill.name,
            "required_level": max(t for _, t in targets),
            "required_count": len(targets),
            "reached": reached,
            "developing": developing,
            "gap": len(targets) - reached,
            "coverage": coverage,
            "previous_coverage": previous_coverage,
            "coverage_change": round(coverage - previous_coverage, 1)
            if coverage is not None and previous_coverage is not None
            else None,
            "data_status": "sufficient",
            "insufficient_reason": None,
        })
    return sorted(
        result,
        key=lambda row: (row["coverage"] is None, row["coverage"] if row["coverage"] is not None else 101, row["name"]),
    )


def _last_activity(db: Session, user_ids: list[int]) -> dict[int, datetime]:
    result: dict[int, datetime] = {}
    if not user_ids:
        return result
    for task in db.query(Task).filter(Task.user_id.in_(user_ids)).all():
        values = [_to_naive_utc(v) for v in (task.started_at, task.completed_at) if v]
        if values:
            result[task.user_id] = max([result.get(task.user_id, datetime.min), *values])
    for row in db.query(MoodleEnrollment).filter(MoodleEnrollment.user_id.in_(user_ids)).all():
        values = [_to_naive_utc(v) for v in (row.started_at, row.last_activity_at, row.completed_at) if v]
        if values:
            result[row.user_id] = max([result.get(row.user_id, datetime.min), *values])
    return result


def refresh_signals(db: Session, users: list[User], period: Period) -> list[HrSignal]:
    del period
    if not users:
        return []

    now = datetime.utcnow()
    now_aware = _to_aware_utc(now)
    ids = [user.id for user in users]
    departments = list({u.department for u in users if u.department})
    last = _last_activity(db, ids)
    desired: dict[str, dict[str, Any]] = {}

    for user in users:
        baseline = last.get(user.id) or _to_naive_utc(user.employment_started_at) or _to_naive_utc(user.created_at) or now
        days = (now - baseline).days
        if days > NO_ACTIVITY_WARNING_DAYS:
            level = "critical" if days > NO_ACTIVITY_CRITICAL_DAYS else "medium"
            desired[f"no-activity:{user.id}"] = {
                "user_id": user.id,
                "signal_type": "no_activity",
                "urgency": level,
                "title": f"Нет значимой активности более {NO_ACTIVITY_CRITICAL_DAYS if level == 'critical' else NO_ACTIVITY_WARNING_DAYS} дней",
                "explanation": f"Последнее значимое действие зафиксировано {baseline:%d.%m.%Y}, {days} дней назад",
                "trigger_values": {"days": days, "last_activity_at": baseline.isoformat()},
                "occurred_at": baseline + timedelta(days=NO_ACTIVITY_WARNING_DAYS),
                "recommended_action": "Проверить рабочую нагрузку и доступ к назначенным материалам",
            }

    overdue = (
        db.query(Task)
        .options(joinedload(Task.status))
        .filter(Task.user_id.in_(ids), Task.is_archived.is_(False), Task.due_date < now)
        .all()
    )
    grouped: dict[int, list[Task]] = defaultdict(list)
    for task in overdue:
        if getattr(task.status, "code", "") not in {"done", "cancelled", "canceled"}:
            grouped[task.user_id].append(task)
    for user_id, tasks in grouped.items():
        oldest = min(tasks, key=lambda task: _to_naive_utc(task.due_date))
        oldest_due = _to_naive_utc(oldest.due_date)
        desired[f"overdue-tasks:{user_id}"] = {
            "user_id": user_id,
            "signal_type": "overdue_tasks",
            "urgency": "high",
            "title": "Есть просроченные задачи",
            "explanation": f"Просрочено задач: {len(tasks)}; самая ранняя просрочена на {(now - oldest_due).days} дн.",
            "trigger_values": {"count": len(tasks), "oldest_task_id": oldest.id, "days": (now - oldest_due).days},
            "occurred_at": oldest_due,
            "recommended_action": "Проверить рабочую нагрузку",
        }

    enrollments = db.query(MoodleEnrollment).filter(MoodleEnrollment.user_id.in_(ids)).all()
    for row in enrollments:
        due_naive = _to_naive_utc(row.due_at)
        if row.mandatory and due_naive and due_naive < now and not row.completed_at and row.status != "completed":
            desired[f"course-overdue:{row.id}"] = {
                "user_id": row.user_id,
                "signal_type": "course_overdue",
                "urgency": "high",
                "title": "Просрочен обязательный курс",
                "explanation": f"Срок обязательного курса истёк {(now - due_naive).days} дн. назад; прогресс {row.progress if row.progress is not None else 'не синхронизирован'}",
                "trigger_values": {"enrollment_id": row.id, "course_id": row.course_id, "progress": row.progress},
                "occurred_at": row.due_at,
                "recommended_action": "Напомнить о курсе",
            }
        last_act_naive = _to_naive_utc(row.last_activity_at)
        if row.status in {"started", "in_progress"} and last_act_naive and (now - last_act_naive).days > NO_COURSE_PROGRESS_DAYS:
            desired[f"course-stalled:{row.id}"] = {
                "user_id": row.user_id,
                "signal_type": "course_stalled",
                "urgency": "medium",
                "title": "Нет прогресса по активному курсу",
                "explanation": f"Последняя учебная активность была {(now - last_act_naive).days} дн. назад",
                "trigger_values": {"enrollment_id": row.id, "days": (now - last_act_naive).days},
                "occurred_at": row.last_activity_at + timedelta(days=NO_COURSE_PROGRESS_DAYS),
                "recommended_action": "Проверить доступ к курсу",
            }
        if row.failed_attempts >= FAILED_TEST_ATTEMPTS_THRESHOLD:
            desired[f"failed-tests:{row.id}"] = {
                "user_id": row.user_id,
                "signal_type": "failed_tests",
                "urgency": "medium",
                "title": "Несколько неудачных попыток теста",
                "explanation": f"Неудачных попыток: {row.failed_attempts}",
                "trigger_values": {"enrollment_id": row.id, "failed_attempts": row.failed_attempts},
                "occurred_at": row.last_activity_at or row.synced_at,
                "recommended_action": "Назначить наставника",
            }

    scope_filter = (
        or_(HrSignal.user_id.in_(ids), HrSignal.team_department.in_(departments))
        if departments
        else HrSignal.user_id.in_(ids)
    )
    existing = {signal.id: signal for signal in db.query(HrSignal).filter(scope_filter).all()}

    for signal_id, data in desired.items():
        signal = existing.get(signal_id)
        if signal is None:
            try:
                with db.begin_nested():
                    db.add(HrSignal(id=signal_id, status="open", **data))
                    db.flush()
            except IntegrityError:
                existing_row = db.query(HrSignal).filter(HrSignal.id == signal_id).first()
                if existing_row and existing_row.status not in {"resolved", "hidden"}:
                    for key, value in data.items():
                        setattr(existing_row, key, value)
        elif signal.status not in {"resolved", "hidden"}:
            for key, value in data.items():
                setattr(signal, key, value)

    for signal_id, signal in existing.items():
        if signal.user_id in ids and signal.status == "open" and signal_id not in desired:
            signal.status = "resolved"

    db.commit()

    return (
        db.query(HrSignal)
        .filter(
            scope_filter,
            HrSignal.status.in_(["open", "in_progress", "snoozed"]),
            or_(HrSignal.snoozed_until.is_(None), HrSignal.snoozed_until <= now_aware),
        )
        .order_by(HrSignal.occurred_at)
        .all()
    )


def _serialize_signal(signal: HrSignal, users: dict[int, User]) -> dict[str, Any]:
    user = users.get(signal.user_id)
    return {
        "id": signal.id,
        "subject_type": "employee" if signal.user_id else "team",
        "user_id": signal.user_id,
        "name": user.name if user else signal.team_department,
        "department": user.department if user else signal.team_department,
        "type": signal.signal_type,
        "urgency": signal.urgency,
        "title": signal.title,
        "explanation": signal.explanation,
        "trigger_values": signal.trigger_values,
        "occurred_at": signal.occurred_at.isoformat(),
        "recommended_action": signal.recommended_action,
        "status": signal.status,
        "assignee_id": signal.assignee_id,
    }


def _series(
    db: Session,
    users: list[User],
    period: Period,
    grouping: str,
    *,
    period_tasks: list[Task] | None = None,
    sync: MoodleSyncState | None = None,
) -> list[dict[str, Any]]:
    step = timedelta(days=1 if grouping == "day" else 7 if grouping == "week" else 30)
    user_ids = [u.id for u in users]
    start_aware = _to_aware_utc(period.start)
    end_aware = _to_aware_utc(period.end)

    tasks_all = period_tasks if period_tasks is not None else _tasks(db, user_ids, period.start, period.end)
    if user_ids:
        completed_task_rows = (
            db.query(Task.user_id, Task.completed_at)
            .filter(
                Task.user_id.in_(user_ids),
                Task.is_archived.is_(False),
                Task.completed_at >= period.start,
                Task.completed_at < period.end,
            )
            .all()
        )
        activity_rows = (
            db.query(MoodleActivityCompletion.user_id, MoodleActivityCompletion.completed_at)
            .filter(
                MoodleActivityCompletion.user_id.in_(user_ids),
                MoodleActivityCompletion.completed_at >= start_aware,
                MoodleActivityCompletion.completed_at < end_aware,
            )
            .all()
        )
        review_rows = (
            db.query(TaskReview)
            .join(Task, Task.id == TaskReview.task_id)
            .filter(
                Task.user_id.in_(user_ids),
                TaskReview.reviewed_at >= start_aware,
                TaskReview.reviewed_at < end_aware,
            )
            .all()
        )
        enrollment_rows = (
            db.query(MoodleEnrollment)
            .filter(
                MoodleEnrollment.user_id.in_(user_ids),
                or_(MoodleEnrollment.enrolled_at.is_(None), MoodleEnrollment.enrolled_at < end_aware),
                or_(MoodleEnrollment.due_at.is_(None), MoodleEnrollment.due_at >= start_aware),
            )
            .all()
        )
        evidence_dates = [
            _to_naive_utc(ts)
            for (ts,) in db.query(SkillEvidence.confirmed_at)
            .filter(
                SkillEvidence.user_id.in_(user_ids),
                SkillEvidence.confirmed_at >= start_aware,
                SkillEvidence.confirmed_at < end_aware,
            )
            .all()
            if ts is not None
        ]
    else:
        completed_task_rows = []
        activity_rows = []
        review_rows = []
        enrollment_rows = []
        evidence_dates = []

    if sync is None:
        sync = db.query(MoodleSyncState).filter(MoodleSyncState.id == 1).first()

    cursor = period.start
    result = []
    while cursor < period.end:
        bucket_end = min(cursor + step, period.end)
        bucket_tasks = [t for t in tasks_all if cursor <= _to_naive_utc(t.due_date) < bucket_end]
        completion, timeliness = _task_kpis(bucket_tasks)
        active = {
            uid for uid, ts in completed_task_rows if ts and cursor <= _to_naive_utc(ts) < bucket_end
        } | {
            uid for uid, ts in activity_rows if ts and cursor <= _to_naive_utc(ts) < bucket_end
        }
        bucket_reviews = [r for r in review_rows if r.reviewed_at and cursor <= _to_naive_utc(r.reviewed_at) < bucket_end]
        quality = _quality_from_reviews(bucket_reviews)
        bucket_enrollments = [
            row
            for row in enrollment_rows
            if (row.enrolled_at is None or _to_naive_utc(row.enrolled_at) < bucket_end)
            and (row.due_at is None or _to_naive_utc(row.due_at) >= cursor)
        ]
        learning = _learning_from_rows(bucket_enrollments, sync)
        evidence_count = sum(cursor <= ts < bucket_end for ts in evidence_dates)
        result.append({
            "start": cursor.isoformat(),
            "end": bucket_end.isoformat(),
            "label": cursor.date().isoformat(),
            "active": {
                "value": percent(len(active), len(users)),
                "numerator": len(active),
                "denominator": len(users),
                "data_status": "sufficient" if users else "insufficient",
            },
            "tasks": {key: completion[key] for key in ("value", "numerator", "denominator", "data_status")},
            "ontime": {key: timeliness[key] for key in ("value", "numerator", "denominator", "data_status")},
            "quality": {key: quality[key] for key in ("value", "numerator", "denominator", "data_status")},
            "learning": {key: learning[key] for key in ("value", "numerator", "denominator", "data_status")},
            "skills": {
                "value": percent(evidence_count, len(users)),
                "numerator": evidence_count,
                "denominator": len(users),
                "data_status": "sufficient" if users else "insufficient",
            },
        })
        cursor = bucket_end
    return result


def build_overview(
    db: Session,
    actor: User,
    *,
    date_from: date | None,
    date_to: date | None,
    timezone_name: str,
    department: str | None,
    position: str | None,
    grade: str | None,
    manager_id: int | None,
    grouping: str | None,
) -> dict[str, Any]:
    period = resolve_period(date_from, date_to, timezone_name)
    try:
        local_zone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        local_zone = timezone.utc
    local_start_date = period.start.replace(tzinfo=timezone.utc).astimezone(local_zone).date()
    local_end_date = (period.end.replace(tzinfo=timezone.utc).astimezone(local_zone) - timedelta(microseconds=1)).date()
    filters = {"department": department, "position": position, "grade": grade, "manager_id": manager_id}
    users = cohort_query(db, actor, filters, period).all()
    user_ids = [u.id for u in users]

    current_tasks = _tasks(db, user_ids, period.start, period.end)
    previous_tasks = _tasks(db, user_ids, period.previous_start, period.previous_end)
    completion, timeliness = _task_kpis(current_tasks)
    prev_completion, prev_timeliness = _task_kpis(previous_tasks)
    _with_previous(completion, prev_completion["value"])
    _with_previous(timeliness, prev_timeliness["value"])

    active = _active_user_ids(db, user_ids, period.start, period.end)
    prev_active = _active_user_ids(db, user_ids, period.previous_start, period.previous_end)
    active_metric = metric(
        len(active),
        len(users),
        previous=percent(len(prev_active), len(users)),
        reason="В выбранной группе нет действующих сотрудников",
    )

    quality = _quality(db, user_ids, period.start, period.end)
    prev_quality = _quality(db, user_ids, period.previous_start, period.previous_end)
    _with_previous(quality, prev_quality["value"])

    sync = db.query(MoodleSyncState).filter(MoodleSyncState.id == 1).first()
    learning = _learning(db, user_ids, period.start, period.end, sync=sync)
    signals = refresh_signals(db, users, period)
    unique_attention = len({signal.user_id for signal in signals if signal.user_id})
    attention = value_metric(
        unique_attention if users else None,
        unit="employees",
        numerator=unique_attention if users else None,
        denominator=len(users) if users else None,
        previous=None,
        reason="В выбранной группе нет сотрудников",
    )
    chosen_grouping = grouping or (
        "day" if (period.end - period.start).days <= 31 else "week" if (period.end - period.start).days <= 120 else "month"
    )
    has_enrollments = (
        db.query(MoodleEnrollment).filter(MoodleEnrollment.user_id.in_(user_ids)).first() is not None
        if user_ids
        else db.query(MoodleEnrollment).first() is not None
    )
    is_partial_with_data = (
        sync is not None and sync.status == "partial" and (has_enrollments or sync.last_success_at is not None)
    )
    warnings = []
    if (not sync or sync.status != "success") and not is_partial_with_data:
        warnings.append({
            "source": "moodle",
            "code": "not_synchronized",
            "message": "Данные Moodle ещё не синхронизированы"
            if not sync or not sync.last_success_at
            else "Последняя синхронизация Moodle завершилась с ошибкой",
        })
    users_by_id = {u.id: u for u in users}
    return {
        "meta": {
            "filters": {**filters, "date_from": local_start_date.isoformat(), "date_to": local_end_date.isoformat()},
            "period": {
                "start": period.start.replace(tzinfo=timezone.utc).isoformat(),
                "end": period.end.replace(tzinfo=timezone.utc).isoformat(),
            },
            "previous_period": {
                "start": period.previous_start.replace(tzinfo=timezone.utc).isoformat(),
                "end": period.previous_end.replace(tzinfo=timezone.utc).isoformat(),
            },
            "calculated_at": datetime.now(timezone.utc).isoformat(),
            "timezone": timezone_name,
            "employee_count": len(users),
            "formula_version": FORMULA_VERSION,
            "grouping": chosen_grouping,
            "warnings": warnings,
        },
        "kpis": {
            "active": active_metric,
            "tasks": completion,
            "ontime": timeliness,
            "quality": quality,
            "learning": learning,
            "attention": attention,
        },
        "series": _series(db, users, period, chosen_grouping, period_tasks=current_tasks, sync=sync),
        "skills": _skill_matrix(db, users, period),
        "signals": [_serialize_signal(signal, users_by_id) for signal in signals[:20]],
    }
