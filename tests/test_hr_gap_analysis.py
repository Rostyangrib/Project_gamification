from datetime import date

from sqlalchemy import event

from database import (
    Competency, CompetencyCriterion, Department, EmployeeCriterionRecord, EmployeeDocument,
    MoodleEnrollment, StaffingRole, StaffingRoleCompetency, User,
)
from hr_competencies_service import (
    calculate_competency_progress_percent, evaluate_role_gap, extract_competency_gaps,
)
from tests.conftest import auth_headers
from tests.test_hr_staffing_competencies import _make_user


def test_progress_modes():
    progress = calculate_competency_progress_percent
    course = dict(status="not_started", is_mandatory=True)
    task = dict(status="not_started", is_mandatory=False)
    comp = dict(rule_mode="all_required", criteria=[course, task], status="missing")
    assert progress(comp) == 0
    course.update(status="in_progress", moodle_progress=60)
    assert progress(comp) == 30
    task.update(status="completed")
    assert progress(comp) == 80
    course.update(moodle_progress=100)
    assert progress(comp) == 98
    course.update(status="completed")
    assert progress(comp) == 99
    assert progress(dict(comp, status="reached")) == 100
    assert progress(dict(comp, criteria=[])) == 100

    comp.update(rule_mode="mandatory_and_points", min_optional_points=8, min_optional_count=2,
                optional_points_earned=2, optional_done_count=1)
    assert progress(comp) == 50
    comp.update(optional_points_earned=8)
    assert progress(comp) == 67
    comp.update(optional_done_count=2)
    assert progress(comp) == 99
    assert progress(dict(comp, status="reached")) == 100
    course.update(status="in_progress", moodle_progress=None)
    comp.update(min_optional_points=0, min_optional_count=0)
    assert progress(comp) == 35


def test_gap_details_weights_and_formal_checks():
    def criterion(idx, kind, mandatory=True, points=0, days=None):
        return CompetencyCriterion(id=idx, title=f"Условие {idx}", criterion_type=kind,
                                   is_mandatory=mandatory, points=points, target_duration_days=days)

    course = criterion(1, "moodle_course", days=5)
    course.moodle_course_id = 20
    main = Competency(
        id=1, name="Монтаж", grade_label="III", rule_mode="mandatory_and_points",
        min_optional_points=8, min_optional_count=2,
        criteria=[course, criterion(2, "document"), criterion(3, "project_task", False, 4),
                  criterion(4, "experience", False, 2, 7), criterion(5, "project_task", False, 5, 3),
                  criterion(6, "project_task", False, 5)],
    )
    bonus = Competency(id=2, name="Чертежи", rule_mode="mandatory_and_points",
                       criteria=[criterion(7, "project_task", False, 3)], min_optional_points=1)
    extra = Competency(id=3, name="Практика", rule_mode="all_required",
                       criteria=[criterion(8, "experience", False)])
    role = StaffingRole(req_experience_years=5, req_gender="male", role_competencies=[
        StaffingRoleCompetency(competency=comp, is_required=comp is main)
        for comp in (main, bonus, extra)
    ])
    user = User(experience_years=2)
    records = {idx: EmployeeCriterionRecord(status="completed") for idx in (2, 3, 7)}
    records[2].document_id = 9
    result = evaluate_role_gap(
        role, user, records, {20: MoodleEnrollment(progress=50)},
        {9: EmployeeDocument(verification_status="verified", expires_at=date(2025, 1, 1))},
        today=date(2025, 1, 2),
    )
    assert result["formal"]["mismatch_reasons"] == ["Стаж"]
    assert result["formal"]["missing_reasons"] == ["Пол"]
    assert not result["formal"]["fits_criteria"]
    assert result["readiness_percent"] == 46  # (0.50 + 0.35 + 2 * 0.5) / 4
    assert result["readiness_status"] == "partial"
    assert result["optional_competencies_reached"] == 1
    assert result["strength_bonus_points"] == 2
    assert result["gaps_summary"] == dict(mandatory_gaps_count=2, optional_threshold_gaps_count=1,
                                           total_blocking_gaps=3, estimated_days=8)
    moodle, expired, threshold = result["gaps"]
    assert moodle["moodle_progress"] == 50 and moodle["criterion_id"] == 1
    assert expired["reason"] == expired["document_issue"] == "Срок действия документа истёк"
    assert threshold["gap_kind"] == "optional_threshold"
    assert (threshold["points_missing"], threshold["count_missing"]) == (4, 1)
    assert [o["criterion_id"] for o in threshold["available_options"]] == [5, 6, 4]
    assert [g["criterion_id"] for g in result["optional_gaps"]] == [8]
    assert extract_competency_gaps(result["competencies"][1]) == []

    role.role_competencies = role.role_competencies[1:]
    fallback = evaluate_role_gap(role, user, records, {}, {})
    assert fallback["readiness_percent"] == 50
    assert fallback["optional_gaps"] == [] and fallback["gaps"] == result["optional_gaps"]
    assert fallback["gaps_summary"]["estimated_days"] is None
    role.role_competencies = []
    formal_only = evaluate_role_gap(role, user, {}, {}, {})
    assert formal_only["readiness_percent"] is None and formal_only["readiness_status"] == "gap"


def test_matrix_visibility_filters_and_assignment(client, seeded_db):
    db = seeded_db["db"]
    manager, admin, employee = (seeded_db[key] for key in ("manager", "admin", "employee"))
    dept = Department(name="Участок", manager_id=manager.id)
    crit = CompetencyCriterion(title="Практика", criterion_type="project_task")
    comp = Competency(name="Токарное дело", rule_mode="all_required", criteria=[crit])
    role = StaffingRole(title="Токарь", department=dept, headcount=2,
                        role_competencies=[StaffingRoleCompetency(competency=comp, is_required=True)])
    db.add(role)
    db.commit()
    hr = _make_user(db, username="staff_hr", email="staff_hr@example.com", role="hr")
    assigned = _make_user(db, username="worker", email="worker@example.com", role="user", department_id=dept.id)
    outside = _make_user(db, username="outside", email="outside@example.com", role="user")
    assigned.staffing_role_id = role.id
    db.add(EmployeeCriterionRecord(user_id=employee.id, criterion_id=crit.id, status="completed"))
    db.commit()
    path = f"/hr/staffing-roles/{role.id}/gap-matrix"

    def matrix(actor, **params):
        resp = client.get(path, headers=auth_headers(actor), params=params)
        assert resp.status_code == 200, resp.text
        return resp.json()

    def ids(actor, **params):
        return {r["user_id"] for r in matrix(actor, **params)["rows"]}

    assert client.get(path, headers=auth_headers(employee)).status_code == 403
    assert client.get(path, headers=auth_headers(hr), params={"scope": "none"}).status_code == 422
    assert client.get("/hr/staffing-roles/9999/gap-matrix", headers=auth_headers(hr)).status_code == 404
    for actor in (hr, admin):
        data = matrix(actor)
        assert data["summary"] == dict(total_people=3, assigned_count=1, candidates_count=2,
                                        ready_count=1, partial_count=0, gap_count=2, avg_readiness_percent=33)
        assert data["role"]["vacancy_count"] == 1
        assert data["role"]["competencies"][0]["criteria_count"] == 1
        assert [(r["user_id"], r["is_assigned_to_role"], r["readiness_percent"]) for r in data["rows"]] == [
            (employee.id, False, 100), (assigned.id, True, 0), (outside.id, False, 0),
        ]
    assert ids(manager) == {assigned.id, employee.id}
    assert ids(manager, user_ids=[outside.id]) == set()
    assert ids(hr, scope="assigned") == {assigned.id}
    assert ids(hr, scope="candidates") == {employee.id, outside.id}
    assert ids(hr, department_id=dept.id) == {assigned.id}
    assert ids(hr, user_ids=[outside.id, assigned.id]) == {outside.id, assigned.id}
    assert client.put(f"/hr/employees/{employee.id}/profile", headers=auth_headers(hr),
                      json={"staffing_role_id": role.id}).status_code == 200
    assert ids(hr, scope="assigned") == {assigned.id, employee.id}
    manager.staffing_role_id = role.id
    outside.is_active = False
    db.commit()
    assert ids(admin) == {manager.id, assigned.id, employee.id}


def test_matrix_query_count_does_not_grow_per_employee(client, seeded_db):
    db = seeded_db["db"]
    role = StaffingRole(title="Стажёр", role_competencies=[
        StaffingRoleCompetency(competency=Competency(name="Введение в профессию"))
    ])
    db.add(role)
    db.commit()
    path = f"/hr/staffing-roles/{role.id}/gap-matrix"
    headers = auth_headers(seeded_db["admin"])

    def query_count(expected_rows):
        db.expire_all()
        statements = []

        def capture(conn, cursor, statement, params, context, many):
            statements.append(statement)

        event.listen(db.bind, "before_cursor_execute", capture)
        try:
            response = client.get(path, headers=headers)
        finally:
            event.remove(db.bind, "before_cursor_execute", capture)
        data = response.json()
        assert data["summary"]["ready_count"] == expected_rows
        assert data["summary"]["avg_readiness_percent"] == 100
        assert all(not row["gaps"] for row in data["rows"])
        return len(statements)

    baseline = query_count(1)
    db.add_all([
        User(username=f"trainee{i}", first_name="Стажёр", last_name=str(i), name=f"Стажёр {i}",
             email=f"trainee{i}@example.com", role="user", password_hash="unused")
        for i in range(10)
    ])
    db.commit()
    assert query_count(11) == baseline
