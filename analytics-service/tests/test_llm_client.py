"""OpenRouter client tests. The network call (_post) is replaced, so these run without a key or internet."""
import io
import urllib.error

import pytest

from ai import openrouter_client as llm
from config import Config


def _answer(text="Hello", finish="stop", model="google/gemma-4-31b-it:free"):
    return {"model": model, "choices": [{"message": {"content": text}, "finish_reason": finish}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 3}}


def _http_error(status):
    return urllib.error.HTTPError("https://openrouter.ai", status, "error", {}, io.BytesIO(b'{"error": {"message": "busy"}}'))


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(Config, "OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(Config, "LLM_MODELS", ["main-model", "backup-model"])
    monkeypatch.setattr(Config, "LLM_RATE_LIMIT_WAIT_S", 2.0)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)  # no real waiting in tests


def test_not_configured(monkeypatch):
    monkeypatch.setattr(Config, "OPENROUTER_API_KEY", "")
    with pytest.raises(llm.NotConfigured):
        llm.chat([{"role": "user", "content": "hi"}])


def test_success_returns_text_and_usage(configured, monkeypatch):
    sent = {}
    monkeypatch.setattr(llm, "_post", lambda payload, timeout: sent.update(payload) or _answer())
    r = llm.chat([{"role": "user", "content": "hi"}], json_mode=True)
    assert r.text == "Hello" and r.total_tokens == 15
    assert sent["model"] == "main-model" and sent["response_format"] == {"type": "json_object"}
    assert len(r.attempts) == 1


def test_falls_back_when_rate_limited(configured, monkeypatch):
    def fake(payload, timeout):
        if payload["model"] == "main-model":
            raise _http_error(429)
        return _answer("From backup", model="backup-model")
    monkeypatch.setattr(llm, "_post", fake)
    r = llm.chat([{"role": "user", "content": "hi"}])
    assert r.text == "From backup" and r.model == "backup-model"
    # main-model is tried twice (once more after the wait), then the backup answers
    assert [a["model"] for a in r.attempts] == ["main-model", "main-model", "backup-model"]


def test_only_the_main_model_is_retried(configured, monkeypatch):
    monkeypatch.setattr(Config, "LLM_MODELS", ["main-model", "backup-model", "last-model"])
    def fake(payload, timeout):
        if payload["model"] != "last-model":
            raise _http_error(429)
        return _answer()
    monkeypatch.setattr(llm, "_post", fake)
    r = llm.chat([{"role": "user", "content": "hi"}])
    assert [a["model"] for a in r.attempts] == ["main-model", "main-model", "backup-model", "last-model"]
    assert r.attempts[0]["code"] == "rate_limited"


def test_falls_back_on_empty_answer(configured, monkeypatch):
    monkeypatch.setattr(llm, "_post", lambda p, t: _answer("") if p["model"] == "main-model" else _answer("ok"))
    assert llm.chat([{"role": "user", "content": "hi"}]).text == "ok"


def test_truncated_answer_moves_to_the_next_model(configured, monkeypatch):
    monkeypatch.setattr(llm, "_post", lambda p, t: _answer("partial", finish="length") if p["model"] == "main-model" else _answer("full"))
    r = llm.chat([{"role": "user", "content": "hi"}])
    assert r.text == "full" and r.attempts[0]["code"] == "truncated"


def test_truncated_everywhere_is_an_error(configured, monkeypatch):
    monkeypatch.setattr(llm, "_post", lambda p, t: _answer("partial", finish="length"))
    with pytest.raises(llm.LLMError) as e:
        llm.chat([{"role": "user", "content": "hi"}])
    assert e.value.code == "truncated" and len(e.value.attempts) == 2


def test_bad_key_is_not_retried(configured, monkeypatch):
    def fake(p, t):
        raise _http_error(401)
    monkeypatch.setattr(llm, "_post", fake)
    with pytest.raises(llm.LLMError) as e:
        llm.chat([{"role": "user", "content": "hi"}])
    assert e.value.code == "auth" and len(e.value.attempts) == 1


def test_timeout_on_every_model(configured, monkeypatch):
    def fake(p, t):
        raise TimeoutError("timed out")
    monkeypatch.setattr(llm, "_post", fake)
    with pytest.raises(llm.LLMError) as e:
        llm.chat([{"role": "user", "content": "hi"}])
    assert e.value.code == "timeout" and len(e.value.attempts) == 2


def test_reasoning_off_is_sent(configured, monkeypatch):
    monkeypatch.setattr(Config, "LLM_REASONING", "off")
    sent = {}
    monkeypatch.setattr(llm, "_post", lambda payload, timeout: sent.update(payload) or _answer())
    llm.chat([{"role": "user", "content": "hi"}])
    assert sent["reasoning"] == {"enabled": False}


def test_status_endpoint_needs_no_key(client):
    body = client.get("/ai/llm/status").get_json()["data"]
    assert body["models"][0] == Config.LLM_MODEL and "configured" in body


def test_rate_limited_model_retried_once_then_answers(configured, monkeypatch):
    calls = []
    def fake(payload, timeout):
        calls.append(payload["model"])
        if len(calls) == 1:
            raise _http_error(429)
        return _answer("Second try")
    monkeypatch.setattr(llm, "_post", fake)
    r = llm.chat([{"role": "user", "content": "hi"}])
    assert r.text == "Second try" and calls == ["main-model", "main-model"]


def test_no_wait_means_no_retry(configured, monkeypatch):
    monkeypatch.setattr(Config, "LLM_RATE_LIMIT_WAIT_S", 0)
    calls = []
    def fake(payload, timeout):
        calls.append(payload["model"])
        if payload["model"] == "main-model":
            raise _http_error(429)
        return _answer()
    monkeypatch.setattr(llm, "_post", fake)
    llm.chat([{"role": "user", "content": "hi"}])
    assert calls == ["main-model", "backup-model"]


def test_unavailable_model_falls_back(configured, monkeypatch):
    def fake(p, t):
        if p["model"] == "main-model":
            raise _http_error(404)
        return _answer("from backup")
    monkeypatch.setattr(llm, "_post", fake)
    r = llm.chat([{"role": "user", "content": "hi"}])
    assert r.text == "from backup" and r.attempts[0]["code"] == "unavailable"
