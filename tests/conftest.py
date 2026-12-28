from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import moodle_activity  # noqa: F401
import voice_agent_models  # noqa: F401
from auth import create_access_token, get_password_hash
from database import (
    Base,
    Competition,
    Participant,
    Policy,
    RewardType,
    SEED_POLICIES,
    TaskStatus,
    User,
)
from db import get_db
from main import app


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fks(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def seeded_db(db_session):
    pw = get_password_hash("Password123!")
    admin = User(
        first_name="Admin",
        last_name="Root",
        name="Admin Root",
        username="admin_test",
        email="admin@example.com",
        password_hash=pw,
        role="admin",
        department="IT",
        clearance_level=5,
        location="office",
        is_active=True,
    )
    manager = User(
        first_name="Manager",
        last_name="Lead",
        name="Manager Lead",
        username="manager_test",
        email="manager@example.com",
        password_hash=pw,
        role="manager",
        department="IT",
        clearance_level=3,
        location="office",
        is_active=True,
    )
    employee = User(
        first_name="Ivan",
        last_name="Petrov",
        name="Ivan Petrov",
        username="ivan_test",
        email="ivan@example.com",
        password_hash=pw,
        role="user",
        department="IT",
        clearance_level=1,
        location="office",
        is_active=True,
    )
    db_session.add_all([admin, manager, employee])
    db_session.flush()
    employee.manager_id = manager.id

    statuses = {
        code: TaskStatus(code=code, name=name)
        for code, name in [
            ("todo", "К выполнению"),
            ("in_progress", "В работе"),
            ("hold done", "Ожидает подтверждения"),
            ("done", "Выполнено"),
            ("wasted", "Просрочено"),
        ]
    }
    db_session.add_all(statuses.values())
    reward_type = RewardType(code="bonus1", name="Бонус")
    db_session.add(reward_type)

    for policy_data in SEED_POLICIES:
        db_session.add(Policy(**policy_data, is_active=True))

    now = datetime.utcnow()
    competition = Competition(
        title="Тестовый марафон",
        start_date=now - timedelta(days=5),
        end_date=now + timedelta(days=25),
    )
    db_session.add(competition)
    db_session.flush()

    participant = Participant(competition_id=competition.id, user_id=employee.id, score=0)
    db_session.add(participant)
    db_session.commit()

    for obj in (admin, manager, employee, competition, participant, reward_type, *statuses.values()):
        db_session.refresh(obj)

    return {
        "db": db_session,
        "admin": admin,
        "manager": manager,
        "employee": employee,
        "statuses": statuses,
        "competition": competition,
        "participant": participant,
        "reward_type": reward_type,
    }


@pytest.fixture()
def client(seeded_db):
    db = seeded_db["db"]

    def _override_get_db():
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def auth_headers(user: User) -> dict[str, str]:
    token = create_access_token(str(user.id), user.role)
    return {"Authorization": f"Bearer {token}"}
