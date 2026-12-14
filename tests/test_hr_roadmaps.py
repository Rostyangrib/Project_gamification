"""Автотесты Модуля 3: автогенератор (сбалансированный каскад), запуск, синхронизация, RBAC и каскады."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from database import (
    Competency,
    CompetencyCriterion,
    Department,
    DevelopmentPlan,
    DevelopmentPlanItem,
    EmployeeCriterionRecord,
    MoodleCourseCache,
    MoodleEnrollment,
    StaffingRole,
    StaffingRoleCompetency,
    Task,
    TaskStatus,
    User,
)
from hr_competencies_service import evaluate_role_gap
from hr_roadmap_service import build_roadmap_draft_items
from tests.conftest import auth_headers
from tests.test_hr_staffing_competencies import _make_user


def test_balanced_cascade_algorithm_dedup_optional_and_progress():
    start = date(2026, 3, 1)

    c_doc = CompetencyCriterion(
        id=1, criterion_type="document", title="Допуск к работе", is_mandatory=True, target_duration_days=5
    )
    c_safety1 = CompetencyCriterion(
        id=2, criterion_type="moodle_course", title="Инструктаж по ТБ", is_mandatory=True,
        moodle_course_id=101, moodle_course_name="Инструктаж по ТБ", target_duration_days=6,
    )
    c_safety2 = CompetencyCriterion(
        id=3, criterion_type="moodle_course", title="Пожарная безопасность", is_mandatory=True,
        moodle_course_id=102, moodle_course_name="Пожарная безопасность", target_duration_days=4,
    )
    # Обычные курсы: 4 штуки (один на 50% прогрессе, и один дедуплицируется из второй компетенции)
    c_th1 = CompetencyCriterion(
        id=4, criterion_type="moodle_course", title="Теория ЧПУ (50%)", is_mandatory=True,
        moodle_course_id=201, moodle_course_name="Теория ЧПУ", target_duration_days=14,
    )
    c_th2 = CompetencyCriterion(
        id=5, criterion_type="moodle_course", title="Чтение чертежей", is_mandatory=True,
        moodle_course_id=202, moodle_course_name="Чтение чертежей", target_duration_days=10,
    )
    c_th3 = CompetencyCriterion(
        id=6, criterion_type="moodle_course", title="Допуски и посадки", is_mandatory=True,
        moodle_course_id=203, moodle_course_name="Допуски и посадки", target_duration_days=8,
    )
    c_th4 = CompetencyCriterion(
        id=7, criterion_type="moodle_course", title="Режущий инструмент", is_mandatory=True,
        moodle_course_id=204, moodle_course_name="Режущий инструмент", target_duration_days=6,
    )
    # Дублирующий курс moodle_course_id=202 во второй компетенции
    c_th2_dup = CompetencyCriterion(
        id=8, criterion_type="moodle_course", title="Чертежи (повторный курс)", is_mandatory=True,
        moodle_course_id=202, moodle_course_name="Чтение чертежей", target_duration_days=10,
    )
    c_prac = CompetencyCriterion(
        id=9, criterion_type="project_task", title="Изготовить тестовую деталь", is_mandatory=True,
        target_duration_days=10,
    )
    c_exp = CompetencyCriterion(
        id=10, criterion_type="experience", title="Стажировка у наставника", is_mandatory=True,
        required_months=1,
    )

    # Опциональные критерии для балльной компетенции: нужно 6 б. и 2 условия
    opt_in_prog = CompetencyCriterion(
        id=11, criterion_type="project_task", title="Опция уже начата", is_mandatory=False,
        points=3, target_duration_days=12,
    )
    opt_eff = CompetencyCriterion(
        id=12, criterion_type="document", title="Быстрый сертификат", is_mandatory=False,
        points=4, target_duration_days=4,
    )
    opt_slow = CompetencyCriterion(
        id=13, criterion_type="experience", title="Долгий опыт", is_mandatory=False,
        points=2, target_duration_days=30,
    )

    comp_main = Competency(
        id=1, name="Токарная обработка", grade_label="3 разряд", category="Производство",
        rule_mode="all_required",
        criteria=[c_doc, c_safety1, c_safety2, c_th1, c_th2, c_th3, c_th4, c_prac, c_exp],
    )
    comp_dup = Competency(
        id=2, name="Инженерная графика", grade_label="", category="Теория",
        rule_mode="mandatory_and_points", min_optional_points=6, min_optional_count=2,
        criteria=[c_th2_dup, opt_in_prog, opt_eff, opt_slow],
    )
    role = StaffingRole(
        id=1, title="Токарь",
        role_competencies=[
            StaffingRoleCompetency(competency=comp_main, is_required=True),
            StaffingRoleCompetency(competency=comp_dup, is_required=True),
        ],
    )
    user = User(id=1, first_name="Иван", last_name="Петров", name="Иван Петров")
    records = {11: EmployeeCriterionRecord(criterion_id=11, status="in_progress")}
    enrollments = {201: MoodleEnrollment(course_id=201, status="in_progress", progress=50.0)}

    gap_eval = evaluate_role_gap(role, user, records, enrollments, {}, today=start)
    result = build_roadmap_draft_items(gap_eval, role, start, default_mentor_id=99)
    items = result["items"]

    by_cid = {it["criterion_id"]: it for it in items}

    # 1. Документы и ТБ стартуют параллельно с start_date
    assert by_cid[1]["phase"] == "documents"
    assert by_cid[1]["planned_start_at"] == start
    assert by_cid[1]["due_date"] == start + timedelta(days=5)

    assert by_cid[2]["phase"] == "theory" and by_cid[2]["is_safety"] is True
    assert by_cid[3]["phase"] == "theory" and by_cid[3]["is_safety"] is True
    assert by_cid[2]["planned_start_at"] == start
    assert by_cid[3]["planned_start_at"] == start
    safety_end = max(by_cid[2]["due_date"], by_cid[3]["due_date"])
    assert safety_end == start + timedelta(days=6)

    # 2. Дедупликация курса 202: только 1 шаг, extra_criterion_ids=[8], обе компетенции в competency_name
    course_202_items = [it for it in items if it["moodle_course_id"] == 202]
    assert len(course_202_items) == 1
    assert course_202_items[0]["criterion_id"] == 5
    assert course_202_items[0]["extra_criterion_ids"] == [8]
    assert "Токарная обработка" in course_202_items[0]["competency_name"]
    assert "Инженерная графика" in course_202_items[0]["competency_name"]

    # 3. Пропорциональное сокращение курса 201 (14 дн. * 0.5 = 7 дн.)
    assert (by_cid[4]["due_date"] - by_cid[4]["planned_start_at"]).days == 7

    # 4. Обычная теория стартует после safety_end и не превышает 2 параллельных курса
    regular_theory = [it for it in items if it["phase"] == "theory" and not it["is_safety"]]
    assert len(regular_theory) == 4
    assert all(it["planned_start_at"] >= safety_end for it in regular_theory)
    # Проверяем максимальную параллельность по дням
    min_d = min(it["planned_start_at"] for it in regular_theory)
    max_d = max(it["due_date"] for it in regular_theory)
    cur = min_d
    while cur < max_d:
        active_on_day = sum(1 for it in regular_theory if it["planned_start_at"] <= cur < it["due_date"])
        assert active_on_day <= 2
        cur += timedelta(days=1)

    # 5. Автоподбор опциональных: выбраны in_progress (id=11, 3б) и быстрый сертификат (id=12, 4б), а не долгий опыт (id=13)
    assert 11 in by_cid and 12 in by_cid and 13 not in by_cid
    assert by_cid[11]["is_mandatory"] is False
    assert by_cid[12]["is_mandatory"] is False
    assert len(result["optional_choices"]) == 1
    selected_opts = {o["criterion_id"] for o in result["optional_choices"][0]["options"] if o["selected"]}
    assert selected_opts == {11, 12}

    # 6. Практика после max(docs_end, theory_end), наставничество после практики, mentor_id проставлен
    docs_end = max(it["due_date"] for it in items if it["phase"] == "documents")
    theory_end = max(it["due_date"] for it in items if it["phase"] == "theory")
    practice_items = [it for it in items if it["phase"] == "practice"]
    mentor_items = [it for it in items if it["phase"] == "mentorship"]
    assert practice_items[0]["planned_start_at"] >= max(docs_end, theory_end)
    assert practice_items[1]["planned_start_at"] == practice_items[0]["due_date"]
    assert all(it["mentor_id"] == 99 for it in practice_items + mentor_items)
    assert mentor_items[0]["planned_start_at"] == practice_items[-1]["due_date"]
    assert (mentor_items[0]["due_date"] - mentor_items[0]["planned_start_at"]).days == 30


def _seed_roadmap_fixture(db, seeded_db):
    manager = seeded_db["manager"]
    employee = seeded_db["employee"]

    dept = Department(name="Цех №1", manager_id=manager.id)
    other_dept = Department(name="Цех №2")
    db.add_all([dept, other_dept])
    db.flush()

    hr = _make_user(db, username="roadmap_hr", email="roadmap_hr@example.com", role="hr")
    outsider = _make_user(
        db, username="outsider_u", email="outsider_u@example.com", role="user", department_id=other_dept.id
    )
    candidate = _make_user(
        db, username="cand_u", email="cand_u@example.com", role="user", department_id=dept.id, manager_id=manager.id
    )

    course = MoodleCourseCache(id=501, fullname="Безопасность на производстве", shortname="TB-1")
    db.add(course)
    db.flush()

    c_doc = CompetencyCriterion(
        criterion_type="document", title="Медсправка формы 086", is_mandatory=True, target_duration_days=5
    )
    c_course = CompetencyCriterion(
        criterion_type="moodle_course", title="Курс ТБ", is_mandatory=True,
        moodle_course_id=course.id, moodle_course_name=course.fullname, target_duration_days=7,
    )
    c_task = CompetencyCriterion(
        criterion_type="project_task", title="Сборка узла А-12", is_mandatory=True,
        points=4, target_duration_days=10,
    )
    c_exp = CompetencyCriterion(
        criterion_type="experience", title="Стажировка на станке", is_mandatory=True,
        target_duration_days=14,
    )
    comp = Competency(
        name="Слесарная подготовка", grade_label="2 разряд", category="Производство",
        rule_mode="all_required", criteria=[c_doc, c_course, c_task, c_exp],
    )
    role = StaffingRole(
        title="Слесарь-сборщик",
        department_id=dept.id,
        headcount=3,
        responsibilities="Сборка и проверка узлов",
        role_competencies=[StaffingRoleCompetency(competency=comp, is_required=True)],
    )
    db.add(role)
    db.commit()
    db.refresh(role)
    db.refresh(comp)
    return {
        "dept": dept,
        "other_dept": other_dept,
        "hr": hr,
        "manager": manager,
        "employee": employee,
        "candidate": candidate,
        "outsider": outsider,
        "course": course,
        "comp": comp,
        "role": role,
    }


def test_draft_activation_assignment_and_two_way_sync(client, seeded_db):
    db = seeded_db["db"]
    fx = _seed_roadmap_fixture(db, seeded_db)
    hr, manager, candidate, role = fx["hr"], fx["manager"], fx["candidate"], fx["role"]

    # 1. Предпросмотр не пишет в БД
    prev = client.post(
        "/hr/roadmaps/preview",
        headers=auth_headers(hr),
        json={"user_id": candidate.id, "target_role_id": role.id, "start_date": "2026-04-01"},
    )
    assert prev.status_code == 200, prev.text
    prev_data = prev.json()
    assert len(prev_data["items"]) == 4
    assert prev_data["existing_plan"] is None
    assert db.query(DevelopmentPlan).count() == 0

    # 2. Создание черновика для кандидата НЕ меняет staffing_role_id
    created = client.post(
        "/hr/roadmaps",
        headers=auth_headers(hr),
        json={"user_id": candidate.id, "target_role_id": role.id, "start_date": "2026-04-01"},
    )
    assert created.status_code == 201, created.text
    plan = created.json()
    plan_id = plan["id"]
    assert plan["status"] == "draft"
    db.refresh(candidate)
    assert candidate.staffing_role_id is None

    # Gap-matrix показывает черновик
    gm = client.get(f"/hr/staffing-roles/{role.id}/gap-matrix", headers=auth_headers(hr))
    assert gm.status_code == 200
    cand_row = next(r for r in gm.json()["rows"] if r["user_id"] == candidate.id)
    assert cand_row["roadmap"]["id"] == plan_id
    assert cand_row["roadmap"]["status"] == "draft"

    # Сотрудник не видит черновик в /roadmap/my и получает 403 при прямом чтении
    my_draft = client.get("/roadmap/my", headers=auth_headers(candidate))
    assert my_draft.status_code == 200
    assert my_draft.json()["active_plan"] is None
    assert my_draft.json()["completed_plans"] == []
    assert client.get(f"/hr/roadmaps/{plan_id}", headers=auth_headers(candidate)).status_code == 403

    # 3. Активация маршрута: автоназначение на должность, создание Task и MoodleEnrollment
    act = client.post(
        f"/hr/roadmaps/{plan_id}/activate",
        headers=auth_headers(hr),
        json={"create_tasks": True, "enrol_moodle": True, "assign_to_role": True, "send_email": False},
    )
    assert act.status_code == 200, act.text
    act_data = act.json()
    assert act_data["status"] == "active"
    assert act_data["activation_report"]["assigned_to_role"] is True
    assert act_data["activation_report"]["tasks_created"] == 1
    assert act_data["activation_report"]["moodle_enrolled"] == 1

    db.refresh(candidate)
    assert candidate.staffing_role_id == role.id
    assert candidate.position == role.title
    assert candidate.department_id == role.department_id

    task_item = next(it for it in act_data["items"] if it["item_type"] == "project_task")
    doc_item = next(it for it in act_data["items"] if it["item_type"] == "document")
    course_item = next(it for it in act_data["items"] if it["item_type"] == "moodle_course")
    exp_item = next(it for it in act_data["items"] if it["item_type"] == "experience")
    assert task_item["linked_task_id"] is not None

    # GET /tasks/{id}: доступен владельцу, HR и руководителю, но закрыт чужому сотруднику
    tid = task_item["linked_task_id"]
    assert client.get(f"/tasks/{tid}", headers=auth_headers(candidate)).status_code == 200
    assert client.get(f"/tasks/{tid}", headers=auth_headers(hr)).status_code == 200
    assert client.get(f"/tasks/{tid}", headers=auth_headers(manager)).status_code == 200
    assert client.get(f"/tasks/{tid}", headers=auth_headers(fx["outsider"])).status_code == 403

    enr = db.query(MoodleEnrollment).filter_by(user_id=candidate.id, course_id=fx["course"].id).first()
    assert enr is not None and enr.mandatory is True

    # 4. Двусторонняя синхронизация через подтверждение задачи руководителем
    hold_status = db.query(TaskStatus).filter_by(code="hold done").first()
    linked_task = db.query(Task).filter_by(id=task_item["linked_task_id"]).first()
    linked_task.status_id = hold_status.id
    db.commit()

    confirm_resp = client.put(f"/manager/tasks/{linked_task.id}/confirm", headers=auth_headers(manager))
    assert confirm_resp.status_code == 200, confirm_resp.text

    # Проверяем, что шаг закрылся и создался EmployeeCriterionRecord
    refreshed_item = db.query(DevelopmentPlanItem).filter_by(id=task_item["id"]).first()
    assert refreshed_item.status == "completed"
    rec = db.query(EmployeeCriterionRecord).filter_by(
        user_id=candidate.id, criterion_id=task_item["criterion_id"]
    ).first()
    assert rec is not None and rec.status == "completed" and rec.source_type == "task"

    # 5. Завершение MoodleEnrollment закрывает шаг курса при чтении плана
    enr.status = "completed"
    enr.progress = 100.0
    enr.completed_at = datetime.now(timezone.utc)
    db.commit()

    my_active = client.get("/roadmap/my", headers=auth_headers(candidate))
    assert my_active.status_code == 200
    my_plan = my_active.json()["active_plan"]
    assert my_plan is not None and my_plan["id"] == plan_id
    my_course_item = next(it for it in my_plan["items"] if it["id"] == course_item["id"])
    assert my_course_item["status"] == "completed"
    assert my_active.json()["role_requirements"]["title"] == role.title

    # 6. Закрываем оставшиеся шаги (опыт — руководителем, документ — HR) -> план переходит в completed
    p_exp = client.patch(
        f"/hr/roadmaps/{plan_id}/items/{exp_item['id']}",
        headers=auth_headers(manager),
        json={"status": "completed", "due_date": "2026-05-20"},
    )
    assert p_exp.status_code == 200, p_exp.text
    assert p_exp.json()["status"] == "active"

    p_doc = client.patch(
        f"/hr/roadmaps/{plan_id}/items/{doc_item['id']}",
        headers=auth_headers(hr),
        json={"status": "completed"},
    )
    assert p_doc.status_code == 200, p_doc.text
    assert p_doc.json()["status"] == "completed"
    assert p_doc.json()["completed_at"] is not None

    # Откат шага возвращает план в active
    p_revert = client.patch(
        f"/hr/roadmaps/{plan_id}/items/{doc_item['id']}",
        headers=auth_headers(hr),
        json={"status": "pending"},
    )
    assert p_revert.status_code == 200
    assert p_revert.json()["status"] == "active"

    # 7. Повторная активация нового плана на ту же роль архивирует старый active план
    second_draft = client.post(
        "/hr/roadmaps",
        headers=auth_headers(hr),
        json={"user_id": candidate.id, "target_role_id": role.id, "start_date": "2026-06-01"},
    )
    assert second_draft.status_code == 201
    second_id = second_draft.json()["id"]
    act2 = client.post(
        f"/hr/roadmaps/{second_id}/activate",
        headers=auth_headers(hr),
        json={"create_tasks": False, "enrol_moodle": False, "assign_to_role": True, "send_email": False},
    )
    assert act2.status_code == 200
    old_plan = db.query(DevelopmentPlan).filter_by(id=plan_id).first()
    assert old_plan.status == "archived"


def test_rbac_all_four_roles(client, seeded_db):
    db = seeded_db["db"]
    fx = _seed_roadmap_fixture(db, seeded_db)
    hr, manager, candidate, outsider, role = fx["hr"], fx["manager"], fx["candidate"], fx["outsider"], fx["role"]

    # Создаём и активируем планы для своего (candidate) и чужого (outsider)
    p1 = client.post(
        "/hr/roadmaps",
        headers=auth_headers(hr),
        json={"user_id": candidate.id, "target_role_id": role.id, "start_date": "2026-04-01"},
    ).json()
    p1 = client.post(
        f"/hr/roadmaps/{p1['id']}/activate",
        headers=auth_headers(hr),
        json={"create_tasks": False, "enrol_moodle": False, "assign_to_role": False, "send_email": False},
    ).json()

    p2 = client.post(
        "/hr/roadmaps",
        headers=auth_headers(hr),
        json={"user_id": outsider.id, "target_role_id": role.id, "start_date": "2026-04-01"},
    ).json()
    p2 = client.post(
        f"/hr/roadmaps/{p2['id']}/activate",
        headers=auth_headers(hr),
        json={"create_tasks": False, "enrol_moodle": False, "assign_to_role": False, "send_email": False},
    ).json()

    # user -> 403 на /hr/roadmaps*
    assert client.get("/hr/roadmaps", headers=auth_headers(candidate)).status_code == 403
    assert client.post(
        "/hr/roadmaps", headers=auth_headers(candidate), json={"user_id": candidate.id, "target_role_id": role.id}
    ).status_code == 403
    assert client.get(f"/hr/roadmaps/{p2['id']}", headers=auth_headers(candidate)).status_code == 403
    assert client.get(f"/hr/roadmaps/{p1['id']}", headers=auth_headers(candidate)).status_code == 200

    # manager -> видит только свой отдел
    mgr_list = client.get("/hr/roadmaps", headers=auth_headers(manager))
    assert mgr_list.status_code == 200
    mgr_plan_ids = {p["id"] for p in mgr_list.json()}
    assert p1["id"] in mgr_plan_ids
    assert p2["id"] not in mgr_plan_ids
    assert client.get(f"/hr/roadmaps/{p2['id']}", headers=auth_headers(manager)).status_code == 403

    # manager -> 403 на создание и активацию
    assert client.post(
        "/hr/roadmaps", headers=auth_headers(manager), json={"user_id": candidate.id, "target_role_id": role.id}
    ).status_code == 403
    assert client.post(f"/hr/roadmaps/{p1['id']}/activate", headers=auth_headers(manager)).status_code == 403

    # manager -> может менять due_date на любом шаге своего, и подтверждать project_task/experience,
    # но получает 403 при попытке подтвердить document
    doc_item = next(it for it in p1["items"] if it["item_type"] == "document")
    task_item = next(it for it in p1["items"] if it["item_type"] == "project_task")

    assert client.patch(
        f"/hr/roadmaps/{p1['id']}/items/{doc_item['id']}",
        headers=auth_headers(manager),
        json={"due_date": "2026-04-20"},
    ).status_code == 200

    doc_confirm = client.patch(
        f"/hr/roadmaps/{p1['id']}/items/{doc_item['id']}",
        headers=auth_headers(manager),
        json={"status": "completed"},
    )
    assert doc_confirm.status_code == 403
    assert "HR" in doc_confirm.json()["detail"]

    task_confirm = client.patch(
        f"/hr/roadmaps/{p1['id']}/items/{task_item['id']}",
        headers=auth_headers(manager),
        json={"status": "completed"},
    )
    assert task_confirm.status_code == 200

    # manager -> 403 на шаг чужого отдела
    p2_task = next(it for it in p2["items"] if it["item_type"] == "project_task")
    assert client.patch(
        f"/hr/roadmaps/{p2['id']}/items/{p2_task['id']}",
        headers=auth_headers(manager),
        json={"due_date": "2026-05-01"},
    ).status_code == 403


def test_cascade_deletes_under_sqlite_foreign_keys(client, seeded_db):
    db = seeded_db["db"]
    admin = seeded_db["admin"]
    fx = _seed_roadmap_fixture(db, seeded_db)
    hr, candidate, role, comp = fx["hr"], fx["candidate"], fx["role"], fx["comp"]

    plan = client.post(
        "/hr/roadmaps",
        headers=auth_headers(hr),
        json={"user_id": candidate.id, "target_role_id": role.id, "start_date": "2026-04-01"},
    ).json()
    plan = client.post(
        f"/hr/roadmaps/{plan['id']}/activate",
        headers=auth_headers(hr),
        json={"create_tasks": True, "enrol_moodle": True, "assign_to_role": True, "send_email": False},
    ).json()

    task_item = next(it for it in plan["items"] if it["item_type"] == "project_task")
    task_id = task_item["linked_task_id"]
    assert task_id is not None

    # 1. Удаление связанной задачи
    assert client.delete(f"/tasks/{task_id}", headers=auth_headers(candidate)).status_code == 204
    db.expire_all()
    assert db.query(DevelopmentPlanItem).filter_by(id=task_item["id"]).first().linked_task_id is None

    # 2. Удаление компетенции
    assert client.delete(f"/hr/competencies/{comp.id}", headers=auth_headers(hr)).status_code == 204
    db.expire_all()
    assert db.query(DevelopmentPlanItem).filter_by(id=task_item["id"]).first().competency_id is None

    # 3. Удаление штатной должности (снапшот target_role_title остаётся)
    assert client.delete(f"/hr/staffing-roles/{role.id}", headers=auth_headers(hr)).status_code == 204
    db.expire_all()
    stored_plan = db.query(DevelopmentPlan).filter_by(id=plan["id"]).first()
    assert stored_plan is not None
    assert stored_plan.target_role_id is None
    assert stored_plan.target_role_title == "Слесарь-сборщик"

    # 4. Удаление пользователя
    assert client.delete(f"/admin/users/{candidate.id}", headers=auth_headers(admin)).status_code == 204
    db.expire_all()
    assert db.query(DevelopmentPlan).filter_by(id=plan["id"]).first() is None


def test_roadmap_tasks_ai_evaluation_auto_manual_add_and_patch(client, seeded_db, monkeypatch):
    import routes_chat
    import routes_hr_roadmaps

    db = seeded_db["db"]
    fx = _seed_roadmap_fixture(db, seeded_db)
    hr, candidate, role = fx["hr"], fx["candidate"], fx["role"]

    mock_analysis = {
        "estimated_points": 42,
        "features": {
            "active_minutes": 180,
            "stage_count": 3,
            "novelty_points": 10,
            "dependency_count": 1,
            "risk_points": 15,
        },
        "breakdown": {
            "effort": 3,
            "stages": 4,
            "novelty": 10,
            "dependencies": 4,
            "risk": 15,
        },
        "explanation": "Практическая сборка с проверкой узла и несколькими этапами.",
        "model_used": "GigaChat-3-Ultra",
        "confidence": 0.92,
    }
    monkeypatch.setattr(routes_hr_roadmaps, "analyze_task", lambda title, description="": dict(mock_analysis))
    monkeypatch.setattr(routes_chat, "analyze_task", lambda title, description="": dict(mock_analysis))

    # 1. Автоматическая AI-оценка при активации черновика без предварительного task_assessments
    draft = client.post(
        "/hr/roadmaps",
        headers=auth_headers(hr),
        json={"user_id": candidate.id, "target_role_id": role.id, "start_date": "2026-04-01"},
    ).json()
    act = client.post(
        f"/hr/roadmaps/{draft['id']}/activate",
        headers=auth_headers(hr),
        json={"create_tasks": True, "enrol_moodle": False, "assign_to_role": False, "send_email": False},
    )
    assert act.status_code == 200, act.text
    act_data = act.json()
    assert act_data["activation_report"]["task_warnings"] == []
    task_item = next(it for it in act_data["items"] if it["item_type"] == "project_task")
    assert task_item["linked_task_id"] is not None
    assert task_item["linked_task_estimated_points"] == 42
    assert task_item["linked_task_ai_analysis"]["model_used"] == "GigaChat-3-Ultra"

    linked_task = db.query(Task).filter_by(id=task_item["linked_task_id"]).first()
    assert linked_task.estimated_points == 42
    assert linked_task.ai_analysis_metadata["breakdown"]["risk"] == 15

    # 2. HR имеет доступ к /manager/tasks/assessment и может скорректировать баллы при добавлении шага в активную карту
    new_title = "Настроить стенд контроля качества"
    new_desc = f"Проверить датчики\nКарта развития: {act_data['title']}"
    preview = client.post(
        "/manager/tasks/assessment",
        headers=auth_headers(hr),
        json={"title": new_title, "description": new_desc},
    )
    assert preview.status_code == 200, preview.text
    token = preview.json()["token"]

    # Без причины при изменении баллов -> 400
    bad_add = client.post(
        f"/hr/roadmaps/{draft['id']}/items",
        headers=auth_headers(hr),
        json={
            "item_type": "project_task",
            "title": new_title,
            "description": "Проверить датчики",
            "planned_start_at": "2026-04-10",
            "due_date": "2026-04-20",
            "assessment": {
                "title": new_title,
                "description": new_desc,
                "token": token,
                "points": 55,
                "reason": "",
            },
        },
    )
    assert bad_add.status_code == 400

    # С причиной корректировки -> создаётся шаг и связанная задача с 55 баллами и причиной
    good_add = client.post(
        f"/hr/roadmaps/{draft['id']}/items",
        headers=auth_headers(hr),
        json={
            "item_type": "project_task",
            "title": new_title,
            "description": "Проверить датчики",
            "planned_start_at": "2026-04-10",
            "due_date": "2026-04-20",
            "assessment": {
                "title": new_title,
                "description": new_desc,
                "token": token,
                "points": 55,
                "reason": "Дополнительные требования к калибровке оборудования",
            },
        },
    )
    assert good_add.status_code == 201, good_add.text
    added_item = next(it for it in good_add.json()["items"] if it["title"] == new_title)
    assert added_item["linked_task_id"] is not None
    assert added_item["linked_task_estimated_points"] == 55
    assert added_item["linked_task_points_adjustment_reason"] == "Дополнительные требования к калибровке оборудования"

    # 3. Переоценка существующей связанной задачи через PATCH
    patch_resp = client.patch(
        f"/hr/roadmaps/{draft['id']}/items/{added_item['id']}",
        headers=auth_headers(hr),
        json={
            "assessment": {
                "title": new_title,
                "description": new_desc,
                "token": token,
                "points": 42,
                "reason": "",
            },
        },
    )
    assert patch_resp.status_code == 200, patch_resp.text
    patched_item = next(it for it in patch_resp.json()["items"] if it["id"] == added_item["id"])
    assert patched_item["linked_task_estimated_points"] == 42
    assert patched_item["linked_task_points_adjustment_reason"] is None


def test_roadmap_activation_falls_back_when_ai_unavailable(client, seeded_db, monkeypatch):
    import routes_hr_roadmaps
    from ml.ai_analyzer import YandexAPIError

    db = seeded_db["db"]
    fx = _seed_roadmap_fixture(db, seeded_db)
    hr, candidate, role = fx["hr"], fx["candidate"], fx["role"]

    def _boom(title, description=""):
        raise YandexAPIError("Сервис недоступен")

    monkeypatch.setattr(routes_hr_roadmaps, "analyze_task", _boom)

    draft = client.post(
        "/hr/roadmaps",
        headers=auth_headers(hr),
        json={"user_id": candidate.id, "target_role_id": role.id, "start_date": "2026-04-01"},
    ).json()
    act = client.post(
        f"/hr/roadmaps/{draft['id']}/activate",
        headers=auth_headers(hr),
        json={"create_tasks": True, "enrol_moodle": False, "assign_to_role": False, "send_email": False},
    )
    assert act.status_code == 200, act.text
    data = act.json()
    assert len(data["activation_report"]["task_warnings"]) == 1
    task_item = next(it for it in data["items"] if it["item_type"] == "project_task")
    # c_task.points == 4 -> fallback max(10, 4*5) == 20
    assert task_item["linked_task_estimated_points"] == 20
    assert task_item["linked_task_ai_analysis"]["model_used"] == "fallback"
