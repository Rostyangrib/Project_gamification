import importlib.util
from pathlib import Path
import sys

import httpx
import pytest

from app.models.policy import Policy
from app.services.abac import AbacEngine
from app.services.mcp_chat import format_chat_error
from moodle_api import _parse_completion_counts, enrol_user_in_moodle_course, MoodleAPIError

_MCP_DIR = Path(__file__).resolve().parents[1] / "mcp"
if str(_MCP_DIR) not in sys.path:
    sys.path.insert(0, str(_MCP_DIR))

import mcp_agent  # noqa: E402
import moodle_simplify  # noqa: E402

_mcp_moodle_spec = importlib.util.spec_from_file_location("mcp_moodle_api", _MCP_DIR / "moodle_api.py")
mcp_moodle_api = importlib.util.module_from_spec(_mcp_moodle_spec)
_mcp_moodle_spec.loader.exec_module(mcp_moodle_api)


def test_abac_blocks_regular_user_from_mcp_even_with_login_cookie(client, seeded_db):
    employee = seeded_db["employee"]
    admin = seeded_db["admin"]

    # Regular user logs in via /api/auth/login -> gets cookie
    login_resp = client.post("/api/auth/login", json={"email": employee.email, "password": "Password123!"})
    assert login_resp.status_code == 200

    # Cookie from /api/auth/login must NOT bypass mcp_access policy!
    services_resp = client.get("/api/mcp/chat/services")
    assert services_resp.status_code == 403

    chat_resp = client.post("/api/mcp/chat", json={"message": "Покажи курсы", "service_id": 1})
    assert chat_resp.status_code == 403

    # Admin logging in has mcp_access allowed
    admin_login = client.post("/api/auth/login", json={"email": admin.email, "password": "Password123!"})
    assert admin_login.status_code == 200
    assert client.get("/api/mcp/chat/services").status_code == 200


def test_abac_malformed_policy_conditions_do_not_crash(seeded_db):
    db = seeded_db["db"]
    employee = seeded_db["employee"]

    db.add(
        Policy(
            name="broken-malformed",
            effect="ALLOW",
            priority=999,
            target={"action": "custom_test"},
            condition={
                "op": "or",
                "operands": [
                    {"op": "not"},  # missing operand
                    {"op": "between", "left": "$.user.clearanceLevel", "right": [1]},  # bad length
                    {"op": "gt", "left": "$.user.role", "right": 10},  # str > int
                ],
            },
            is_active=True,
            reason="broken",
        )
    )
    db.commit()

    decision = AbacEngine(db).evaluate_access(employee, "custom_test", write_audit=False)
    assert decision.allowed is False


def test_format_chat_error_handles_non_dict_json():
    request = httpx.Request("POST", "http://mcp:8000/agent")
    response = httpx.Response(502, json=["unexpected", "list"], request=request)
    exc = httpx.HTTPStatusError("Bad Gateway", request=request, response=response)
    text = format_chat_error(exc)
    assert "Bad Gateway" in text


def test_mcp_moodle_base_url_strips_rest_suffix():
    assert mcp_moodle_api._base_url("https://moodle.example.com/webservice/rest/server.php") == "https://moodle.example.com"
    assert mcp_moodle_api._base_url("https://moodle.example.com/") == "https://moodle.example.com"


def test_mcp_simplify_preserves_progress_and_handles_bad_timestamps():
    # User courses include both categoryid and progress; must classify as users_courses, not courses!
    sample = [{"id": 5, "fullname": "Курс A", "shortname": "A", "categoryid": 1, "progress": 75.0}]
    assert moodle_simplify.detect_source(sample) == "core_enrol_get_users_courses"
    simplified = moodle_simplify.simplify(sample)
    assert simplified[0]["progress"] == 75.0

    # Out-of-range timestamp doesn't crash
    assert moodle_simplify._format_date(10**20) is None
    assert moodle_simplify._format_datetime(10**20) is None


def test_mcp_agent_parse_args_safety():
    assert mcp_agent.parse_args(None) == {}
    assert mcp_agent.parse_args('{"userid": 4}') == {"userid": 4}
    with pytest.raises(ValueError):
        mcp_agent.parse_args("[1, 2, 3]")


def test_root_moodle_api_completion_counts_and_enrol_non_json(monkeypatch):
    assert _parse_completion_counts({"completionstatus": {"completed": False, "completions": []}}) == (0.0, 0, 0, False)
    assert _parse_completion_counts({"completionstatus": {"completed": True, "completions": []}}) == (100.0, 1, 1, True)

    monkeypatch.setenv("MOODLE_URL", "https://moodle.test")
    monkeypatch.setenv("MOODLE_TOKEN", "secret-token")

    class DummyClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, data=None):
            return httpx.Response(200, text="<html>Error page</html>")

    monkeypatch.setattr(httpx, "Client", DummyClient)
    with pytest.raises(MoodleAPIError):
        enrol_user_in_moodle_course(moodle_user_id=10, course_id=2)
