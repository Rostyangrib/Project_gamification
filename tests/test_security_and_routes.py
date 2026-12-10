from datetime import datetime, timedelta

from database import AuditLog, HrSignal, HrSignalEvent, Participant, Tag, Task, TaskReview, TaskStatusHistory, TaskTag
from tests.conftest import auth_headers


def test_health_and_frontend_guardrails(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}

    # Unknown /api/* must return 404, never 200 index.html
    assert client.get("/api/definitely-missing-endpoint").status_code == 404
    # Traversal outside frontend/dist must never succeed
    assert client.get("/..%2Fmain.py").status_code == 404


def test_pending_tasks_counts_not_shadowed_by_competition_id(client, seeded_db):
    manager = seeded_db["manager"]
    employee = seeded_db["employee"]
    comp = seeded_db["competition"]
    hold_status = seeded_db["statuses"]["hold done"]
    db = seeded_db["db"]

    db.add(
        Task(
            user_id=employee.id,
            competition_id=comp.id,
            status_id=hold_status.id,
            title="На проверке",
            estimated_points=20,
            due_date=datetime.utcnow() + timedelta(days=2),
        )
    )
    db.commit()

    resp = client.get("/competitions/pending-tasks-counts", headers=auth_headers(manager))
    assert resp.status_code == 200
    assert resp.json() == [{"competition_id": comp.id, "pending_count": 1}]


def test_security_controls_on_previously_open_endpoints(client, seeded_db):
    admin = seeded_db["admin"]
    employee = seeded_db["employee"]
    comp = seeded_db["competition"]
    reward_type = seeded_db["reward_type"]

    user_payload = {
        "first_name": "New",
        "last_name": "User",
        "username": "new_user_1",
        "email": "new1@example.com",
        "password": "Password123!",
    }
    # POST /users requires admin
    assert client.post("/users", json=user_payload).status_code == 401
    assert client.post("/users", json=user_payload, headers=auth_headers(employee)).status_code == 403
    created = client.post("/users", json=user_payload, headers=auth_headers(admin))
    assert created.status_code == 201

    # POST /tags requires authentication
    assert client.post("/tags", json={"name": "AnonTag"}).status_code == 401
    assert client.post("/tags", json={"name": "AuthTag"}, headers=auth_headers(employee)).status_code == 201

    # GET /leaderboard/{id} requires authentication
    assert client.get(f"/leaderboard/{comp.id}").status_code == 401
    lb = client.get(f"/leaderboard/{comp.id}", headers=auth_headers(employee))
    assert lb.status_code == 200
    assert lb.json()[0]["user_id"] == employee.id

    # Regular user cannot self-award points via POST /rewards
    reward_resp = client.post(
        "/rewards",
        json={"type_id": reward_type.id, "points_amount": 9999, "reason": "hack"},
        headers=auth_headers(employee),
    )
    assert reward_resp.status_code == 403


def test_inactive_user_is_blocked_from_token_and_login(client, seeded_db):
    employee = seeded_db["employee"]
    db = seeded_db["db"]
    headers = auth_headers(employee)

    employee.is_active = False
    db.commit()

    me_resp = client.get("/users/me", headers=headers)
    assert me_resp.status_code == 401
    assert me_resp.headers.get("www-authenticate") == "Bearer"

    login_resp = client.post("/login", json={"email": employee.email, "password": "Password123!"})
    assert login_resp.status_code == 403


def test_put_users_me_preserves_current_competition_id(client, seeded_db):
    employee = seeded_db["employee"]
    comp = seeded_db["competition"]

    resp = client.put("/users/me", json={"first_name": "Иван"}, headers=auth_headers(employee))
    assert resp.status_code == 200
    assert resp.json()["current_competition_id"] == comp.id


def test_task_lifecycle_confirm_updates_awarded_points_and_prevents_tampering(client, seeded_db):
    employee = seeded_db["employee"]
    manager = seeded_db["manager"]
    comp = seeded_db["competition"]
    todo = seeded_db["statuses"]["todo"]
    hold_done = seeded_db["statuses"]["hold done"]
    done = seeded_db["statuses"]["done"]
    db = seeded_db["db"]

    task = Task(
        user_id=employee.id,
        competition_id=comp.id,
        status_id=todo.id,
        title="Подготовить отчёт",
        estimated_points=35,
        awarded_points=0,
        due_date=datetime.utcnow() + timedelta(days=3),
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    # Regular user cannot tamper with estimated_points or jump straight to done
    upd = client.put(
        f"/tasks/{task.id}",
        json={"status_id": done.id, "estimated_points": 9999},
        headers=auth_headers(employee),
    )
    assert upd.status_code == 200
    body = upd.json()
    assert body["status_id"] == hold_done.id
    assert body["estimated_points"] == 35

    # Manager confirms task -> status becomes done, awarded_points updated, score incremented
    conf = client.put(f"/manager/tasks/{task.id}/confirm", headers=auth_headers(manager))
    assert conf.status_code == 200
    assert conf.json()["status_id"] == done.id
    assert conf.json()["awarded_points"] == 35

    # Double confirmation rejected
    conf_again = client.put(f"/manager/tasks/{task.id}/confirm", headers=auth_headers(manager))
    assert conf_again.status_code == 400

    # Competitions overview reports real awarded_points (was previously always 0)
    overview = client.get("/manager/competitions-overview", headers=auth_headers(manager))
    assert overview.status_code == 200
    item = next(i for i in overview.json()["items"] if i["id"] == comp.id)
    assert item["awarded_points"] == 35
    assert item["completed_tasks_count"] == 1

    participant = db.query(Participant).filter(Participant.user_id == employee.id).first()
    assert participant.score == 35


def test_chat_direct_mode_access_control_and_history(client, seeded_db, monkeypatch):
    monkeypatch.setenv("TASK_CREATION_MODE", "direct")
    monkeypatch.setenv("TASK_EVALUATION_MODE", "disabled")
    employee = seeded_db["employee"]
    manager = seeded_db["manager"]
    comp = seeded_db["competition"]
    db = seeded_db["db"]

    due = (datetime.utcnow() + timedelta(days=2)).isoformat()

    # Regular user cannot assign tasks to someone else
    denied = client.post(
        "/chat",
        json={"message": "Создай задачу «Тест»", "user_ids": [manager.id], "due_date": due},
        headers=auth_headers(employee),
    )
    assert denied.status_code == 403

    # Duplicate user_ids are deduplicated and TaskStatusHistory is persisted
    ok = client.post(
        "/chat",
        json={
            "message": "Создай задачу «Проверить релиз»",
            "user_ids": [employee.id, employee.id],
            "due_date": due,
            "competition_id": comp.id,
        },
        headers=auth_headers(manager),
    )
    assert ok.status_code == 200
    created_task = ok.json()["task_created"]
    assert created_task is not None
    history = db.query(TaskStatusHistory).filter(TaskStatusHistory.task_id == created_task["id"]).all()
    assert len(history) == 1


def test_delete_competition_and_user_cascade_without_fk_errors(client, seeded_db):
    admin = seeded_db["admin"]
    manager = seeded_db["manager"]
    employee = seeded_db["employee"]
    comp = seeded_db["competition"]
    todo = seeded_db["statuses"]["todo"]
    db = seeded_db["db"]

    tag = Tag(name="Backend")
    db.add(tag)
    db.flush()
    task = Task(
        user_id=employee.id,
        competition_id=comp.id,
        status_id=todo.id,
        title="Задача с зависимостями",
        due_date=datetime.utcnow() + timedelta(days=1),
    )
    db.add(task)
    db.flush()
    db.add(TaskTag(task_id=task.id, tag_id=tag.id))
    db.add(TaskStatusHistory(task_id=task.id, to_status_id=todo.id, changed_by_id=employee.id))
    db.add(TaskReview(task_id=task.id, reviewer_id=manager.id, accepted=True, returned_for_revision=False))
    db.add(AuditLog(user_id=employee.id, action="login", result="ALLOW", reason="ok"))
    signal = HrSignal(
        id=f"overdue-tasks:{employee.id}",
        user_id=employee.id,
        signal_type="overdue_tasks",
        urgency="high",
        title="Test",
        explanation="Test",
        trigger_values={},
        occurred_at=datetime.utcnow(),
        recommended_action="Check",
        status="open",
    )
    db.add(signal)
    db.flush()
    db.add(
        HrSignalEvent(
            signal_id=signal.id,
            actor_id=employee.id,
            action="comment",
            previous_status="open",
            new_status="open",
        )
    )
    db.commit()

    # Delete competition with existing tasks & participants
    del_comp = client.delete(f"/competitions/{comp.id}", headers=auth_headers(manager))
    assert del_comp.status_code == 204
    db.refresh(task)
    assert task.competition_id is None

    # Delete user with tasks, tags, reviews, history, signals, events, audit logs
    del_user = client.delete(f"/admin/users/{employee.id}", headers=auth_headers(admin))
    assert del_user.status_code == 204
