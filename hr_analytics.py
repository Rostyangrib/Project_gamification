"""Server-side HR analytics over the platform's real persisted facts."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from statistics import median
from typing import Any, Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, joinedload

from database import (
    Competition, HrSignal, MoodleEnrollment, MoodleSyncState, Participant,
    Skill, SkillEvidence, SkillRequirement, Task, TaskReview, TaskStatusHistory,
    User,
)

FORMULA_VERSION = "2026.09.1"
NO_ACTIVITY_WARNING_DAYS = 14
NO_ACTIVITY_CRITICAL_DAYS = 30
NO_COURSE_PROGRESS_DAYS = 14
FAILED_TEST_ATTEMPTS_THRESHOLD = 3
COMPLETION_DROP_THRESHOLD_PP = 15
QUALITY_DROP_THRESHOLD_PP = 10
HIGH_ACTIVITY_TASK_COUNT = 10
LOW_QUALITY_THRESHOLD = 75
SIMPLE_TASK_MAX_POINTS = 24
SKILL_STALE_DAYS = 365
MOODLE_STALE_HOURS = 24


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
    naive_utc = lambda value: value.astimezone(timezone.utc).replace(tzinfo=None)
    return Period(naive_utc(local_start), naive_utc(local_end), naive_utc(previous_start), naive_utc(previous_end), timezone_name)


def percent(numerator: float | int, denominator: float | int) -> float | None:
    return round(100.0 * numerator / denominator, 1) if denominator else None


def metric(numerator: float | int | None, denominator: float | int | None, *, unit: str = "%", previous: float | None = None, reason: str | None = None, extras: dict[str, Any] | None = None, partial: bool = False) -> dict[str, Any]:
    value = percent(numerator, denominator) if numerator is not None and denominator is not None else None
    status = "partial" if partial and value is not None else "sufficient" if value is not None else "insufficient"
    absolute_change = round(value - previous, 1) if value is not None and previous is not None else None
    relative_change = round(100 * absolute_change / previous, 1) if absolute_change is not None and previous else None
    return {"value": value, "numerator": numerator, "denominator": denominator, "unit": unit, "previous_value": previous, "absolute_change": absolute_change, "percent_change": relative_change, "data_status": status, "insufficient_reason": reason if value is None else None, "formula_version": FORMULA_VERSION, **(extras or {})}


def value_metric(value: float | int | None, *, unit: str, previous: float | None = None, numerator: float | int | None = None, denominator: float | int | None = None, reason: str | None = None, extras: dict[str, Any] | None = None, partial: bool = False) -> dict[str, Any]:
    status = "partial" if partial and value is not None else "sufficient" if value is not None else "insufficient"
    absolute_change = round(value - previous, 1) if value is not None and previous is not None else None
    relative_change = round(100 * absolute_change / previous, 1) if absolute_change is not None and previous else None
    return {"value": round(value, 1) if isinstance(value, float) else value, "numerator": numerator, "denominator": denominator, "unit": unit, "previous_value": previous, "absolute_change": absolute_change, "percent_change": relative_change, "data_status": status, "insufficient_reason": reason if value is None else None, "formula_version": FORMULA_VERSION, **(extras or {})}


def cohort_query(db: Session, actor: User, filters: dict[str, Any], period: Period):
    query = db.query(User).filter(User.role == "user", User.is_active.is_(True))
    query = query.filter(or_(User.employment_started_at.is_(None), User.employment_started_at < period.end))
    query = query.filter(or_(User.employment_ended_at.is_(None), User.employment_ended_at >= period.start))
    query = query.filter(or_(User.absence_until.is_(None), User.absence_until < period.start))
    if actor.role == "manager":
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
    return db.query(Task).options(joinedload(Task.status), joinedload(Task.tags)).filter(Task.user_id.in_(user_ids), Task.is_archived.is_(False), Task.due_date.isnot(None), Task.due_date >= start, Task.due_date < end).all()


def _active_user_ids(db: Session, user_ids: list[int], start: datetime, end: datetime) -> set[int]:
    if not user_ids:
        return set()
    active: set[int] = set()
    for row in db.query(Task.user_id).filter(Task.user_id.in_(user_ids), Task.is_archived.is_(False), or_(and_(Task.started_at >= start, Task.started_at < end), and_(Task.completed_at >= start, Task.completed_at < end))).distinct():
        active.add(row[0])
    for row in db.query(Task.user_id).join(TaskStatusHistory, TaskStatusHistory.task_id == Task.id).filter(Task.user_id.in_(user_ids), TaskStatusHistory.changed_at >= start, TaskStatusHistory.changed_at < end).distinct():
        active.add(row[0])
    for row in db.query(Participant.user_id).join(Competition, Competition.id == Participant.competition_id).filter(Participant.user_id.in_(user_ids), Competition.start_date < end, Competition.end_date >= start).distinct():
        active.add(row[0])
    for row in db.query(MoodleEnrollment.user_id).filter(MoodleEnrollment.user_id.in_(user_ids), or_(and_(MoodleEnrollment.started_at >= start, MoodleEnrollment.started_at < end), and_(MoodleEnrollment.last_activity_at >= start, MoodleEnrollment.last_activity_at < end), and_(MoodleEnrollment.completed_at >= start, MoodleEnrollment.completed_at < end))).distinct():
        active.add(row[0])
    return active


def _task_kpis(tasks: list[Task]) -> tuple[dict[str, Any], dict[str, Any]]:
    eligible = [task for task in tasks if getattr(task.status, "code", "") not in {"cancelled", "canceled"}]
    completed = [task for task in eligible if getattr(task.status, "code", "") == "done" and task.completed_at]
    completion = metric(len(completed), len(eligible), reason="Нет назначенных задач со сроком в выбранном периоде", extras={"assigned": len(eligible), "started": sum(getattr(task.status, "code", "") in {"in_progress", "hold done", "done"} for task in eligible), "completed": len(completed), "overdue": sum(getattr(task.status, "code", "") == "wasted" for task in eligible), "cancelled": len(tasks) - len(eligible)})
    completed_with_due = [task for task in completed if task.due_date]
    on_time = [task for task in completed_with_due if task.completed_at <= task.due_date]
    late_days = [(task.completed_at - task.due_date).total_seconds() / 86400 for task in completed_with_due if task.completed_at > task.due_date]
    timeliness = metric(len(on_time), len(completed_with_due), reason="Нет завершённых задач со сроком", extras={"overdue_open": sum(task.due_date < datetime.utcnow() and getattr(task.status, "code", "") not in {"done", "cancelled", "canceled"} for task in eligible), "completed_late": len(late_days), "median_overdue_days": round(median(late_days), 1) if late_days else 0})
    return completion, timeliness


def _quality(db: Session, user_ids: list[int], start: datetime, end: datetime) -> dict[str, Any]:
    reviews = db.query(TaskReview).join(Task, Task.id == TaskReview.task_id).filter(Task.user_id.in_(user_ids), TaskReview.reviewed_at >= start, TaskReview.reviewed_at < end).all() if user_ids else []
    first_pass = sum(review.accepted and not review.returned_for_revision for review in reviews)
    grades = [review.grade for review in reviews if review.grade is not None]
    return metric(first_pass if reviews else None, len(reviews) if reviews else None, reason="В системе нет проверок задач за выбранный период", extras={"average_grade": round(sum(grades) / len(grades), 2) if grades else None, "graded_count": len(grades), "reviewed_count": len(reviews)})


def _learning(db: Session, user_ids: list[int], start: datetime, end: datetime) -> dict[str, Any]:
    rows = db.query(MoodleEnrollment).filter(MoodleEnrollment.user_id.in_(user_ids), or_(MoodleEnrollment.enrolled_at.is_(None), MoodleEnrollment.enrolled_at < end), or_(MoodleEnrollment.due_at.is_(None), MoodleEnrollment.due_at >= start)).all() if user_ids else []
    known = [row for row in rows if row.progress is not None]
    avg = round(sum(row.progress for row in known) / len(known), 1) if known else None
    completed = [row for row in rows if row.completed_at or row.status == "completed"]
    due_completed = [row for row in completed if row.due_at]
    sync = db.query(MoodleSyncState).filter(MoodleSyncState.id == 1).first()
    stale = not sync or not sync.last_success_at or datetime.utcnow() - sync.last_success_at.replace(tzinfo=None) > timedelta(hours=MOODLE_STALE_HOURS)
    return value_metric(avg, unit="%", numerator=sum(row.progress for row in known) if known else None, denominator=len(known) if known else None, reason="Нет синхронизированных назначений Moodle", partial=bool(rows) and len(known) != len(rows), extras={"assigned": len(rows), "not_started": sum(row.status == "not_started" for row in rows), "started": sum(row.status in {"started", "in_progress"} for row in rows), "completed": len(completed), "on_time_completion_percent": percent(sum(row.completed_at <= row.due_at for row in due_completed), len(due_completed)), "overdue_mandatory": sum(row.mandatory and row.due_at and row.due_at < datetime.utcnow() and not row.completed_at for row in rows), "missing_current_data": len(rows) - len(known), "source_stale": stale, "last_sync_at": sync.last_success_at.isoformat() if sync and sync.last_success_at else None})


def _effective_level(evidence: SkillEvidence, at: datetime) -> int:
    age_days = max(0, (at - evidence.confirmed_at.replace(tzinfo=None)).days)
    return max(0, evidence.level - age_days // SKILL_STALE_DAYS)


def _skill_matrix(db: Session, users: list[User], period: Period) -> list[dict[str, Any]]:
    if not users:
        return []
    requirements = db.query(SkillRequirement).all()
    skills = {skill.id: skill for skill in db.query(Skill).filter(Skill.is_key.is_(True)).all()}
    evidence = db.query(SkillEvidence).filter(SkillEvidence.user_id.in_([u.id for u in users]), SkillEvidence.confirmed_at < period.end).all()
    by_user_skill: dict[tuple[int, int], list[SkillEvidence]] = defaultdict(list)
    for item in evidence: by_user_skill[(item.user_id, item.skill_id)].append(item)
    result = []
    for skill_id, skill in skills.items():
        targets: list[tuple[User, int]] = []
        for user in users:
            matching = [r for r in requirements if r.skill_id == skill_id and (r.department is None or r.department == user.department) and (r.position is None or r.position == user.position) and (r.grade is None or r.grade == user.grade) and r.valid_from.replace(tzinfo=None) < period.end and (r.valid_to is None or r.valid_to.replace(tzinfo=None) >= period.start)]
            if matching: targets.append((user, max(r.required_level for r in matching)))
        if not targets:
            result.append({"id": skill.id, "name": skill.name, "required_level": None, "required_count": 0, "reached": 0, "developing": 0, "gap": 0, "coverage": None, "previous_coverage": None, "coverage_change": None, "data_status": "insufficient", "insufficient_reason": "Целевой уровень не задан"})
            continue
        reached = developing = previous_reached = 0
        for user, target in targets:
            items = by_user_skill.get((user.id, skill_id), [])
            current = max((_effective_level(item, period.end) for item in items), default=0)
            previous = max((_effective_level(item, period.previous_end) for item in items if item.confirmed_at.replace(tzinfo=None) < period.previous_end), default=0)
            reached += current >= target; previous_reached += previous >= target
            developing += current < target and any(period.start <= item.confirmed_at.replace(tzinfo=None) < period.end for item in items)
        coverage = percent(reached, len(targets)); previous_coverage = percent(previous_reached, len(targets))
        result.append({"id": skill.id, "name": skill.name, "required_level": max(t for _, t in targets), "required_count": len(targets), "reached": reached, "developing": developing, "gap": len(targets) - reached, "coverage": coverage, "previous_coverage": previous_coverage, "coverage_change": round(coverage - previous_coverage, 1) if coverage is not None and previous_coverage is not None else None, "data_status": "sufficient", "insufficient_reason": None})
    return sorted(result, key=lambda row: (row["coverage"] is None, row["coverage"] if row["coverage"] is not None else 101, row["name"]))


def _last_activity(db: Session, user_ids: list[int]) -> dict[int, datetime]:
    result: dict[int, datetime] = {}
    if not user_ids: return result
    for task in db.query(Task).filter(Task.user_id.in_(user_ids)).all():
        values = [value.replace(tzinfo=None) for value in (task.started_at, task.completed_at) if value]
        if values: result[task.user_id] = max([result.get(task.user_id, datetime.min), *values])
    for row in db.query(MoodleEnrollment).filter(MoodleEnrollment.user_id.in_(user_ids)).all():
        values = [value.replace(tzinfo=None) for value in (row.started_at, row.last_activity_at, row.completed_at) if value]
        if values: result[row.user_id] = max([result.get(row.user_id, datetime.min), *values])
    return result


def refresh_signals(db: Session, users: list[User], period: Period) -> list[HrSignal]:
    now = datetime.utcnow(); ids = [user.id for user in users]; last = _last_activity(db, ids)
    desired: dict[str, dict[str, Any]] = {}
    for user in users:
        baseline = last.get(user.id) or (user.employment_started_at.replace(tzinfo=None) if user.employment_started_at else user.created_at.replace(tzinfo=None))
        days = (now - baseline).days
        if days > NO_ACTIVITY_WARNING_DAYS:
            level = "critical" if days > NO_ACTIVITY_CRITICAL_DAYS else "medium"
            desired[f"no-activity:{user.id}"] = {"user_id": user.id, "signal_type": "no_activity", "urgency": level, "title": f"Нет значимой активности более {NO_ACTIVITY_CRITICAL_DAYS if level == 'critical' else NO_ACTIVITY_WARNING_DAYS} дней", "explanation": f"Последнее значимое действие зафиксировано {baseline:%d.%m.%Y}, {days} дней назад", "trigger_values": {"days": days, "last_activity_at": baseline.isoformat()}, "occurred_at": baseline + timedelta(days=NO_ACTIVITY_WARNING_DAYS), "recommended_action": "Проверить рабочую нагрузку и доступ к назначенным материалам"}
    overdue = db.query(Task).options(joinedload(Task.status)).filter(Task.user_id.in_(ids), Task.is_archived.is_(False), Task.due_date < now).all() if ids else []
    grouped: dict[int, list[Task]] = defaultdict(list)
    for task in overdue:
        if getattr(task.status, "code", "") not in {"done", "cancelled", "canceled"}: grouped[task.user_id].append(task)
    for user_id, tasks in grouped.items():
        oldest = min(tasks, key=lambda task: task.due_date)
        desired[f"overdue-tasks:{user_id}"] = {"user_id": user_id, "signal_type": "overdue_tasks", "urgency": "high", "title": "Есть просроченные задачи", "explanation": f"Просрочено задач: {len(tasks)}; самая ранняя просрочена на {(now-oldest.due_date).days} дн.", "trigger_values": {"count": len(tasks), "oldest_task_id": oldest.id, "days": (now-oldest.due_date).days}, "occurred_at": oldest.due_date, "recommended_action": "Проверить рабочую нагрузку"}
    enrollments = db.query(MoodleEnrollment).filter(MoodleEnrollment.user_id.in_(ids)).all() if ids else []
    for row in enrollments:
        if row.mandatory and row.due_at and row.due_at.replace(tzinfo=None) < now and not row.completed_at:
            desired[f"course-overdue:{row.id}"] = {"user_id": row.user_id, "signal_type": "course_overdue", "urgency": "high", "title": "Просрочен обязательный курс", "explanation": f"Срок обязательного курса истёк {(now-row.due_at.replace(tzinfo=None)).days} дн. назад; прогресс {row.progress if row.progress is not None else 'не синхронизирован'}", "trigger_values": {"enrollment_id": row.id, "course_id": row.course_id, "progress": row.progress}, "occurred_at": row.due_at, "recommended_action": "Напомнить о курсе"}
        if row.status in {"started", "in_progress"} and row.last_activity_at and (now-row.last_activity_at.replace(tzinfo=None)).days > NO_COURSE_PROGRESS_DAYS:
            desired[f"course-stalled:{row.id}"] = {"user_id": row.user_id, "signal_type": "course_stalled", "urgency": "medium", "title": "Нет прогресса по активному курсу", "explanation": f"Последняя учебная активность была {(now-row.last_activity_at.replace(tzinfo=None)).days} дн. назад", "trigger_values": {"enrollment_id": row.id, "days": (now-row.last_activity_at.replace(tzinfo=None)).days}, "occurred_at": row.last_activity_at + timedelta(days=NO_COURSE_PROGRESS_DAYS), "recommended_action": "Проверить доступ к курсу"}
        if row.failed_attempts >= FAILED_TEST_ATTEMPTS_THRESHOLD:
            desired[f"failed-tests:{row.id}"] = {"user_id": row.user_id, "signal_type": "failed_tests", "urgency": "medium", "title": "Несколько неудачных попыток теста", "explanation": f"Неудачных попыток: {row.failed_attempts}", "trigger_values": {"enrollment_id": row.id, "failed_attempts": row.failed_attempts}, "occurred_at": row.last_activity_at or row.synced_at, "recommended_action": "Назначить наставника"}
    existing = {signal.id: signal for signal in db.query(HrSignal).filter(or_(HrSignal.user_id.in_(ids), HrSignal.team_department.in_([u.department for u in users]))).all()} if ids else {}
    for signal_id, data in desired.items():
        signal = existing.get(signal_id)
        if signal is None:
            signal = HrSignal(id=signal_id, status="open", **data); db.add(signal)
        elif signal.status not in {"resolved", "hidden"}:
            for key, value in data.items(): setattr(signal, key, value)
    db.commit()
    active = db.query(HrSignal).filter(HrSignal.user_id.in_(ids), HrSignal.status.in_(["open", "in_progress", "snoozed"]), or_(HrSignal.snoozed_until.is_(None), HrSignal.snoozed_until <= now)).order_by(HrSignal.occurred_at).all() if ids else []
    return active


def _serialize_signal(signal: HrSignal, users: dict[int, User]) -> dict[str, Any]:
    user = users.get(signal.user_id)
    return {"id": signal.id, "subject_type": "employee" if signal.user_id else "team", "user_id": signal.user_id, "name": user.name if user else signal.team_department, "department": user.department if user else signal.team_department, "type": signal.signal_type, "urgency": signal.urgency, "title": signal.title, "explanation": signal.explanation, "trigger_values": signal.trigger_values, "occurred_at": signal.occurred_at.isoformat(), "recommended_action": signal.recommended_action, "status": signal.status, "assignee_id": signal.assignee_id}


def _series(db: Session, users: list[User], period: Period, grouping: str) -> list[dict[str, Any]]:
    days = (period.end - period.start).days
    step = timedelta(days=1 if grouping == "day" else 7 if grouping == "week" else 30)
    cursor = period.start; result = []
    while cursor < period.end:
        bucket_end = min(cursor + step, period.end); user_ids = [u.id for u in users]
        tasks = _tasks(db, user_ids, cursor, bucket_end); completion, timeliness = _task_kpis(tasks)
        active = _active_user_ids(db, user_ids, cursor, bucket_end); quality = _quality(db, user_ids, cursor, bucket_end)
        learning = _learning(db, user_ids, cursor, bucket_end)
        evidence_count = db.query(SkillEvidence).filter(SkillEvidence.user_id.in_(user_ids), SkillEvidence.confirmed_at >= cursor, SkillEvidence.confirmed_at < bucket_end).count() if user_ids else 0
        result.append({"start": cursor.isoformat(), "end": bucket_end.isoformat(), "label": cursor.date().isoformat(), "active": {"value": percent(len(active), len(users)), "numerator": len(active), "denominator": len(users), "data_status": "sufficient" if users else "insufficient"}, "tasks": {key: completion[key] for key in ("value", "numerator", "denominator", "data_status")}, "ontime": {key: timeliness[key] for key in ("value", "numerator", "denominator", "data_status")}, "quality": {key: quality[key] for key in ("value", "numerator", "denominator", "data_status")}, "learning": {key: learning[key] for key in ("value", "numerator", "denominator", "data_status")}, "skills": {"value": percent(evidence_count, len(users)), "numerator": evidence_count, "denominator": len(users), "data_status": "sufficient" if users else "insufficient"}})
        cursor = bucket_end
    return result


def build_overview(db: Session, actor: User, *, date_from: date | None, date_to: date | None, timezone_name: str, department: str | None, position: str | None, grade: str | None, manager_id: int | None, grouping: str | None) -> dict[str, Any]:
    period = resolve_period(date_from, date_to, timezone_name)
    try:
        local_zone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        local_zone = timezone.utc
    local_start_date = period.start.replace(tzinfo=timezone.utc).astimezone(local_zone).date()
    local_end_date = (period.end.replace(tzinfo=timezone.utc).astimezone(local_zone) - timedelta(microseconds=1)).date()
    filters = {"department": department, "position": position, "grade": grade, "manager_id": manager_id}
    users = cohort_query(db, actor, filters, period).all(); user_ids = [u.id for u in users]
    current_tasks = _tasks(db, user_ids, period.start, period.end); previous_tasks = _tasks(db, user_ids, period.previous_start, period.previous_end)
    completion, timeliness = _task_kpis(current_tasks); prev_completion, prev_timeliness = _task_kpis(previous_tasks)
    completion.update(previous_value=prev_completion["value"], absolute_change=round(completion["value"]-prev_completion["value"],1) if completion["value"] is not None and prev_completion["value"] is not None else None)
    timeliness.update(previous_value=prev_timeliness["value"], absolute_change=round(timeliness["value"]-prev_timeliness["value"],1) if timeliness["value"] is not None and prev_timeliness["value"] is not None else None)
    active = _active_user_ids(db, user_ids, period.start, period.end); prev_active = _active_user_ids(db, user_ids, period.previous_start, period.previous_end)
    active_metric = metric(len(active), len(users), previous=percent(len(prev_active), len(users)), reason="В выбранной группе нет действующих сотрудников")
    quality = _quality(db, user_ids, period.start, period.end); prev_quality = _quality(db, user_ids, period.previous_start, period.previous_end)
    quality.update(previous_value=prev_quality["value"], absolute_change=round(quality["value"]-prev_quality["value"],1) if quality["value"] is not None and prev_quality["value"] is not None else None)
    learning = _learning(db, user_ids, period.start, period.end)
    signals = refresh_signals(db, users, period); unique_attention = len({signal.user_id for signal in signals if signal.user_id})
    attention = value_metric(unique_attention, unit="employees", numerator=unique_attention, denominator=len(users), previous=None, reason="В выбранной группе нет сотрудников")
    chosen_grouping = grouping or ("day" if (period.end-period.start).days <= 31 else "week" if (period.end-period.start).days <= 120 else "month")
    sync = db.query(MoodleSyncState).filter(MoodleSyncState.id == 1).first()
    has_enrollments = (
        db.query(MoodleEnrollment).filter(MoodleEnrollment.user_id.in_(user_ids)).first() is not None
        if user_ids
        else db.query(MoodleEnrollment).first() is not None
    )
    is_partial_with_data = (
        sync is not None
        and sync.status == "partial"
        and (has_enrollments or sync.last_success_at is not None)
    )
    warnings = []
    if (not sync or sync.status != "success") and not is_partial_with_data:
        warnings.append({"source": "moodle", "code": "not_synchronized", "message": "Данные Moodle ещё не синхронизированы" if not sync or not sync.last_success_at else "Последняя синхронизация Moodle завершилась с ошибкой"})
    users_by_id = {u.id: u for u in users}
    return {"meta": {"filters": {**filters, "date_from": local_start_date.isoformat(), "date_to": local_end_date.isoformat()}, "period": {"start": period.start.replace(tzinfo=timezone.utc).isoformat(), "end": period.end.replace(tzinfo=timezone.utc).isoformat()}, "previous_period": {"start": period.previous_start.replace(tzinfo=timezone.utc).isoformat(), "end": period.previous_end.replace(tzinfo=timezone.utc).isoformat()}, "calculated_at": datetime.now(timezone.utc).isoformat(), "timezone": timezone_name, "employee_count": len(users), "formula_version": FORMULA_VERSION, "grouping": chosen_grouping, "warnings": warnings}, "kpis": {"active": active_metric, "tasks": completion, "ontime": timeliness, "quality": quality, "learning": learning, "attention": attention}, "series": _series(db, users, period, chosen_grouping), "skills": _skill_matrix(db, users, period), "signals": [_serialize_signal(signal, users_by_id) for signal in signals[:20]]}
