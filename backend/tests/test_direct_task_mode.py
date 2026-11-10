import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import routes_chat


def test_direct_mode_builds_fixed_task_without_calling_ai(monkeypatch):
    monkeypatch.setenv("TASK_CREATION_MODE", "direct")
    monkeypatch.setenv("DIRECT_TASK_POINTS", "23")

    with patch.object(
        routes_chat,
        "analyze_task_with_commands",
        side_effect=AssertionError("Yandex AI must not be called in direct mode"),
    ):
        response = routes_chat._task_command_response(
            'Создай задачу "Проверить календарь"',
            [{"code": "todo", "name": "К выполнению"}],
            [],
        )

    task_data = response["commands"][0]["task_data"]
    assert task_data["title"] == "Проверить календарь"
    assert task_data["estimated_points"] == 23
    assert task_data["status_code"] == "todo"


def test_ai_mode_keeps_normal_yandex_path(monkeypatch):
    monkeypatch.setenv("TASK_CREATION_MODE", "ai")
    expected = {"reply": "AI response", "commands": []}

    with patch.object(routes_chat, "analyze_task_with_commands", return_value=expected) as ai:
        response = routes_chat._task_command_response("Создай задачу", [], [])

    assert response == expected
    ai.assert_called_once()
