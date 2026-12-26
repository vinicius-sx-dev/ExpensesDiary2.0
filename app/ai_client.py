"""Gemini answers first; Groq is the optional reserve. Both speak the OpenAI format.

Fixed addresses, no tools, no redirects. Neither the prompt nor the answer is logged.
"""

import json
import logging
import time
from collections.abc import Callable
from typing import NamedTuple, TypeVar

import httpx

from app.config import settings
from app.monitoring import external

logger = logging.getLogger("expenses_diary.ai")
T = TypeVar("T")
MAX_ANSWER = 512_000


class Provider(NamedTuple):
    id: str
    name: str
    setting: str
    url: str
    key: str
    model: str
    room: int  # Gemini counts its reasoning inside the answer limit.


class AIError(Exception):
    """`kind`: http, timeout, connection, truncated, refused or invalid."""

    def __init__(self, kind: str, provider: Provider, status: int = 0):
        super().__init__(kind)
        self.kind, self.provider, self.status = kind, provider, status


def providers() -> list[Provider]:
    found = [
        Provider("gemini", "Gemini", "GEMINI", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                 settings.gemini_api_key.strip(), settings.gemini_model.strip(), 3),
        Provider("groq", "Groq", "GROQ", "https://api.groq.com/openai/v1/chat/completions",
                 settings.groq_api_key.strip(), settings.groq_model.strip(), 1),
    ]
    return [p for p in found if p.key]


def configured() -> bool:
    return bool(providers())


def request(provider, system, user, temperature, max_tokens, schema, simple):
    body = {
        "model": provider.model, "temperature": temperature,
        "max_completion_tokens": min(max_tokens * provider.room, 32_768),
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_object"},
    }
    if simple:  # Not every model knows the optional fields: the shape goes in the text instead.
        if schema:
            body["messages"][0]["content"] += "\nResponda somente JSON neste formato: " + json.dumps(schema, ensure_ascii=False)
        return body
    body["reasoning_effort"] = "low"
    if schema:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}
    return body


def send(provider, timeout, *question):
    try:
        with external.labels(provider.id).time(), httpx.Client(timeout=timeout, follow_redirects=False) as client:
            for simple in (False, True):
                response = client.post(provider.url, headers={"Authorization": "Bearer " + provider.key},
                                       json=request(provider, *question, simple))
                status = response.status_code
                if status == 400 and "api key" in response.text[:4000].lower().replace("_", " "):
                    status = 401  # Gemini answers 400 to a wrong key.
                if status not in (400, 422):
                    break
    except httpx.TimeoutException:
        raise AIError("timeout", provider) from None
    except httpx.HTTPError:
        raise AIError("connection", provider) from None
    if status != 200:
        raise AIError("http", provider, status)
    try:
        if len(response.content) > MAX_ANSWER:
            raise ValueError()
        choice = response.json()["choices"][0]
        if choice.get("finish_reason") == "length":
            raise AIError("truncated", provider)
        if choice["message"].get("refusal"):
            raise AIError("refused", provider)
        return choice["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise AIError("invalid", provider) from None


def complete(system: str, user: str, read: Callable[[str], T], *, temperature: float, max_tokens: int,
             timeout: float, schema: dict | None = None) -> T:
    """`read` validates the answer; when it raises ValueError the reserve is tried.

    `timeout` is shared, so that a reserve does not double the wait.
    """
    start, first = time.monotonic(), None
    able = providers()
    for index, provider in enumerate(able):
        left = timeout - (time.monotonic() - start)
        if left < 2:
            break
        try:
            content = send(provider, left if index == len(able) - 1 else left * 0.6,
                           system, user, temperature, max_tokens, schema)
            try:
                return read(content)
            except (ValueError, KeyError, IndexError, TypeError):
                raise AIError("invalid", provider) from None
        except AIError as error:
            logger.warning("AI failed provider=%s kind=%s status=%s", provider.id, error.kind, error.status)
            first = first or error  # The preferred one is what the owner of the server must fix.
    if first is None:
        raise RuntimeError("AI is not configured")
    raise first
