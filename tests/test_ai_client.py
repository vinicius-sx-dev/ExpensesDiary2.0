"""Gemini first, Groq as reserve. The network is simulated."""
import json

import httpx
import pytest

from app import ai_client
from app.ai_client import AIError, complete
from app.config import settings


@pytest.fixture
def network(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "g-key")
    monkeypatch.setattr(settings, "groq_api_key", "q-key")
    original, seen, answers = httpx.Client, [], {}

    def reply(request):
        who = "gemini" if "googleapis" in request.url.host else "groq"
        seen.append((who, request.headers["authorization"], json.loads(request.content)))
        value = answers[who].pop(0)
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(ai_client.httpx, "Client", lambda **k: original(transport=httpx.MockTransport(reply), **k))
    return seen, answers


def says(text, **extra):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}, **extra}]})


def ask(**extra):
    return complete("regras", "dados", lambda text: json.loads(text)["ok"], temperature=0, max_tokens=100, timeout=30, **extra)


def test_gemini_answers_and_groq_is_not_called(network):
    seen, answers = network
    answers["gemini"] = [says('{"ok": 1}')]
    assert ask() == 1
    assert [(who, key) for who, key, _ in seen] == [("gemini", "Bearer g-key")]
    assert seen[0][2]["model"] == "gemini-3.5-flash-lite"


@pytest.mark.parametrize("failure", [
    httpx.Response(429, json={}), httpx.Response(503, json={}), httpx.ConnectError("x"), httpx.ReadTimeout("x"),
    says("not json"), says("{", finish_reason="length"),
    httpx.Response(400, json=[{"error": {"message": "API key not valid. Please pass a valid API key."}}]),
])
def test_the_reserve_answers_when_gemini_fails(network, failure):
    seen, answers = network
    answers.update(gemini=[failure], groq=[says('{"ok": 2}')])
    assert ask() == 2
    assert [who for who, *_ in seen] == ["gemini", "groq"]


def test_optional_fields_refused_go_as_text(network):
    seen, answers = network
    answers["gemini"] = [httpx.Response(400, json={"error": {"message": "Unknown field"}}), says('{"ok": 3}')]
    assert ask(schema={"type": "object", "title": "forma"}) == 3
    first, second = (body for _, _, body in seen)
    assert first["response_format"]["type"] == "json_schema" and first["reasoning_effort"] == "low"
    assert second["response_format"] == {"type": "json_object"} and "reasoning_effort" not in second
    assert "forma" in second["messages"][0]["content"]


def test_without_reserve_the_reason_is_kept_and_without_key_nothing_is_sent(network, monkeypatch):
    seen, answers = network
    monkeypatch.setattr(settings, "groq_api_key", "")
    answers["gemini"] = [httpx.Response(429, json={})]
    with pytest.raises(AIError) as error:
        ask()
    assert (error.value.provider.name, error.value.kind, error.value.status) == ("Gemini", "http", 429)
    monkeypatch.setattr(settings, "gemini_api_key", "")
    assert not ai_client.configured() and len(seen) == 1
