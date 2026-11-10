import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import moodle_client


def _capture_error(callback) -> moodle_client.MoodleClientError:
    try:
        callback()
    except moodle_client.MoodleClientError as exc:
        return exc
    raise AssertionError("MoodleClientError was not raised")


def _response(data: dict) -> MagicMock:
    response = MagicMock()
    response.json.return_value = data
    response.raise_for_status.return_value = None
    return response


def test_explicit_service_does_not_fall_back_to_mobile_service():
    client = MagicMock()
    client.get.return_value = _response(
        {"error": "Service not available", "errorcode": "servicenotavailable"}
    )
    client.post.return_value = _response(
        {"error": "Service not available", "errorcode": "servicenotavailable"}
    )
    client.__enter__.return_value = client
    client.__exit__.return_value = None

    with patch("app.services.moodle_client.httpx.Client", return_value=client):
        _capture_error(
            lambda: moodle_client.resolve_token(
                "https://moodle.example.com",
                "admin",
                "secret",
                service="manager_api",
            )
        )

    requested_services = [
        call.kwargs["params"]["service"] for call in client.get.call_args_list
    ]
    assert requested_services == ["manager_api"]


def test_login_defaults_to_management_service_before_mobile_service():
    client = MagicMock()
    client.get.return_value = _response({"token": "manager-token"})
    client.__enter__.return_value = client
    client.__exit__.return_value = None

    with patch("app.services.moodle_client.httpx.Client", return_value=client):
        token = moodle_client.resolve_token(
            "https://moodle.example.com", "admin", "secret"
        )

    assert token == "manager-token"
    assert client.get.call_args.kwargs["params"]["service"] == "webservice"


def test_access_exception_describes_all_common_access_checks():
    client = MagicMock()
    client.post.return_value = _response(
        {
            "exception": "webservice_access_exception",
            "errorcode": "accessexception",
            "message": "Access control exception",
        }
    )
    client.__enter__.return_value = client
    client.__exit__.return_value = None

    with patch("app.services.moodle_client.httpx.Client", return_value=client):
        error = _capture_error(
            lambda: moodle_client.unenrol_user(
                "https://moodle.example.com", "token", userid=5, courseid=2
            )
        )

    message = str(error)
    assert "enrol_manual_unenrol_users" in message
    assert "webservice/rest:use" in message
    assert "привязан именно к этой службе" in message
    assert "IP и сроку действия" in message


def test_site_admin_token_error_explains_manual_token_setup():
    client = MagicMock()
    client.get.return_value = _response(
        {
            "error": "No permission to create web service token for the service mcp.",
            "errorcode": "cannotcreatetoken",
        }
    )
    client.post.return_value = client.get.return_value
    client.__enter__.return_value = client
    client.__exit__.return_value = None

    with patch("app.services.moodle_client.httpx.Client", return_value=client):
        error = _capture_error(
            lambda: moodle_client.resolve_token(
                "https://moodle.example.com",
                "admin",
                "secret",
                service="mcp",
            )
        )

    message = str(error)
    assert "администратора" in message
    assert "Управление токенами" in message
    assert "службу «mcp»" in message
    assert "поле «Токен» MCP" in message


def test_find_user_ids_by_email_uses_single_batch_request():
    moodle_users = [
        {"id": 42, "email": "first@example.com"},
        {"id": "81", "email": "SECOND@example.com"},
    ]

    with patch.object(moodle_client, "call", return_value=moodle_users) as call:
        result = moodle_client.find_user_ids_by_email(
            "https://moodle.example.com",
            "token",
            ["First@example.com", " second@example.com ", "FIRST@example.com"],
        )

    assert result == {"first@example.com": 42, "second@example.com": 81}
    call.assert_called_once_with(
        "https://moodle.example.com",
        "token",
        "core_user_get_users_by_field",
        field="email",
        values=["first@example.com", "second@example.com"],
    )
