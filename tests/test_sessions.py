"""Staying signed in on the phone, without weakening the detection of stolen tokens."""
import time

from sqlalchemy import select, update
from test_security_finance import login

from app.auth import SESSION_IDLE, SESSION_LIMIT
from app.db import SessionLocal
from app.models import LoginSession


def refresh(client, headers, token, **extra):
    return client.post("/auth/refresh", json={"refresh_token": token}, headers={"X-Device-ID": headers["X-Device-ID"], **extra})


def bearer(headers, pair):
    return {**headers, "Authorization": "Bearer " + pair["access_token"]}


def test_lost_answer_does_not_log_out(client):
    headers, pair = login(client)
    lost = refresh(client, headers, pair["refresh_token"]).json()  # The phone never received this answer.
    again = refresh(client, headers, pair["refresh_token"])
    assert again.status_code == 200
    assert client.get("/auth/me", headers=bearer(headers, again.json())).status_code == 200
    # The pair that nobody received is now a replay and closes the session.
    assert refresh(client, headers, lost["refresh_token"]).status_code == 401
    assert client.get("/auth/me", headers=bearer(headers, again.json())).status_code == 401


def test_replaced_token_stops_after_the_new_one_is_used(client):
    headers, pair = login(client)
    new = refresh(client, headers, pair["refresh_token"]).json()
    assert client.get("/auth/me", headers=bearer(headers, new)).status_code == 200
    assert refresh(client, headers, pair["refresh_token"]).status_code == 401
    assert refresh(client, headers, new["refresh_token"]).status_code == 401


def test_old_access_token_does_not_confirm_the_new_pair(client):
    headers, pair = login(client)
    refresh(client, headers, pair["refresh_token"])
    assert client.get("/auth/me", headers=headers).status_code == 200
    assert refresh(client, headers, pair["refresh_token"]).status_code == 200


def test_session_slides_until_the_absolute_limit(client):
    headers, pair = login(client)
    now = int(time.time())
    with SessionLocal() as db:
        db.execute(update(LoginSession).values(created_at=now - 20 * 86400, expires_at=now + 10 * 86400))
        db.commit()
    pair = refresh(client, headers, pair["refresh_token"]).json()
    with SessionLocal() as db:
        assert abs(db.scalar(select(LoginSession.expires_at)) - now - SESSION_IDLE) < 10
        db.execute(update(LoginSession).values(created_at=now - SESSION_LIMIT + 86400, expires_at=now + 3600))
        db.commit()
    assert refresh(client, headers, pair["refresh_token"]).status_code == 200
    with SessionLocal() as db:
        assert abs(db.scalar(select(LoginSession.expires_at)) - now - 86400) < 10


def test_another_device_cannot_use_the_token(client):
    headers, pair = login(client)
    assert client.post("/auth/refresh", json={"refresh_token": pair["refresh_token"]},
                       headers={"X-Device-ID": "0" * 8 + "-0000-4000-8000-" + "0" * 12}).status_code == 401


def test_list_names_and_ends_one_device(client):
    headers, pair = login(client)
    pair = refresh(client, headers, pair["refresh_token"], **{"X-Device-Name": "moto g84 <b>"}).json()
    mine = bearer(headers, pair)
    row = client.get("/auth/sessions", headers=mine).json()[0]
    assert row["device"] == "moto g84 b" and row["current"] and row["last_used_at"] > 0
    other, _ = login(client, "bob@example.com")
    assert client.delete(f"/auth/sessions/{row['id']}", headers=other).status_code == 204
    assert client.get("/auth/me", headers=mine).status_code == 200  # Bob cannot end Alice's session.
    assert client.delete(f"/auth/sessions/{row['id']}", headers=mine).status_code == 204
    assert client.get("/auth/me", headers=mine).status_code == 401
