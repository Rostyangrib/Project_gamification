import json
import time

import pytest
import requests

import ml.ai_analyzer as ai_analyzer


class _FakeResponse:
    def __init__(self, status_code: int, payload=None, text: str | None = None):
        self.status_code = status_code
        self._payload = payload
        if text is not None:
            self.text = text
        elif payload is not None:
            self.text = json.dumps(payload, ensure_ascii=False)
        else:
            self.text = ""

    def json(self):
        if self._payload is None:
            raise json.JSONDecodeError("bad json", self.text, 0)
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"HTTP {self.status_code}", response=self)


def test_gigachat_ultra_oauth_caching_and_task_evaluation(monkeypatch):
    ai_analyzer._clear_gigachat_token_cache()
    monkeypatch.setenv("TASK_EVALUATION_MODE", "gigachat")
    monkeypatch.setenv("GIGACHAT_AUTH_KEY", "test-base64-credentials")
    monkeypatch.delenv("GIGACHAT_MODEL", raising=False)
    monkeypatch.delenv("GIGACHAT_SCOPE", raising=False)

    calls: list[tuple[str, dict, dict | None, dict | None]] = []

    def fake_post(url, headers=None, data=None, json=None, timeout=None, verify=None):
        calls.append((url, dict(headers or {}), data, json))
        if url.endswith("/oauth"):
            return _FakeResponse(
                200,
                {"access_token": "tok-1", "expires_at": int((time.time() + 1800) * 1000)},
            )
        return _FakeResponse(
            200,
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": (
                                "<think>Оцениваю задачу.</think>\n"
                                "```json\n"
                                '{"title": "Настроить резервное копирование БД", '
                                '"description": "Настроить ежедневный бэкап PostgreSQL и проверить восстановление.", '
                                '"features": {"active_minutes": 600, "stage_count": 9, "novelty_points": 15, '
                                '"dependency_count": 1, "risk_points": 20}, '
                                '"explanation": "Требует проектирования и проверки восстановления", '
                                '"confidence": 0.92}\n'
                                "```"
                            ),
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(ai_analyzer.requests, "post", fake_post)

    first = ai_analyzer.analyze_task("Сделать бэкап БД", "", generate_details=True)
    second = ai_analyzer.analyze_task("Проверить логи сервиса", "Посмотреть ошибки за сутки")

    assert first["estimated_points"] == 65
    assert first["title"] == "Настроить резервное копирование БД"
    assert first["model_used"] == "GigaChat-3-Ultra"
    assert second["model_used"] == "GigaChat-3-Ultra"

    # OAuth вызван ровно 1 раз (токен закэширован), completions — 2 раза
    oauth_calls = [c for c in calls if c[0].endswith("/oauth")]
    chat_calls = [c for c in calls if c[0].endswith("/chat/completions")]
    assert len(oauth_calls) == 1
    assert oauth_calls[0][1]["Authorization"] == "Basic test-base64-credentials"
    assert oauth_calls[0][1]["RqUID"]
    assert oauth_calls[0][2] == {"scope": "GIGACHAT_API_PERS"}

    assert len(chat_calls) == 2
    assert chat_calls[0][0] == "https://api.giga.chat/v1/chat/completions"
    assert chat_calls[0][1]["Authorization"] == "Bearer tok-1"
    assert chat_calls[0][3]["model"] == "GigaChat-3-Ultra"
    assert chat_calls[0][3]["messages"][0]["role"] == "system"


def test_gigachat_refreshes_expired_token_on_401(monkeypatch):
    ai_analyzer._clear_gigachat_token_cache()
    monkeypatch.setenv("TASK_EVALUATION_MODE", "gigachat")
    monkeypatch.setenv("GIGACHAT_AUTH_KEY", "test-base64-credentials")

    oauth_count = 0
    chat_count = 0

    def fake_post(url, headers=None, data=None, json=None, timeout=None, verify=None):
        nonlocal oauth_count, chat_count
        if url.endswith("/oauth"):
            oauth_count += 1
            return _FakeResponse(
                200,
                {"access_token": f"tok-{oauth_count}", "expires_at": int((time.time() + 1800) * 1000)},
            )
        chat_count += 1
        if chat_count == 1:
            return _FakeResponse(401, {"message": "Token expired"})
        assert headers["Authorization"] == "Bearer tok-2"
        return _FakeResponse(
            200,
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": (
                                '{"features": {"active_minutes": 360, "stage_count": 6, "novelty_points": 5, '
                                '"dependency_count": 1, "risk_points": 0}, '
                                '"explanation": "Стандартная задача", "confidence": 0.9}'
                            ),
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(ai_analyzer.requests, "post", fake_post)
    result = ai_analyzer.analyze_task("Обновить инструкцию")
    assert result["estimated_points"] == 25
    assert oauth_count == 2
    assert chat_count == 2


def test_gigachat_meaningless_and_rate_limit_and_disabled_mode(monkeypatch):
    ai_analyzer._clear_gigachat_token_cache()
    monkeypatch.setenv("TASK_EVALUATION_MODE", "disabled")
    monkeypatch.setenv("DIRECT_TASK_POINTS", "15")
    disabled_res = ai_analyzer.analyze_task("Любая задача")
    assert disabled_res["estimated_points"] == 15
    assert disabled_res["model_used"] == "direct"

    monkeypatch.setenv("TASK_EVALUATION_MODE", "gigachat")
    monkeypatch.setenv("GIGACHAT_AUTH_KEY", "test-base64-credentials")
    monkeypatch.setattr(ai_analyzer.time, "sleep", lambda _s: None)

    def fake_meaningless(url, **_kwargs):
        if url.endswith("/oauth"):
            return _FakeResponse(200, {"access_token": "tok-m", "expires_at": time.time() + 1800})
        return _FakeResponse(
            200,
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": '{"features": null, "explanation": "Набор случайных слов", "confidence": 1.0}',
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(ai_analyzer.requests, "post", fake_meaningless)
    meaningless = ai_analyzer.analyze_task("крокодил лампа облако")
    assert meaningless["estimated_points"] is None
    assert meaningless["is_meaningless"] is True

    def fake_429(url, **_kwargs):
        if url.endswith("/oauth"):
            return _FakeResponse(200, {"access_token": "tok-r", "expires_at": time.time() + 1800})
        return _FakeResponse(429, {"message": "Too many requests"})

    monkeypatch.setattr(ai_analyzer.requests, "post", fake_429)
    with pytest.raises(ai_analyzer.YandexRateLimitError):
        ai_analyzer.analyze_task("Написать API")
