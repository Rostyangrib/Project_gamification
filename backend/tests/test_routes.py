import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fastapi.testclient import TestClient

import routes_post
from auth import create_access_token as create_platform_access_token
from app.routers import auth as mcp_auth_router
from db import get_db
from main import app


def test_gamification_and_mcp_chat_routes_do_not_collide():
    post_routes = {
        route.path: route.endpoint.__module__
        for route in app.routes
        if "POST" in getattr(route, "methods", set())
    }

    assert post_routes["/api/chat"] == "routes_chat"
    assert post_routes["/api/mcp/chat"] == "app.routers.chat"


def test_gamification_login_does_not_create_mcp_cookie(monkeypatch):
    user = SimpleNamespace(
        id=7,
        email="user@example.com",
        username="user",
        first_name="Иван",
        last_name="Иванов",
        role="manager",
        password_hash="hash",
    )

    class FakeQuery:
        def filter(self, *_args, **_kwargs):
            return self

        def first(self):
            return user

    class FakeDb:
        def query(self, *_args, **_kwargs):
            return FakeQuery()

    class FakeAbacEngine:
        def __init__(self, _db):
            pass

        def evaluate_access(self, *_args, **_kwargs):
            return SimpleNamespace(allowed=True, reason="Разрешено")

    def override_db():
        yield FakeDb()

    monkeypatch.setattr(routes_post, "verify_password", lambda *_args: True)
    monkeypatch.setattr(routes_post, "create_access_token", lambda *_args: "platform-token")
    monkeypatch.setattr(routes_post, "AbacEngine", FakeAbacEngine)
    app.dependency_overrides[get_db] = override_db

    try:
        response = TestClient(app).post(
            "/login",
            json={"email": "user@example.com", "password": "password"},
        )
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 200
    assert response.json()["access_token"] == "platform-token"
    assert "set-cookie" not in response.headers


def test_mcp_sso_exchanges_platform_session_after_abac_check(monkeypatch):
    user = SimpleNamespace(
        id=7,
        email="user@example.com",
        name="Иван Иванов",
        role="user",
        department="IT",
        clearance_level=3,
        location="office",
        is_active=True,
        moodle_id=None,
    )

    class FakeDb:
        def scalar(self, *_args, **_kwargs):
            return user

    def override_db():
        yield FakeDb()

    authorize_calls = []

    def authorize_mcp(_self, current_user):
        authorize_calls.append(current_user)
        return "mcp-token"

    monkeypatch.setattr(mcp_auth_router.AuthService, "authorize_mcp", authorize_mcp)
    app.dependency_overrides[get_db] = override_db
    platform_token = create_platform_access_token(str(user.id), user.role)

    try:
        response = TestClient(app).post(
            "/api/auth/sso",
            headers={"Authorization": f"Bearer {platform_token}"},
        )
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 200
    assert response.json()["email"] == user.email
    assert authorize_calls == [user]
    assert "access_token=mcp-token" in response.headers["set-cookie"]


def test_mcp_sso_requires_platform_session():
    response = TestClient(app).post("/api/auth/sso")

    assert response.status_code == 401
