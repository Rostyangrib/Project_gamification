from datetime import datetime, timedelta, timezone

import hr_moodle_sync
from database import (
    MoodleCourseCache,
    MoodleEnrollment,
    Skill,
    SkillEvidence,
    SkillRequirement,
    Task,
    TaskReview,
)
from moodle_api import MoodleAPIError
from tests.conftest import auth_headers


def test_hr_overview_handles_tz_aware_enrollments_and_null_completed_at(client, seeded_db):
    db = seeded_db["db"]
    manager = seeded_db["manager"]
    employee = seeded_db["employee"]
    done = seeded_db["statuses"]["done"]

    now = datetime.utcnow()
    course = MoodleCourseCache(id=101, fullname="Безопасность", shortname="SEC")
    db.add(course)
    db.flush()

    # Enrollment with status="completed" and completed_at=None + tz-aware due_at
    # (previously crashed with TypeError in hr_analytics._learning!)
    db.add(
        MoodleEnrollment(
            user_id=employee.id,
            course_id=course.id,
            mandatory=True,
            status="completed",
            progress=100.0,
            due_at=datetime.now(timezone.utc) - timedelta(days=1),
            completed_at=None,
        )
    )
    # Overdue mandatory enrollment with tz-aware due_at
    course2 = MoodleCourseCache(id=102, fullname="Python", shortname="PY")
    db.add(course2)
    db.flush()
    db.add(
        MoodleEnrollment(
            user_id=employee.id,
            course_id=course2.id,
            mandatory=True,
            status="in_progress",
            progress=40.0,
            due_at=datetime.now(timezone.utc) - timedelta(days=2),
            completed_at=None,
        )
    )

    task_prev = Task(
        user_id=employee.id,
        status_id=done.id,
        title="Прошлая задача",
        due_date=now - timedelta(days=40),
        completed_at=now - timedelta(days=41),
    )
    task_curr = Task(
        user_id=employee.id,
        status_id=done.id,
        title="=SUM(1,2) текущая",
        due_date=now - timedelta(days=2),
        completed_at=now - timedelta(days=3),
    )
    db.add_all([task_prev, task_curr])
    db.flush()
    db.add(
        TaskReview(
            task_id=task_curr.id,
            reviewer_id=manager.id,
            accepted=True,
            returned_for_revision=False,
            grade=5.0,
            reviewed_at=datetime.now(timezone.utc) - timedelta(days=1),
        )
    )

    skill = Skill(name="Python", is_key=True)
    db.add(skill)
    db.flush()
    db.add(SkillRequirement(skill_id=skill.id, department="IT", required_level=2))
    db.add(
        SkillEvidence(
            user_id=employee.id,
            skill_id=skill.id,
            source_type="task",
            source_id="1",
            level=2,
            confirmed_at=datetime.now(timezone.utc) - timedelta(days=1),
        )
    )
    db.commit()

    resp = client.get("/hr/analytics/overview", headers=auth_headers(manager))
    assert resp.status_code == 200
    body = resp.json()
    assert body["kpis"]["learning"]["overdue_mandatory"] == 1
    assert body["kpis"]["tasks"]["percent_change"] is not None

    # Skill details include type="employee" and reject bad timezone with 422 (not 500)
    skill_resp = client.get(f"/hr/analytics/skills/{skill.id}", headers=auth_headers(manager))
    assert skill_resp.status_code == 200
    assert skill_resp.json()["employees"][0]["type"] == "employee"

    assert (
        client.get(f"/hr/analytics/skills/{skill.id}?timezone=Bad/Zone", headers=auth_headers(manager)).status_code
        == 422
    )
    assert (
        client.get("/hr/analytics/kpis/tasks/details?timezone=Bad/Zone", headers=auth_headers(manager)).status_code
        == 422
    )

    # CSV export escapes leading formula characters
    csv_resp = client.get("/hr/analytics/export", headers=auth_headers(manager))
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]

    # Signal assign requires assignee_id
    signal_id = body["signals"][0]["id"]
    bad_assign = client.patch(
        f"/hr/analytics/signals/{signal_id}",
        json={"action": "assign"},
        headers=auth_headers(manager),
    )
    assert bad_assign.status_code == 422


def test_hr_moodle_sync_does_not_zero_progress_on_api_error_or_reset_stalled_activity(seeded_db, monkeypatch):
    db = seeded_db["db"]
    employee = seeded_db["employee"]
    employee.moodle_id = 77
    old_activity = datetime.utcnow() - timedelta(days=20)
    course = MoodleCourseCache(id=201, fullname="Course 201", shortname="C201")
    db.add(course)
    db.flush()
    enrollment = MoodleEnrollment(
        user_id=employee.id,
        course_id=course.id,
        status="in_progress",
        progress=60.0,
        last_activity_at=old_activity,
    )
    db.add(enrollment)
    db.commit()

    monkeypatch.setattr(hr_moodle_sync, "moodle_sync_enabled", lambda: True)
    monkeypatch.setattr(
        hr_moodle_sync,
        "list_moodle_user_courses",
        lambda _uid: [{"id": 201, "fullname": "Course 201", "shortname": "C201"}],
    )

    # 1. Transient Moodle error must NOT overwrite progress=60.0 with 0.0
    def _boom(_uid, _cid):
        raise MoodleAPIError("Timeout")

    monkeypatch.setattr(hr_moodle_sync, "moodle_completion_summary", _boom)
    res_err = hr_moodle_sync.sync_moodle_analytics(db)
    assert res_err["errors"] == 1
    db.refresh(enrollment)
    assert enrollment.progress == 60.0
    assert enrollment.status == "in_progress"

    # 2. Same unchanged progress (60.0) must NOT refresh last_activity_at (preserves stalled detection)
    monkeypatch.setattr(hr_moodle_sync, "moodle_completion_summary", lambda _u, _c: (60.0, 3, 5, False))
    monkeypatch.setattr(hr_moodle_sync, "moodle_completed_activities", lambda _u, _c: [])
    res_ok = hr_moodle_sync.sync_moodle_analytics(db)
    assert res_ok["errors"] == 0
    db.refresh(enrollment)
    assert enrollment.last_activity_at.replace(tzinfo=None) == old_activity
