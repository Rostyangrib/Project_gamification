from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from hr_analytics import _effective_level, _task_kpis, metric, percent, resolve_period


def task(status, due, completed=None, archived=False):
    return SimpleNamespace(status=SimpleNamespace(code=status), due_date=due, completed_at=completed, is_archived=archived)


def test_percent_distinguishes_zero_from_missing_denominator():
    assert percent(0, 4) == 0.0
    assert percent(0, 0) is None


def test_metric_reports_insufficient_data_instead_of_fake_zero():
    result = metric(None, None, reason="Нет проверок")
    assert result["value"] is None
    assert result["data_status"] == "insufficient"
    assert result["insufficient_reason"] == "Нет проверок"


def test_period_uses_equal_immediately_preceding_window_and_timezone():
    period = resolve_period(date(2026, 9, 1), date(2026, 9, 30), "Asia/Irkutsk")
    assert period.end - period.start == timedelta(days=30)
    assert period.previous_end == period.start
    assert period.previous_end - period.previous_start == timedelta(days=30)
    assert period.start.hour == 16  # midnight in Irkutsk is 16:00 UTC on previous date


def test_invalid_period_is_rejected():
    with pytest.raises(ValueError):
        resolve_period(date(2026, 10, 1), date(2026, 9, 1), "UTC")


def test_task_completion_excludes_cancelled_and_counts_real_zero():
    due = datetime(2026, 9, 10)
    completion, _ = _task_kpis([task("todo", due), task("cancelled", due)])
    assert completion["value"] == 0.0
    assert completion["denominator"] == 1
    assert completion["cancelled"] == 1


def test_task_timeliness_and_median_lateness():
    due = datetime(2026, 9, 10)
    tasks = [task("done", due, due), task("done", due, due + timedelta(days=2)), task("done", due, due + timedelta(days=4))]
    _, ontime = _task_kpis(tasks)
    assert ontime["value"] == 33.3
    assert ontime["completed_late"] == 2
    assert ontime["median_overdue_days"] == 3.0


def test_task_kpi_is_insufficient_when_no_dated_assignments():
    completion, ontime = _task_kpis([])
    assert completion["data_status"] == "insufficient"
    assert ontime["data_status"] == "insufficient"


def test_old_skill_evidence_loses_weight_transparently():
    at = datetime(2026, 9, 19)
    evidence = SimpleNamespace(level=4, confirmed_at=at - timedelta(days=366))
    assert _effective_level(evidence, at) == 3


def test_series_includes_learning_data(monkeypatch):
    from hr_analytics import _series, Period
    fake_period = Period(datetime(2026, 9, 1), datetime(2026, 9, 3), datetime(2026, 8, 30), datetime(2026, 9, 1), "UTC")
    fake_user = SimpleNamespace(id=1)

    fake_db = SimpleNamespace(query=lambda *args, **kwargs: SimpleNamespace(filter=lambda *a, **kw: SimpleNamespace(count=lambda: 0)))

    with monkeypatch.context() as m:
        m.setattr("hr_analytics._tasks", lambda db, uids, s, e: [])
        m.setattr("hr_analytics._active_user_ids", lambda db, uids, s, e: set())
        m.setattr("hr_analytics._quality", lambda db, uids, s, e: {"value": None, "numerator": None, "denominator": None, "data_status": "insufficient"})
        m.setattr("hr_analytics._learning", lambda db, uids, s, e: {"value": 75.5, "numerator": 151.0, "denominator": 2, "data_status": "sufficient"})

        series = _series(fake_db, [fake_user], fake_period, "day")
        assert len(series) == 2
        for point in series:
            assert "learning" in point
            assert point["learning"]["value"] == 75.5
            assert point["learning"]["data_status"] == "sufficient"
            assert point["learning"]["numerator"] == 151.0
            assert point["learning"]["denominator"] == 2


def test_moodle_sync_creates_not_started_enrollment_on_criteria_error(monkeypatch):
    from hr_moodle_sync import sync_moodle_analytics
    from moodle_api import MoodleAPIError

    class FakeQuery:
        def __init__(self, obj):
            self._obj = obj
        def filter(self, *args, **kwargs):
            return self
        def first(self):
            return self._obj
        def all(self):
            return [self._obj] if self._obj else []

    state = SimpleNamespace(id=1, last_started_at=None, status="never", last_error=None, last_success_at=None, last_error_at=None)
    user = SimpleNamespace(id=1, moodle_id=101, is_active=True)
    added = []

    class FakeSession:
        def query(self, model):
            name = getattr(model, "__name__", "")
            if name == "MoodleSyncState":
                return FakeQuery(state)
            if name == "User":
                return FakeQuery(user)
            if name == "MoodleCourseCache":
                return FakeQuery(None)
            if name == "MoodleEnrollment":
                return FakeQuery(None)
            return FakeQuery(None)
        def add(self, obj):
            added.append(obj)
        def commit(self):
            pass

    with monkeypatch.context() as m:
        m.setattr("hr_moodle_sync.moodle_sync_enabled", lambda: True)
        m.setattr("hr_moodle_sync.list_moodle_user_courses", lambda uid: [{"id": 42, "fullname": "Test Course"}])
        def mock_completion(uid, cid):
            raise MoodleAPIError("No completion criteria set for this course")
        m.setattr("hr_moodle_sync.moodle_completion_summary", mock_completion)

        db = FakeSession()
        res = sync_moodle_analytics(db)

        assert res["status"] == "partial"
        assert res["enrollments"] == 1
        assert res["errors"] == 1
        enrollments = [obj for obj in added if getattr(obj, "__tablename__", "") == "moodle_enrollments"]
        assert len(enrollments) == 1
        assert enrollments[0].status == "not_started"
        assert enrollments[0].progress == 0.0

