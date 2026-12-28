from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from database import MoodleCourseCache, MoodleEnrollment, Task
from tests.conftest import auth_headers


def _create_chat(client, user, title=None):
    payload = {"title": title} if title else {}
    resp = client.post("/api/voice-agent/chats", json=payload, headers=auth_headers(user))
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_chat_isolation_limit_20_and_pinning(client, seeded_db):
    manager = seeded_db["manager"]
    employee = seeded_db["employee"]

    # Создаём 20 чатов у менеджера и закрепляем самый первый.
    created_ids = []
    for i in range(20):
        chat = _create_chat(client, manager, title=f"Чат {i + 1}")
        created_ids.append(chat["id"])

    first_id = created_ids[0]
    second_id = created_ids[1]

    pin_resp = client.patch(
        f"/api/voice-agent/chats/{first_id}",
        json={"is_pinned": True},
        headers=auth_headers(manager),
    )
    assert pin_resp.status_code == 200
    assert pin_resp.json()["is_pinned"] is True

    # 21-й чат должен вытеснить самый старый НЕзакреплённый (second_id), но сохранить закреплённый (first_id).
    chat_21 = _create_chat(client, manager, title="Чат 21")
    list_resp = client.get("/api/voice-agent/chats", headers=auth_headers(manager))
    assert list_resp.status_code == 200
    chats = list_resp.json()["chats"]
    ids = [c["id"] for c in chats]
    assert len(chats) == 20
    assert first_id in ids
    assert chat_21["id"] in ids
    assert second_id not in ids
    assert chats[0]["id"] == first_id  # закреплённый — сверху

    # Другой пользователь не видит чужие чаты и не может открыть чужой чат.
    emp_list = client.get("/api/voice-agent/chats", headers=auth_headers(employee))
    assert emp_list.status_code == 200
    assert emp_list.json()["chats"] == []

    forbidden = client.get(f"/api/voice-agent/chats/{first_id}", headers=auth_headers(employee))
    assert forbidden.status_code == 404

    # Если закреплены все 20 чатов — 21-й создать нельзя.
    for cid in ids:
        if cid != first_id:
            r = client.patch(f"/api/voice-agent/chats/{cid}", json={"is_pinned": True}, headers=auth_headers(manager))
            assert r.status_code == 200
    blocked = client.post("/api/voice-agent/chats", json={"title": "Лишний"}, headers=auth_headers(manager))
    assert blocked.status_code == 400


def test_empty_chat_suggestions_fallback_and_recent_history(client, seeded_db):
    manager = seeded_db["manager"]

    # Без истории — ровно 3 предложения на основе существующих намерений.
    resp = client.get("/api/voice-agent/suggestions?limit=3", headers=auth_headers(manager))
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 3
    assert all(item["source"] == "intent" for item in items)

    # Отправляем 2 пользовательских запроса (+ служебное слово «Отмена», которое не должно попасть в подсказки).
    chat = _create_chat(client, manager)
    client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Открой раздел статистики"},
        headers=auth_headers(manager),
    )
    client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Покажи задачи моего отдела"},
        headers=auth_headers(manager),
    )
    client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Отмена"},
        headers=auth_headers(manager),
    )

    resp2 = client.get("/api/voice-agent/suggestions?limit=3", headers=auth_headers(manager))
    assert resp2.status_code == 200
    items2 = resp2.json()
    assert len(items2) == 3
    assert items2[0] == {"text": "Покажи задачи моего отдела", "source": "history"}
    assert items2[1] == {"text": "Открой раздел статистики", "source": "history"}
    assert items2[2]["source"] == "intent"


def test_uc01_uc02_navigation_context_create_modify_and_confirm_task(client, seeded_db):
    db = seeded_db["db"]
    manager = seeded_db["manager"]
    employee = seeded_db["employee"]

    chat = _create_chat(client, manager)

    # UC-01: Навигация по разделу.
    nav = client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Открой раздел статистики"},
        headers=auth_headers(manager),
    )
    assert nav.status_code == 200
    assert any(link["to"] == "/statistics" for link in nav.json()["assistant_message"]["links"])

    # UC-01: Поиск сотрудника (сохраняется в контекст).
    found = client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Найди сотрудника Петрова"},
        headers=auth_headers(manager),
    )
    assert found.status_code == 200
    assert any(link["to"] == f"/hr/employees/{employee.id}" for link in found.json()["assistant_message"]["links"])

    # UC-02: Подготовка задачи + правка срока (требует нового подтверждения) + подтверждение.
    draft = client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Назначь Петрову подготовить отчёт по адаптации до пятницы"},
        headers=auth_headers(manager),
    )
    assert draft.status_code == 200
    pending1 = draft.json()["pending_action"]
    assert pending1 is not None
    assert pending1["intent"] == "create_task"
    old_key = pending1["idempotency_key"]

    edited = client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Перенеси срок на понедельник"},
        headers=auth_headers(manager),
    )
    assert edited.status_code == 200
    pending2 = edited.json()["pending_action"]
    assert pending2 is not None
    assert pending2["idempotency_key"] != old_key

    # Попытка подтвердить устаревший черновик возвращает 409.
    stale = client.post(
        f"/api/voice-agent/chats/{chat['id']}/confirm",
        json={"action": "confirm", "idempotency_key": old_key},
        headers=auth_headers(manager),
    )
    assert stale.status_code == 409

    # Подтверждение актуального черновика создаёт задачу и возвращает кликабельную ссылку.
    confirmed = client.post(
        f"/api/voice-agent/chats/{chat['id']}/confirm",
        json={"action": "confirm", "idempotency_key": pending2["idempotency_key"]},
        headers=auth_headers(manager),
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["pending_action"] is None
    links = confirmed.json()["assistant_message"]["links"]
    assert any(link["to"].startswith("/tasks/") for link in links)

    tasks = db.query(Task).filter(Task.user_id == employee.id).all()
    assert len(tasks) == 1
    assert "отчёт по адаптации" in tasks[0].title.lower()


def test_uc03_uc04_list_view_and_confirm_task_completion(client, seeded_db):
    db = seeded_db["db"]
    manager = seeded_db["manager"]
    employee = seeded_db["employee"]
    statuses = seeded_db["statuses"]

    task = Task(
        user_id=employee.id,
        status_id=statuses["hold done"].id,
        title="Отчёт по адаптации",
        description="Отчёт подготовлен и проверен",
        estimated_points=30,
        awarded_points=0,
        due_date=datetime.utcnow() + timedelta(days=3),
        completed_at=datetime.utcnow(),
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    chat = _create_chat(client, manager)

    # UC-03: Фильтр ожидающих подтверждения.
    listed = client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Покажи задачи ожидающие подтверждения"},
        headers=auth_headers(manager),
    )
    assert listed.status_code == 200
    assert any(link["to"] == f"/tasks/{task.id}" for link in listed.json()["assistant_message"]["links"])

    # UC-04: Просмотр результата и подтверждение выполнения.
    res = client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Открой результат этой задачи"},
        headers=auth_headers(manager),
    )
    assert res.status_code == 200
    assert "Отчёт подготовлен" in res.json()["assistant_message"]["content"]

    ask_confirm = client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Подтверди выполнение"},
        headers=auth_headers(manager),
    )
    assert ask_confirm.status_code == 200
    assert ask_confirm.json()["pending_action"]["intent"] == "confirm_task"

    # Голосовое/текстовое подтверждение «Подтверждаю».
    done = client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Подтверждаю"},
        headers=auth_headers(manager),
    )
    assert done.status_code == 200
    assert done.json()["pending_action"] is None
    db.refresh(task)
    assert task.status_id == statuses["done"].id
    assert task.awarded_points == 30


def test_uc05_uc06_uc07_uc08_courses_summary_notifications_and_idempotency(client, seeded_db):
    db = seeded_db["db"]
    manager = seeded_db["manager"]
    employee = seeded_db["employee"]

    course = MoodleCourseCache(id=101, fullname="Информационная безопасность", shortname="INFOSEC")
    db.add(course)
    db.commit()

    chat = _create_chat(client, manager)

    # UC-06: Назначение курса + автоматическое письмо.
    ask_course = client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Назначь Петрову курс «Информационная безопасность»"},
        headers=auth_headers(manager),
    )
    assert ask_course.status_code == 200
    assert ask_course.json()["pending_action"]["intent"] == "assign_course"

    with patch("voice_agent_service.invoke_mail_function", return_value={"statusCode": 200}) as mock_mail:
        enrol_done = client.post(
            f"/api/voice-agent/chats/{chat['id']}/confirm",
            json={"action": "confirm", "idempotency_key": ask_course.json()["pending_action"]["idempotency_key"]},
            headers=auth_headers(manager),
        )
        assert enrol_done.status_code == 200
        assert mock_mail.call_count == 1

    enrol = db.query(MoodleEnrollment).filter_by(user_id=employee.id, course_id=101).first()
    assert enrol is not None

    # UC-05: Проверка назначенных курсов.
    courses_resp = client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Какие курсы назначены Петрову?"},
        headers=auth_headers(manager),
    )
    assert courses_resp.status_code == 200
    table = courses_resp.json()["assistant_message"]["payload"]["table"]
    assert any(row["Курс"] == "Информационная безопасность" for row in table)

    # UC-07: Сводка отдела.
    summary = client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Покажи сводку по задачам и обучению моего отдела за этот месяц"},
        headers=auth_headers(manager),
    )
    assert summary.status_code == 200
    assert any(link["to"] == "/statistics" for link in summary.json()["assistant_message"]["links"])

    # UC-08: Отправка уведомления + защита от повторной отправки (идемпотентность).
    ask_notify = client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Отправь Петрову: встреча по адаптации завтра в десять"},
        headers=auth_headers(manager),
    )
    assert ask_notify.status_code == 200
    notify_key = ask_notify.json()["pending_action"]["idempotency_key"]

    with patch("voice_agent_service.invoke_mail_function", return_value={"statusCode": 200}) as mock_mail:
        r1 = client.post(
            f"/api/voice-agent/chats/{chat['id']}/confirm",
            json={"action": "confirm", "idempotency_key": notify_key},
            headers=auth_headers(manager),
        )
        assert r1.status_code == 200
        assert mock_mail.call_count == 1

        # Повторное подтверждение той же команды НЕ отправляет письмо второй раз.
        r2 = client.post(
            f"/api/voice-agent/chats/{chat['id']}/confirm",
            json={"action": "confirm", "idempotency_key": notify_key},
            headers=auth_headers(manager),
        )
        assert r2.status_code == 200
        assert mock_mail.call_count == 1
        assert r2.json()["assistant_message"]["payload"].get("idempotent_replay") is True


def test_role_restrictions_and_intent_retraining(client, seeded_db):
    manager = seeded_db["manager"]
    employee = seeded_db["employee"]

    # Обычный сотрудник не может рассылать уведомления или дообучать классификатор.
    emp_chat = _create_chat(client, employee)
    denied = client.post(
        f"/api/voice-agent/chats/{emp_chat['id']}/messages",
        json={"content": "Отправь моему отделу: привет всем"},
        headers=auth_headers(employee),
    )
    assert denied.status_code == 200
    assert denied.json()["pending_action"] is None

    retrain_forbidden = client.post(
        "/api/voice-agent/intents/examples",
        json={"intent": "list_tasks", "text": "выгрузи поручения команды"},
        headers=auth_headers(employee),
    )
    assert retrain_forbidden.status_code == 403

    # Менеджер может добавить новый обучающий пример и переобучить классификатор.
    retrain_ok = client.post(
        "/api/voice-agent/intents/examples",
        json={"intent": "list_tasks", "text": "выгрузи актуальные поручения команды"},
        headers=auth_headers(manager),
    )
    assert retrain_ok.status_code == 201
    data = retrain_ok.json()
    assert data["metrics"]["extra_examples"] >= 1
    assert data["metrics"]["num_intents"] >= 10


def test_every_reply_returns_three_contextual_follow_up_suggestions(client, seeded_db):
    manager = seeded_db["manager"]
    chat = _create_chat(client, manager)

    # 1. После поиска сотрудника — 3 контекстных предложения про этого сотрудника.
    r1 = client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Найди сотрудника Петрова"},
        headers=auth_headers(manager),
    )
    assert r1.status_code == 200
    s1 = r1.json()["assistant_message"]["payload"]["follow_up_suggestions"]
    assert len(s1) == 3
    assert len(set(s1)) == 3
    assert "Покажи его задачи" in s1
    assert "Открой его обучение" in s1

    # 2. Когда есть pending_action — среди 3 предложений есть подтверждение, правка и отмена.
    r2 = client.post(
        f"/api/voice-agent/chats/{chat['id']}/messages",
        json={"content": "Назначь Петрову подготовить отчёт до пятницы"},
        headers=auth_headers(manager),
    )
    assert r2.status_code == 200
    s2 = r2.json()["assistant_message"]["payload"]["follow_up_suggestions"]
    assert len(s2) == 3
    assert "Подтверждаю" in s2
    assert "Отмена" in s2

    # 3. После отмены или подтверждения через /confirm — также ровно 3 предложения.
    r3 = client.post(
        f"/api/voice-agent/chats/{chat['id']}/confirm",
        json={"action": "cancel"},
        headers=auth_headers(manager),
    )
    assert r3.status_code == 200
    s3 = r3.json()["assistant_message"]["payload"]["follow_up_suggestions"]
    assert len(s3) == 3
    assert len(set(s3)) == 3

