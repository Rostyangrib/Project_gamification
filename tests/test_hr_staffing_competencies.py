from datetime import date, datetime, timedelta, timezone

from auth import get_password_hash
from database import (
    Competency,
    CompetencyCriterion,
    Department,
    EmployeeCriterionRecord,
    MoodleCourseCache,
    MoodleEnrollment,
    StaffingRole,
    User,
)
from tests.conftest import auth_headers


def _make_user(db, *, username: str, email: str, role: str, department_id=None, department="", manager_id=None):
    user = User(
        first_name=username.capitalize(),
        last_name="Тестов",
        name=f"{username.capitalize()} Тестов",
        username=username,
        email=email,
        password_hash=get_password_hash("Password123!"),
        role=role,
        department_id=department_id,
        department=department,
        manager_id=manager_id,
        clearance_level=4 if role in ("admin", "hr", "manager") else 1,
        location="office",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_staffing_roles_permissions_crud_and_cascades(client, seeded_db):
    db = seeded_db["db"]
    admin = seeded_db["admin"]
    manager = seeded_db["manager"]
    employee = seeded_db["employee"]
    hr = _make_user(db, username="hr_mod2", email="hr_mod2@example.com", role="hr")

    dept = Department(name="Цех металлообработки", manager_id=manager.id)
    db.add(dept)
    db.commit()
    db.refresh(dept)

    # Права доступа: user -> 403, manager -> read-only, hr -> full CRUD
    assert client.get("/hr/staffing-roles", headers=auth_headers(employee)).status_code == 403
    assert client.get("/hr/competencies", headers=auth_headers(employee)).status_code == 403
    assert client.get("/hr/employees", headers=auth_headers(employee)).status_code == 403

    assert client.get("/hr/staffing-roles", headers=auth_headers(manager)).status_code == 200
    assert (
        client.post(
            "/hr/staffing-roles",
            json={"title": "Токарь", "department_id": dept.id, "headcount": 2},
            headers=auth_headers(manager),
        ).status_code
        == 403
    )

    # Валидация вилок ЗП и возраста
    assert (
        client.post(
            "/hr/staffing-roles",
            json={"title": "Токарь", "salary_min": 100000, "salary_max": 80000},
            headers=auth_headers(hr),
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/hr/staffing-roles",
            json={"title": "Токарь", "req_age_min": 50, "req_age_max": 30},
            headers=auth_headers(hr),
        ).status_code
        == 422
    )

    # Создаём компетенцию и привязываем к должности
    comp_resp = client.post(
        "/hr/competencies",
        json={
            "name": "Охрана труда",
            "grade_label": "Базовый",
            "category": "Безопасность",
            "rule_mode": "all_required",
            "criteria": [
                {"criterion_type": "document", "title": "Удостоверение по ОТ", "is_mandatory": True}
            ],
        },
        headers=auth_headers(hr),
    )
    assert comp_resp.status_code == 201
    comp_id = comp_resp.json()["id"]

    role_resp = client.post(
        "/hr/staffing-roles",
        json={
            "department_id": dept.id,
            "title": "Токарь",
            "headcount": 3,
            "salary_min": 75000,
            "salary_max": 95000,
            "responsibilities": "Токарная обработка деталей по чертежам",
            "req_gender": "male",
            "req_age_min": 18,
            "req_age_max": 55,
            "req_experience_years": 1.0,
            "req_education": "Среднее профессиональное",
            "competencies": [{"competency_id": comp_id, "is_required": True, "priority": 1}],
        },
        headers=auth_headers(hr),
    )
    assert role_resp.status_code == 201
    role_id = role_resp.json()["id"]
    assert role_resp.json()["vacancy_count"] == 3
    assert len(role_resp.json()["competencies"]) == 1

    # Назначаем должность сотруднику -> автоподстановка position и department
    upd_prof = client.put(
        f"/hr/employees/{employee.id}/profile",
        json={"staffing_role_id": role_id},
        headers=auth_headers(hr),
    )
    assert upd_prof.status_code == 200
    assert upd_prof.json()["position"] == "Токарь"

    # Переименование должности синхронизирует position, если она совпадала со старым title
    rename_resp = client.put(
        f"/hr/staffing-roles/{role_id}",
        json={"title": "Токарь-универсал"},
        headers=auth_headers(hr),
    )
    assert rename_resp.status_code == 200
    assert rename_resp.json()["filled_count"] == 1
    assert rename_resp.json()["vacancy_count"] == 2
    db.expire_all()
    assert db.query(User).filter(User.id == employee.id).first().position == "Токарь-универсал"

    # Удаление подразделения обнуляет StaffingRole.department_id без FK-ошибки
    assert client.delete(f"/admin/departments/{dept.id}", headers=auth_headers(admin)).status_code == 204
    db.expire_all()
    assert db.query(StaffingRole).filter(StaffingRole.id == role_id).first().department_id is None

    # Удаление должности обнуляет User.staffing_role_id
    assert client.delete(f"/hr/staffing-roles/{role_id}", headers=auth_headers(hr)).status_code == 204
    db.expire_all()
    assert db.query(User).filter(User.id == employee.id).first().staffing_role_id is None


def test_competency_rules_moodle_documents_and_record_preservation(client, seeded_db):
    db = seeded_db["db"]
    admin = seeded_db["admin"]
    manager = seeded_db["manager"]
    employee = seeded_db["employee"]
    hr = _make_user(db, username="hr_eval", email="hr_eval@example.com", role="hr")

    other_dept = Department(name="Отдел логистики", manager_id=None)
    db.add(other_dept)
    db.flush()
    outsider = _make_user(
        db,
        username="outsider_emp",
        email="outsider_emp@example.com",
        role="user",
        department_id=other_dept.id,
        department=other_dept.name,
        manager_id=None,
    )

    course = MoodleCourseCache(id=501, fullname="Безопасность на производстве", shortname="TB-501")
    db.add(course)
    db.commit()

    # Офлайн-каталог курсов Moodle не падает 502 и возвращает кэшированный курс
    moodle_cat = client.get("/hr/moodle-courses", headers=auth_headers(hr))
    assert moodle_cat.status_code == 200
    assert any(item["id"] == 501 for item in moodle_cat.json()["items"])

    # Валидация порога баллов > суммы опциональных условий
    bad_comp = client.post(
        "/hr/competencies",
        json={
            "name": "Токарь",
            "grade_label": "3 разряд",
            "rule_mode": "mandatory_and_points",
            "min_optional_points": 12,
            "criteria": [
                {"criterion_type": "project_task", "title": "Пробная деталь", "is_mandatory": False, "points": 5}
            ],
        },
        headers=auth_headers(hr),
    )
    assert bad_comp.status_code == 422

    # Создаём гибкую карточку: 2 обязательных (Moodle + документ) + 3 опциональных (4 + 4 + 2 = 10 б., порог 8 б.)
    comp_payload = {
        "name": "Токарь",
        "grade_label": "3 разряд",
        "category": "Производство",
        "rule_mode": "mandatory_and_points",
        "min_optional_points": 8,
        "min_optional_count": 2,
        "criteria": [
            {
                "criterion_type": "moodle_course",
                "title": "Курс по ТБ",
                "is_mandatory": True,
                "moodle_course_id": 501,
            },
            {
                "criterion_type": "document",
                "title": "Удостоверение токаря",
                "is_mandatory": True,
                "document_type_label": "Удостоверение",
            },
            {
                "criterion_type": "project_task",
                "title": "Изготовить вал по чертежу",
                "is_mandatory": False,
                "points": 4,
            },
            {
                "criterion_type": "experience",
                "title": "Стажировка на станке",
                "is_mandatory": False,
                "points": 4,
                "required_months": 3,
            },
            {
                "criterion_type": "project_task",
                "title": "Настройка резца",
                "is_mandatory": False,
                "points": 2,
            },
        ],
    }
    comp_resp = client.post("/hr/competencies", json=comp_payload, headers=auth_headers(hr))
    assert comp_resp.status_code == 201
    comp = comp_resp.json()
    comp_id = comp["id"]
    c_moodle, c_doc, c_proj1, c_exp, c_proj2 = comp["criteria"]
    assert c_moodle["moodle_course_name"] == "Безопасность на производстве"

    # Дубликат без учёта регистра кириллицы -> 400
    assert (
        client.post(
            "/hr/competencies",
            json={"name": "токарь", "grade_label": "3 РАЗРЯД", "rule_mode": "all_required", "criteria": []},
            headers=auth_headers(hr),
        ).status_code
        == 400
    )

    role_resp = client.post(
        "/hr/staffing-roles",
        json={
            "title": "Токарь 3 разряда",
            "headcount": 2,
            "req_gender": "male",
            "req_age_min": 18,
            "req_age_max": 50,
            "req_experience_years": 2.0,
            "req_education": "СПО",
            "competencies": [{"competency_id": comp_id, "is_required": True}],
        },
        headers=auth_headers(hr),
    )
    role_id = role_resp.json()["id"]

    # Обновляем кадровый профиль работника (запрет self-manager -> 400)
    assert (
        client.put(
            f"/hr/employees/{employee.id}/profile",
            json={"manager_id": employee.id},
            headers=auth_headers(hr),
        ).status_code
        == 400
    )

    prof = client.put(
        f"/hr/employees/{employee.id}/profile",
        json={
            "staffing_role_id": role_id,
            "gender": "male",
            "birth_date": "1995-05-10",
            "experience_years": 3.5,
            "education_level": "Среднее профессиональное",
            "hr_notes": "Готов к повышению разряда",
        },
        headers=auth_headers(hr),
    )
    assert prof.status_code == 200
    assert prof.json()["age"] is not None
    assert all(ch["status"] == "matched" for ch in prof.json()["formal_checks"])

    # 1. Проставляем завершение курса Moodle в moodle_enrollments -> критерий автоматически completed
    db.add(
        MoodleEnrollment(
            user_id=employee.id,
            course_id=501,
            status="completed",
            progress=100.0,
            completed_at=datetime.now(timezone.utc) - timedelta(days=1),
        )
    )
    db.commit()

    # 2. Добавляем просроченный документ (verified, но expires_at в прошлом) -> не засчитывает критерий document
    expired_doc = client.post(
        f"/hr/employees/{employee.id}/documents",
        json={
            "title": "Удостоверение токаря 3 разряда",
            "doc_type": "permit",
            "doc_number": "TK-101",
            "issued_at": "2020-01-01",
            "expires_at": "2022-01-01",
            "verification_status": "verified",
        },
        headers=auth_headers(hr),
    )
    assert expired_doc.status_code == 201
    doc_id = expired_doc.json()["id"]
    assert expired_doc.json()["effective_status"] == "expired"

    # Нельзя привязать чужой документ
    outsider_doc = client.post(
        f"/hr/employees/{outsider.id}/documents",
        json={"title": "Чужой диплом", "doc_type": "diploma", "verification_status": "verified"},
        headers=auth_headers(hr),
    ).json()
    assert (
        client.put(
            f"/hr/employees/{employee.id}/criteria/{c_doc['id']}",
            json={"status": "completed", "document_id": outsider_doc["id"]},
            headers=auth_headers(hr),
        ).status_code
        == 400
    )

    res_doc_expired = client.put(
        f"/hr/employees/{employee.id}/criteria/{c_doc['id']}",
        json={"status": "completed", "document_id": doc_id},
        headers=auth_headers(hr),
    )
    assert res_doc_expired.status_code == 200
    assert res_doc_expired.json()["status"] == "in_progress"
    doc_crit = next(c for c in res_doc_expired.json()["criteria"] if c["id"] == c_doc["id"])
    assert doc_crit["status"] == "in_progress"
    assert doc_crit["document_issue"]

    # 3. Продлеваем документ -> обязательные 2/2 закрыты, но опциональных 0 б. -> in_progress
    future_date = (date.today() + timedelta(days=365)).isoformat()
    client.put(
        f"/hr/employees/{employee.id}/documents/{doc_id}",
        json={"expires_at": future_date, "verification_status": "verified"},
        headers=auth_headers(hr),
    )
    # 4. Закрываем 1 опциональный (4 б.) -> всё ещё < 8 б. -> in_progress
    r1 = client.put(
        f"/hr/employees/{employee.id}/criteria/{c_proj1['id']}",
        json={"status": "completed", "notes": "Принял мастер"},
        headers=auth_headers(hr),
    ).json()
    assert r1["mandatory_done"] == 2
    assert r1["optional_points_earned"] == 4
    assert r1["status"] == "in_progress"

    # 5. Закрываем второй опциональный (ещё 4 б. = 8 б., 2 условия) -> reached!
    r2 = client.put(
        f"/hr/employees/{employee.id}/criteria/{c_exp['id']}",
        json={"status": "completed"},
        headers=auth_headers(hr),
    ).json()
    assert r2["status"] == "reached"
    assert r2["optional_points_earned"] == 8
    assert r2["strength_bonus_points"] == 0

    # 6. Закрываем третий опциональный (+2 б. = 10 б.) -> strength_bonus_points == 2
    r3 = client.put(
        f"/hr/employees/{employee.id}/criteria/{c_proj2['id']}",
        json={"status": "completed"},
        headers=auth_headers(hr),
    ).json()
    assert r3["status"] == "reached"
    assert r3["strength_bonus_points"] == 2

    # 7. Умное обновление компетенции с сохранением id критериев НЕ стирает employee_criterion_records!
    updated_criteria = [
        {
            "id": c["id"],
            "criterion_type": c["criterion_type"],
            "title": c["title"] + " (обновл.)" if c["id"] == c_proj1["id"] else c["title"],
            "is_mandatory": c["is_mandatory"],
            "points": c["points"],
            "moodle_course_id": c["moodle_course_id"],
            "required_months": c["required_months"],
            "document_type_label": c["document_type_label"],
        }
        for c in comp["criteria"]
    ]
    upd_comp = client.put(
        f"/hr/competencies/{comp_id}",
        json={"criteria": updated_criteria},
        headers=auth_headers(hr),
    )
    assert upd_comp.status_code == 200
    assert (
        db.query(EmployeeCriterionRecord)
        .filter(EmployeeCriterionRecord.user_id == employee.id, EmployeeCriterionRecord.criterion_id == c_proj1["id"])
        .first()
        is not None
    )

    # 8. Проверка скоупа видимости профилей: manager видит employee, но не outsider; employee видит только себя
    assert client.get(f"/hr/employees/{employee.id}/profile", headers=auth_headers(manager)).status_code == 200
    assert client.get(f"/hr/employees/{outsider.id}/profile", headers=auth_headers(manager)).status_code == 403
    assert client.get(f"/hr/employees/{employee.id}/profile", headers=auth_headers(employee)).status_code == 200
    assert client.get(f"/hr/employees/{outsider.id}/profile", headers=auth_headers(employee)).status_code == 403

    # Реестр сотрудников для HR показывает сводку компетенций и документов
    dir_resp = client.get("/hr/employees", headers=auth_headers(hr))
    assert dir_resp.status_code == 200
    emp_row = next(r for r in dir_resp.json() if r["id"] == employee.id)
    assert emp_row["competencies_reached"] == 1
    assert emp_row["competencies_total"] == 1
    assert emp_row["documents_verified"] == 1
    assert emp_row["moodle_completed_count"] == 1

    # Удаление HR-верификатора и сотрудника проходит без FK-ошибок
    assert client.delete(f"/admin/users/{hr.id}", headers=auth_headers(admin)).status_code == 204
    assert client.delete(f"/admin/users/{employee.id}", headers=auth_headers(admin)).status_code == 204


def test_employee_profile_includes_moodle_competencies_outside_staffing_role(client, seeded_db):
    db = seeded_db["db"]
    employee = seeded_db["employee"]
    competencies = []
    for course_id, course_status, progress in [
        (801, "completed", 100),
        (802, "in_progress", 35),
        (803, "enrolled", 0),
    ]:
        course_name = f"Курс {course_id}"
        db.add(MoodleCourseCache(id=course_id, fullname=course_name, shortname=f"C{course_id}"))
        db.flush()
        comp = Competency(
            name=f"Компетенция {course_id}",
            rule_mode="all_required",
            criteria=[CompetencyCriterion(
                criterion_type="moodle_course", title=course_name, moodle_course_id=course_id,
            )],
        )
        competencies.append(comp)
        db.add_all([comp, MoodleEnrollment(
            user_id=employee.id, course_id=course_id, status=course_status, progress=progress,
        )])
    db.commit()

    response = client.get(f"/hr/employees/{employee.id}/profile", headers=auth_headers(employee))

    assert response.status_code == 200
    result = {comp["competency_id"]: comp for comp in response.json()["competencies"]}
    assert result[competencies[0].id]["status"] == "reached"
    assert result[competencies[0].id]["is_required"] is None
    assert result[competencies[1].id]["status"] == "in_progress"
    assert result[competencies[1].id]["criteria"][0]["effective_source"] == "moodle"
    assert competencies[2].id not in result
    assert response.json()["summary"]["role_competencies_total"] == 0


def test_employee_document_file_upload_download_and_delete(client, seeded_db, tmp_path, monkeypatch):
    from urllib.parse import quote

    monkeypatch.setenv("HR_DOCUMENTS_DIR", str(tmp_path / "hr_docs"))
    db = seeded_db["db"]
    manager = seeded_db["manager"]
    employee = seeded_db["employee"]
    hr = _make_user(db, username="hr_files", email="hr_files@example.com", role="hr")
    outsider = _make_user(db, username="outsider_files", email="outsider_files@example.com", role="user")

    employee.manager_id = manager.id
    db.commit()

    created = client.post(
        f"/hr/employees/{employee.id}/documents",
        json={"title": "Диплом о высшем образовании", "doc_type": "diploma", "verification_status": "verified"},
        headers=auth_headers(hr),
    )
    assert created.status_code == 201
    doc_id = created.json()["id"]
    assert created.json()["has_file"] is False

    # Сотрудник без роли HR/Admin не может загружать файл
    sample_pdf = b"%PDF-1.4\n%test-document-binary\n%%EOF"
    forbidden_upload = client.post(
        f"/hr/employees/{employee.id}/documents/{doc_id}/file",
        content=sample_pdf,
        headers={
            **auth_headers(employee),
            "Content-Type": "application/pdf",
            "X-File-Name": quote("Диплом_Иванова.pdf"),
        },
    )
    assert forbidden_upload.status_code == 403

    # HR загружает файл
    uploaded = client.post(
        f"/hr/employees/{employee.id}/documents/{doc_id}/file",
        content=sample_pdf,
        headers={
            **auth_headers(hr),
            "Content-Type": "application/pdf",
            "X-File-Name": quote("Диплом_Иванова.pdf"),
        },
    )
    assert uploaded.status_code == 200
    body = uploaded.json()
    assert body["has_file"] is True
    assert body["file_name"] == "Диплом_Иванова.pdf"
    assert body["file_size"] == len(sample_pdf)

    # Скачивание доступно HR, руководителю и самому сотруднику, но не постороннему
    for actor in (hr, manager, employee):
        dl = client.get(f"/hr/employees/{employee.id}/documents/{doc_id}/file", headers=auth_headers(actor))
        assert dl.status_code == 200
        assert dl.content == sample_pdf

    assert (
        client.get(f"/hr/employees/{employee.id}/documents/{doc_id}/file", headers=auth_headers(outsider)).status_code
        == 403
    )

    # Удаление файла очищает метаданные и файл с диска
    removed = client.delete(f"/hr/employees/{employee.id}/documents/{doc_id}/file", headers=auth_headers(hr))
    assert removed.status_code == 200
    assert removed.json()["has_file"] is False
    assert removed.json()["file_name"] is None
    assert (
        client.get(f"/hr/employees/{employee.id}/documents/{doc_id}/file", headers=auth_headers(hr)).status_code
        == 404
    )


def test_staffing_role_candidates_filtering_and_ordering(client, seeded_db):
    db = seeded_db["db"]
    hr = _make_user(db, username="hr_cand", email="hr_cand@example.com", role="hr")
    dept = Department(name="Разработка")
    db.add(dept)
    db.commit()
    db.refresh(dept)

    role_resp = client.post(
        "/hr/staffing-roles",
        json={
            "title": "Senior Backend",
            "department_id": dept.id,
            "headcount": 2,
            "req_experience_years": 3,
            "req_education": "Высшее",
        },
        headers=auth_headers(hr),
    )
    assert role_resp.status_code == 201
    role_id = role_resp.json()["id"]

    already_assigned = _make_user(db, username="assigned_u", email="assigned@example.com", role="user", department_id=dept.id)
    already_assigned.staffing_role_id = role_id
    good_cand = _make_user(db, username="good_u", email="good@example.com", role="user", department_id=dept.id)
    good_cand.experience_years = 5.0
    good_cand.education_level = "Высшее техническое"
    bad_cand = _make_user(db, username="bad_u", email="bad@example.com", role="user", department_id=dept.id)
    bad_cand.experience_years = 1.0
    bad_cand.education_level = "Высшее"
    db.commit()

    resp = client.get(f"/hr/staffing-roles/{role_id}/candidates", headers=auth_headers(hr))
    assert resp.status_code == 200
    data = resp.json()
    assert data["has_formal_requirements"] is True
    by_id = {c["id"]: c for c in data["candidates"]}

    # Уже назначенный, admin, hr и manager не попадают в кандидаты (только обычные рабочие role="user")
    assert already_assigned.id not in by_id
    assert hr.id not in by_id
    assert seeded_db["admin"].id not in by_id
    assert seeded_db["manager"].id not in by_id

    # Подходящий кандидат имеет fits_criteria=True и идёт раньше неподходящего
    assert good_cand.id in by_id
    assert bad_cand.id in by_id
    assert by_id[good_cand.id]["fits_criteria"] is True
    assert by_id[good_cand.id]["all_formal_verified"] is True
    assert by_id[bad_cand.id]["fits_criteria"] is False
    assert "Стаж" in by_id[bad_cand.id]["mismatch_reasons"]

    order = [c["id"] for c in data["candidates"]]
    assert order.index(good_cand.id) < order.index(bad_cand.id)


