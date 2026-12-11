from datetime import datetime, timedelta

from auth import get_password_hash
from database import Department, Policy, SEED_POLICIES, Task, User
from tests.conftest import auth_headers


def _make_user(db, *, username: str, email: str, role: str, department_id=None, department="", manager_id=None):
    user = User(
        first_name=username.capitalize(),
        last_name="Тестовый",
        name=f"{username.capitalize()} Тестовый",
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


def test_company_and_departments_crud_and_user_admin_fields(client, seeded_db):
    db = seeded_db["db"]
    admin = seeded_db["admin"]
    manager = seeded_db["manager"]
    employee = seeded_db["employee"]
    hr = _make_user(db, username="hr_user", email="hr_test@example.com", role="hr")

    # Только админ может менять настройки предприятия
    assert (
        client.put(
            "/admin/company",
            json={"name": "Завод №1", "industry": "Машиностроение"},
            headers=auth_headers(hr),
        ).status_code
        == 403
    )
    assert (
        client.put(
            "/admin/company",
            json={"name": "Завод №1", "industry": "Машиностроение"},
            headers=auth_headers(manager),
        ).status_code
        == 403
    )

    saved_company = client.put(
        "/admin/company",
        json={"name": "АО «ТехноПром»", "industry": "Металлургия"},
        headers=auth_headers(admin),
    )
    assert saved_company.status_code == 200
    assert saved_company.json()["name"] == "АО «ТехноПром»"
    assert saved_company.json()["industry"] == "Металлургия"

    get_company = client.get("/company", headers=auth_headers(employee))
    assert get_company.status_code == 200
    assert get_company.json()["name"] == "АО «ТехноПром»"

    # Создание подразделения с привязкой руководителя
    created_dept = client.post(
        "/admin/departments",
        json={"name": "Сборочный цех №1", "manager_id": manager.id},
        headers=auth_headers(admin),
    )
    assert created_dept.status_code == 201
    dept_id = created_dept.json()["id"]
    assert created_dept.json()["manager_id"] == manager.id

    # Дубликат без учёта регистра запрещён
    dup_dept = client.post(
        "/admin/departments",
        json={"name": "сборочный цех №1"},
        headers=auth_headers(admin),
    )
    assert dup_dept.status_code == 400

    # Админ создаёт сотрудника за 1 запрос сразу с ролью, отделом, должностью и руководителем
    created_hr = client.post(
        "/users",
        json={
            "first_name": "Елена",
            "last_name": "Козлова",
            "username": "elena_hr",
            "email": "elena_hr@example.com",
            "password": "Password123!",
            "role": "hr",
            "department_id": dept_id,
            "position": "HR-бизнес-партнёр",
            "manager_id": manager.id,
        },
        headers=auth_headers(admin),
    )
    assert created_hr.status_code == 201
    hr_body = created_hr.json()
    assert hr_body["role"] == "hr"
    assert hr_body["department_id"] == dept_id
    assert hr_body["department"] == "Сборочный цех №1"
    assert hr_body["position"] == "HR-бизнес-партнёр"
    assert hr_body["manager_id"] == manager.id

    # Публичная регистрация игнорирует привилегированную роль и создаёт обычного user
    reg = client.post(
        "/register",
        json={
            "first_name": "Павел",
            "last_name": "Орлов",
            "username": "pavel_reg",
            "email": "pavel_reg@example.com",
            "password": "Password123!",
            "role": "admin",
            "department_id": dept_id,
        },
    )
    assert reg.status_code == 201
    assert reg.json()["role"] == "user"
    assert reg.json()["department_id"] is None

    # Нельзя назначить пользователя руководителем самого себя
    self_mgr = client.put(
        f"/admin/users/{hr_body['id']}",
        json={"manager_id": hr_body["id"]},
        headers=auth_headers(admin),
    )
    assert self_mgr.status_code == 400

    # Переименование подразделения синхронизирует User.department у сотрудников
    renamed = client.put(
        f"/admin/departments/{dept_id}",
        json={"name": "Механосборочный цех №1"},
        headers=auth_headers(admin),
    )
    assert renamed.status_code == 200
    assert renamed.json()["employees_count"] == 1
    db.expire_all()
    refreshed = db.query(User).filter(User.id == hr_body["id"]).first()
    assert refreshed.department == "Механосборочный цех №1"

    # Удаление подразделения очищает department_id и department у сотрудников без FK-ошибок
    deleted_dept = client.delete(f"/admin/departments/{dept_id}", headers=auth_headers(admin))
    assert deleted_dept.status_code == 204
    db.expire_all()
    refreshed = db.query(User).filter(User.id == hr_body["id"]).first()
    assert refreshed.department_id is None
    assert refreshed.department == ""

    # Удаление руководителя, привязанного к отделу, также проходит без FK-ошибок
    dept2 = client.post(
        "/admin/departments",
        json={"name": "Служба качества", "manager_id": hr.id},
        headers=auth_headers(admin),
    ).json()
    assert client.delete(f"/admin/users/{hr.id}", headers=auth_headers(admin)).status_code == 204
    db.expire_all()
    assert db.query(Department).filter(Department.id == dept2["id"]).first().manager_id is None


def test_hr_role_access_mcp_analytics_and_manager_department_scope(client, seeded_db):
    db = seeded_db["db"]
    admin = seeded_db["admin"]
    manager = seeded_db["manager"]
    todo = seeded_db["statuses"]["todo"]

    hr = _make_user(db, username="hr_specialist", email="hr_spec@example.com", role="hr")

    # Создаём 2 отдела: один под руководством manager, второй — чужой
    own_dept = Department(name="Цех №1", manager_id=manager.id)
    other_dept = Department(name="Бухгалтерия", manager_id=None)
    db.add_all([own_dept, other_dept])
    db.flush()

    # Сотрудник в отделе руководителя (даже без прямого manager_id) и сотрудник из чужого отдела
    dept_worker = _make_user(
        db,
        username="worker_dept",
        email="worker_dept@example.com",
        role="user",
        department_id=own_dept.id,
        department=own_dept.name,
        manager_id=None,
    )
    other_worker = _make_user(
        db,
        username="worker_other",
        email="worker_other@example.com",
        role="user",
        department_id=other_dept.id,
        department=other_dept.name,
        manager_id=None,
    )
    db.add_all(
        [
            Task(
                user_id=dept_worker.id,
                status_id=todo.id,
                title="Задача цеха",
                due_date=datetime.utcnow() + timedelta(days=1),
            ),
            Task(
                user_id=other_worker.id,
                status_id=todo.id,
                title="Задача бухгалтерии",
                due_date=datetime.utcnow() + timedelta(days=1),
            ),
        ]
    )
    db.commit()

    # HR проходит ABAC mcp_access и получает доступ к MCP-чату и управлению Moodle-сервисами
    hr_login = client.post("/api/auth/login", json={"email": hr.email, "password": "Password123!"})
    assert hr_login.status_code == 200
    assert client.get("/api/mcp/chat/services").status_code == 200
    assert client.get("/api/manager/services").status_code == 200

    # HR видит всю компанию в HR-аналитике, а manager — только своих подчинённых и свои отделы
    hr_overview = client.get("/hr/analytics/overview", headers=auth_headers(hr))
    assert hr_overview.status_code == 200
    assert hr_overview.json()["meta"]["employee_count"] == 3  # seeded employee + dept_worker + other_worker

    mgr_overview = client.get("/hr/analytics/overview", headers=auth_headers(manager))
    assert mgr_overview.status_code == 200
    assert mgr_overview.json()["meta"]["employee_count"] == 2  # seeded employee (manager_id) + dept_worker (own_dept)

    # В фильтрах HR-аналитики возвращаются произвольные отделы из справочника БД
    hr_filters = client.get("/hr/analytics/filters", headers=auth_headers(hr))
    assert hr_filters.status_code == 200
    assert "Цех №1" in hr_filters.json()["departments"]
    assert "Бухгалтерия" in hr_filters.json()["departments"]

    # HR видит список соревнований (для рейтингов), но не имеет прав админа и создания соревнований
    assert client.get("/competitions", headers=auth_headers(hr)).status_code == 200
    assert client.get("/users", headers=auth_headers(hr)).status_code == 403
    assert (
        client.post(
            "/competitions",
            json={
                "title": "Запрещённое соревнование",
                "start_date": datetime.utcnow().isoformat(),
                "end_date": (datetime.utcnow() + timedelta(days=5)).isoformat(),
            },
            headers=auth_headers(hr),
        ).status_code
        == 403
    )

    # Проверяем, что сидовые политики MCP включают hr
    allow_mcp = db.query(Policy).filter(Policy.name == "allow-mcp-management").first()
    assert allow_mcp is not None
    assert "hr" in allow_mcp.condition["right"]
    assert any(p["name"] == "allow-mcp-management" and "hr" in p["condition"]["right"] for p in SEED_POLICIES)
    assert client.get("/users", headers=auth_headers(admin)).status_code == 200
