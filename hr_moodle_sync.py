"""Incremental Moodle-to-local-cache synchronization for HR analytics."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from database import MoodleCourseCache, MoodleEnrollment, MoodleSyncState, User
from moodle_activity import MoodleActivityCompletion
from moodle_api import (
    MoodleAPIError,
    find_moodle_user_ids_by_email,
    list_moodle_courses,
    list_moodle_user_courses,
    moodle_completed_activities,
    moodle_completion_summary,
    moodle_sync_enabled,
)


def sync_moodle_analytics(db: Session) -> dict:
    state = db.query(MoodleSyncState).filter(MoodleSyncState.id == 1).first()
    if state is None:
        state = MoodleSyncState(id=1)
        db.add(state)
    state.last_started_at = datetime.utcnow()
    state.status = "running"
    state.last_error = None
    db.commit()

    if not moodle_sync_enabled():
        state.status = "not_configured"
        state.last_error_at = datetime.utcnow()
        state.last_error = "MOODLE_URL или MOODLE_TOKEN не настроены"
        db.commit()
        return {"status": state.status, "users": 0, "enrollments": 0, "errors": 1}

    sync_time = datetime.utcnow()
    errors: list[str] = []

    # 1. Обновляем каталог курсов Moodle (кроме системного site-курса id=1)
    try:
        for course in list_moodle_courses():
            course_id = int(course["id"])
            if course_id == 1:
                continue
            cached_course = db.query(MoodleCourseCache).filter(MoodleCourseCache.id == course_id).first()
            if cached_course is None:
                cached_course = MoodleCourseCache(
                    id=course_id,
                    fullname=course.get("fullname") or course.get("shortname") or f"Курс {course_id}",
                )
                db.add(cached_course)
            cached_course.fullname = course.get("fullname") or cached_course.fullname
            cached_course.shortname = course.get("shortname") or ""
            cached_course.synced_at = sync_time
        db.commit()
    except MoodleAPIError as exc:
        errors.append(f"courses: {exc}")

    # 2. Автопривязка пользователей без moodle_id по email
    unlinked_users = (
        db.query(User)
        .filter(User.is_active.is_(True), User.moodle_id.is_(None), User.email.isnot(None))
        .all()
    )
    if unlinked_users:
        try:
            moodle_ids_by_email = find_moodle_user_ids_by_email(
                [u.email for u in unlinked_users if (u.email or "").strip()]
            )
            linked_any = False
            for u in unlinked_users:
                matched_id = moodle_ids_by_email.get((u.email or "").strip().casefold())
                if matched_id is not None:
                    u.moodle_id = int(matched_id)
                    linked_any = True
            if linked_any:
                db.commit()
        except MoodleAPIError as exc:
            errors.append(f"user_link: {exc}")

    users = db.query(User).filter(User.is_active.is_(True), User.moodle_id.isnot(None)).all()
    enrollment_count = 0
    activity_errors = 0
    for user in users:
        try:
            courses = list_moodle_user_courses(int(user.moodle_id))
        except MoodleAPIError as exc:
            errors.append(f"user:{user.id}: {exc}")
            continue
        for course in courses:
            course_id = int(course["id"])
            cached_course = db.query(MoodleCourseCache).filter(MoodleCourseCache.id == course_id).first()
            if cached_course is None:
                cached_course = MoodleCourseCache(
                    id=course_id,
                    fullname=course.get("fullname") or course.get("shortname") or f"Курс {course_id}",
                )
                db.add(cached_course)
            cached_course.fullname = course.get("fullname") or cached_course.fullname
            cached_course.shortname = course.get("shortname") or ""
            cached_course.synced_at = sync_time

            row = (
                db.query(MoodleEnrollment)
                .filter(MoodleEnrollment.user_id == user.id, MoodleEnrollment.course_id == course_id)
                .first()
            )
            try:
                progress, completed_criteria, _total_criteria, completed = moodle_completion_summary(
                    int(user.moodle_id), course_id
                )
            except MoodleAPIError as exc:
                errors.append(f"user:{user.id}:course:{course_id}: {exc}")
                if row is None:
                    db.add(
                        MoodleEnrollment(
                            user_id=user.id,
                            course_id=course_id,
                            progress=None,
                            status="not_started",
                            synced_at=sync_time,
                        )
                    )
                continue

            if row is None:
                row = MoodleEnrollment(user_id=user.id, course_id=course_id)
                db.add(row)
                prev_progress = None
                prev_status = None
            else:
                prev_progress = row.progress
                prev_status = row.status

            new_status = "completed" if completed else "in_progress" if completed_criteria else "not_started"
            progressed = completed_criteria > 0 and (
                prev_progress is None or progress != prev_progress or new_status != prev_status
            )

            row.progress = progress
            row.status = new_status
            row.started_at = row.started_at or (sync_time if completed_criteria else None)
            if progressed or (completed_criteria and row.last_activity_at is None):
                row.last_activity_at = sync_time
            row.completed_at = row.completed_at or (sync_time if completed else None)
            row.synced_at = sync_time
            enrollment_count += 1

            if user.role == "user":
                try:
                    completions = moodle_completed_activities(int(user.moodle_id), course_id)
                except MoodleAPIError:
                    activity_errors += 1
                else:
                    if completions:
                        rows = [
                            {"user_id": user.id, "activity_id": activity_id, "completed_at": completed_at}
                            for activity_id, completed_at in completions
                        ]
                        db.execute(insert(MoodleActivityCompletion).values(rows).on_conflict_do_nothing())
        db.commit()

    state.last_success_at = sync_time if enrollment_count or not errors else state.last_success_at
    state.status = "partial" if errors and enrollment_count else "error" if errors else "success"
    state.last_error_at = datetime.utcnow() if errors else None
    state.last_error = "\n".join(errors[:20]) if errors else None
    db.commit()
    return {
        "status": state.status,
        "users": len(users),
        "enrollments": enrollment_count,
        "errors": len(errors),
        "activity_errors": activity_errors,
    }
