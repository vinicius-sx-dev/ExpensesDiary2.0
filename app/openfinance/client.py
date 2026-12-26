"""Minimal Pluggy client. Fixed host, no redirects, bounded answers, nothing logged."""

import json
import logging
import threading
import time
from decimal import Decimal
from urllib.parse import parse_qs, quote, urlsplit
from uuid import UUID

import httpx

from app.config import settings
from app.monitoring import external

logger = logging.getLogger("expenses_diary.openfinance")
BASE = "https://api.pluggy.ai"
MAX_RESPONSE, MAX_PAGES = 8 * 1024 * 1024, 100


class PluggyError(Exception):
    def __init__(self, code, retryable=True):
        super().__init__(code)
        self.code, self.retryable = code, retryable


def configured():
    return bool(settings.pluggy_client_id.strip() and settings.pluggy_client_secret.strip())


def identifier(value):
    """Identifiers go into URLs, so only UUIDs are accepted."""
    try:
        return str(UUID(str(value)))
    except ValueError:
        raise PluggyError("invalid_identifier", retryable=False) from None


class PluggyClient:
    def __init__(self):
        self._key, self._expires, self._lock = "", 0.0, threading.Lock()

    def _send(self, method, path, *, params=None, body=None, key=""):
        headers = {"X-API-KEY": key} if key else {}
        try:
            with external.labels("pluggy").time(), httpx.Client(timeout=30, follow_redirects=False) as http:
                response = http.request(method, BASE + path, params=params, json=body, headers=headers)
        except httpx.HTTPError as exc:
            logger.warning("Pluggy connection failed type=%s", type(exc).__name__)
            raise PluggyError("unavailable") from None
        if len(response.content) > MAX_RESPONSE:
            raise PluggyError("oversized_response", retryable=False)
        return response

    def _api_key(self, renew=False):
        with self._lock:
            if renew or time.monotonic() >= self._expires:
                response = self._send("POST", "/auth", body={
                    "clientId": settings.pluggy_client_id.strip(),
                    "clientSecret": settings.pluggy_client_secret.strip()})
                if response.status_code in {400, 401, 403}:
                    raise PluggyError("credentials", retryable=False)
                if response.status_code != 200:
                    raise PluggyError("unavailable")
                try:
                    self._key = str(response.json()["apiKey"])
                except (ValueError, KeyError, TypeError):
                    raise PluggyError("invalid_response") from None
                self._expires = time.monotonic() + 100 * 60  # Keys last two hours.
            return self._key

    def call(self, method, path, *, params=None, body=None):
        response = self._send(method, path, params=params, body=body, key=self._api_key())
        if response.status_code in {401, 403}:
            response = self._send(method, path, params=params, body=body, key=self._api_key(renew=True))
        status = response.status_code
        if status == 404:
            raise PluggyError("not_found", retryable=False)
        if status in {401, 403}:
            raise PluggyError("forbidden", retryable=False)
        if status == 429 or status >= 500:
            raise PluggyError("unavailable")
        if not 200 <= status < 300:
            logger.warning("Pluggy rejected a request status=%s", status)
            raise PluggyError("rejected", retryable=False)
        if not response.content:
            return {}
        try:
            value = json.loads(response.content, parse_float=Decimal)
        except ValueError:
            raise PluggyError("invalid_response") from None
        if not isinstance(value, dict):
            raise PluggyError("invalid_response")
        return value

    def connect_token(self, reference, item_id=None, return_to="app"):
        options = {"clientUserId": reference, "avoidDuplicates": True}
        if settings.pluggy_webhook_url:
            options["webhookUrl"] = settings.pluggy_webhook_url
        # Banks open their own page or app; this address brings the person back.
        if return_to == "app" and settings.pluggy_redirect_uri:
            options["oauthRedirectUri"] = settings.pluggy_redirect_uri
        body = {"options": options, **({"itemId": identifier(item_id)} if item_id else {})}
        token = self.call("POST", "/connect_token", body=body).get("accessToken")
        if not isinstance(token, str) or not token:
            raise PluggyError("invalid_response")
        return token

    def item(self, item_id):
        return self.call("GET", "/items/" + identifier(item_id))

    def delete_item(self, item_id):
        try:
            self.call("DELETE", "/items/" + identifier(item_id))
        except PluggyError as exc:
            if exc.code != "not_found":
                raise

    def _pages(self, path, params):
        page, result = 1, []
        while True:
            value = self.call("GET", path, params={**params, "page": page})
            result.extend(value.get("results") or [])
            if page >= int(value.get("totalPages") or 1) or page >= MAX_PAGES:
                return result
            page += 1

    def accounts(self, item_id):
        return self._pages("/accounts", {"itemId": identifier(item_id)})

    def loans(self, item_id):
        return self._pages("/loans", {"itemId": identifier(item_id)})

    def transactions(self, account_id, **filters):
        """Cursor pages. Only the cursor is taken from the link, never its host."""
        params = {"accountId": identifier(account_id), **filters}
        result, seen = [], set()
        for _ in range(MAX_PAGES):
            value = self.call("GET", "/v2/transactions", params=params)
            result.extend(value.get("results") or [])
            link = value.get("next")
            if not link:
                return result
            cursor = (parse_qs(urlsplit(str(link)).query).get("after") or [""])[0]
            if not cursor or cursor in seen:
                raise PluggyError("invalid_response")
            seen.add(cursor)
            params["after"] = cursor
        raise PluggyError("too_many_pages", retryable=False)

    def by_ids(self, account_id, ids):
        result = []
        for start in range(0, len(ids), 200):
            result += self.transactions(account_id, ids=",".join(quote(identifier(i)) for i in ids[start:start + 200]))
        return result


client = PluggyClient()
