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


def test_target_role_1on1_comparison_with_psych_tests_and_statistics(client, seeded_db):
    from database import Department
    from tests.test_hr_staffing_competencies import _make_user

    db = seeded_db["db"]
    manager = seeded_db["manager"]
    employee = seeded_db["employee"]

    dept = Department(name="Разработка", manager_id=manager.id)
    other_dept = Department(name="Маркетинг")
    db.add_all([dept, other_dept])
    db.flush()

    hr = _make_user(db, username="cmp_hr", email="cmp_hr@example.com", role="hr")
    cand_a = _make_user(
        db, username="cand_a", email="cand_a@example.com", role="user",
        department_id=dept.id, manager_id=manager.id,
    )
    cand_a.position = "Backend-разработчик"
    cand_a.experience_years = 4.0
    cand_a.education_level = "Высшее"
    cand_b = _make_user(
        db, username="cand_b", email="cand_b@example.com", role="user",
        department_id=dept.id, manager_id=manager.id,
    )
    cand_b.position = "Backend-разработчик"
    cand_b.experience_years = 1.5
    cand_b.education_level = "Высшее"
    outsider = _make_user(
        db, username="outsider_cmp", email="outsider_cmp@example.com", role="user",
        department_id=other_dept.id,
    )
    db.commit()

    # 1. Создаём психологический и профессиональный тесты
    t_psych = client.post(
        "/hr/tests",
        headers=auth_headers(hr),
        json={"title": "Тест на лидерство", "test_type": "psychological", "passing_score": 75},
    )
    assert t_psych.status_code == 201, t_psych.text
    psych_id = t_psych.json()["id"]

    t_prof = client.post(
        "/hr/tests",
        headers=auth_headers(hr),
        json={"title": "Архитектура систем", "test_type": "professional", "passing_score": 70},
    )
    assert t_prof.status_code == 201, t_prof.text
    prof_id = t_prof.json()["id"]

    # 2. Создаём желаемую (целевую) должность «Тимлид» и привязываем оба теста
    role_resp = client.post(
        "/hr/staffing-roles",
        headers=auth_headers(hr),
        json={
            "title": "Тимлид",
            "department_id": dept.id,
            "headcount": 1,
            "req_experience_years": 3.0,
            "tests": [
                {"test_id": psych_id, "is_required": True, "min_score": 75},
                {"test_id": prof_id, "is_required": True, "min_score": 70},
            ],
        },
    )
    assert role_resp.status_code == 201, role_resp.text
    target_role = role_resp.json()
    assert len(target_role["tests"]) == 2

    # 3. Назначаем тесты кандидатам и проставляем результаты
    assign_psych = client.post(
        f"/hr/tests/{psych_id}/assign",
        headers=auth_headers(manager),
        json={"user_ids": [cand_a.id, cand_b.id], "due_date": "2025-01-01"},
    )
    assert assign_psych.status_code == 201, assign_psych.text

    assign_prof = client.post(
        f"/hr/tests/{prof_id}/assign",
        headers=auth_headers(hr),
        json={"user_ids": [cand_a.id, cand_b.id, outsider.id]},
    )
    assert assign_prof.status_code == 201, assign_prof.text

    # Через статистику получаем assignment_id и вносим результаты:
    # cand_a прошёл тест на лидерство (88%) и архитектуру (80%); cand_b провалил архитектуру (55%) и просрочил лидерство
    stats_before = client.get(f"/hr/tests/statistics?test_id={psych_id}", headers=auth_headers(hr))
    assert stats_before.status_code == 200, stats_before.text
    psych_roster = stats_before.json()["selected_test"]["employees"]
    a_psych_aid = next(e["assignment_id"] for e in psych_roster if e["user_id"] == cand_a.id)

    assert client.patch(
        f"/hr/test-assignments/{a_psych_aid}",
        headers=auth_headers(manager),
        json={"status": "completed", "score": 88},
    ).status_code == 200

    stats_prof = client.get(f"/hr/tests/statistics?test_id={prof_id}", headers=auth_headers(hr))
    prof_roster = stats_prof.json()["selected_test"]["employees"]
    a_prof_aid = next(e["assignment_id"] for e in prof_roster if e["user_id"] == cand_a.id)
    b_prof_aid = next(e["assignment_id"] for e in prof_roster if e["user_id"] == cand_b.id)

    assert client.patch(
        f"/hr/test-assignments/{a_prof_aid}",
        headers=auth_headers(hr),
        json={"status": "completed", "score": 80},
    ).status_code == 200
    assert client.patch(
        f"/hr/test-assignments/{b_prof_aid}",
        headers=auth_headers(hr),
        json={"status": "completed", "score": 55},
    ).status_code == 200

    # 4. Сравнение 1-на-1 под целевую должность «Тимлид»
    cmp_resp = client.get(
        f"/hr/employees/compare?target_role_id={target_role['id']}&user_ids={cand_a.id},{cand_b.id}",
        headers=auth_headers(manager),
    )
    assert cmp_resp.status_code == 200, cmp_resp.text
    cmp_data = cmp_resp.json()
    assert cmp_data["target_role"]["title"] == "Тимлид"
    assert cmp_data["recommended_user_id"] == cand_a.id
    assert "Лучше подходит" in cmp_data["recommendation_reason"]

    c_a = next(c for c in cmp_data["candidates"] if c["user_id"] == cand_a.id)
    c_b = next(c for c in cmp_data["candidates"] if c["user_id"] == cand_b.id)
    assert c_a["tests_passed_count"] == 2 and c_a["tests_readiness_percent"] == 100
    assert c_b["tests_passed_count"] == 0 and c_b["tests_readiness_percent"] == 0
    assert c_a["overall_fit_percent"] > c_b["overall_fit_percent"]

    # 5. Проверка статистики по психологическим/профессиональным тестам и RBAC
    psych_stats = client.get(
        "/hr/tests/statistics?test_type=psychological&attention_only=true",
        headers=auth_headers(manager),
    )
    assert psych_stats.status_code == 200
    ps_data = psych_stats.json()
    assert len(ps_data["tests"]) == 1
    assert ps_data["selected_test"]["passed_count"] == 1
    assert ps_data["selected_test"]["overdue_count"] == 1
    assert ps_data["selected_test"]["employees"][0]["user_id"] == cand_b.id  # отстающий первым

    # Руководитель не видит outsider из другого отдела
    mgr_prof_stats = client.get(f"/hr/tests/statistics?test_id={prof_id}", headers=auth_headers(manager)).json()
    mgr_prof_uids = {e["user_id"] for e in mgr_prof_stats["selected_test"]["employees"]}
    assert outsider.id not in mgr_prof_uids

    # Обычный сотрудник получает 403
    assert client.get("/hr/tests/statistics", headers=auth_headers(employee)).status_code == 403
    assert client.get(
        f"/hr/employees/compare?target_role_id={target_role['id']}&user_ids={cand_a.id},{cand_b.id}",
        headers=auth_headers(employee),
    ).status_code == 403
