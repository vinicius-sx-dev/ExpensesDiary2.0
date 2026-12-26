import time
from datetime import date
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select
from test_security_finance import PASSWORD, login

from app import cpf, family, maintenance
from app.db import SessionLocal
from app.models import GuardianLink, User, UserProfile
from app.schemas import today

CPF = "52998224725"  # Valid digits, used in public documentation. Not a person.
NAME = "Maria Aparecida da Silva"
ACCEPT = {"password": PASSWORD, "legal_name": NAME, "cpf": "529.982.247-25", "relationship": "mae", "is_guardian": True,
          "accepts_data_use": True, "version": "2026-12"}


def years_ago(years, days=0):
    now = today()
    return date.fromordinal(date(now.year - years, now.month, min(now.day, 28)).toordinal() - days).isoformat()


@pytest.fixture
def mail(monkeypatch):
    sent = []
    monkeypatch.setattr(family, "send_text", lambda *message: sent.append(message))
    return sent


@pytest.fixture
def official(monkeypatch):
    """Serpro answering at the HTTP boundary."""
    record = {"ni": CPF, "nome": NAME.upper(), "nascimento": "10051990", "situacao": {"codigo": "0", "descricao": "Regular"}}
    state = {"calls": [], "status": 200, "record": record}

    def send(self, method, path, **options):
        state["calls"].append(path)
        if path == "/token":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        if state["status"] == "down":
            raise cpf.CpfUnavailable()
        return httpx.Response(state["status"], json=state["record"])

    monkeypatch.setattr(cpf.Serpro, "_send", send)
    monkeypatch.setattr(cpf, "client", cpf.Serpro())
    for name, value in (("minors_enabled", True), ("serpro_consumer_key", "k"), ("serpro_consumer_secret", "s")):
        monkeypatch.setattr(family.settings, name, value)
    return state


def register(client, email, birth, **extra):
    headers = {"X-Device-ID": str(uuid4())}
    return headers, client.post("/auth/register", headers=headers, json={
        "name": "Bia Souza", "email": email, "password": PASSWORD, "birth_date": birth, **extra})


def teen(client, email="bia@example.com", guardian="alice@example.com", years=14):
    headers, answer = register(client, email, years_ago(years), guardian_email=guardian)
    assert answer.status_code == 202, answer.text
    challenge = client.post("/auth/login", headers=headers, json={"email": email, "password": PASSWORD}).json()["challenge_id"]
    pair = client.post("/auth/verify", headers=headers, json={"challenge_id": challenge, "code": client.sent[-1][1]}).json()
    return {**headers, "Authorization": "Bearer " + pair["access_token"]}


def authorized(client, **extra):
    child = teen(client)
    adult, _ = login(client)
    minor_id = client.get("/family/invitations", headers=adult).json()[0]["minor_id"]
    answer = client.post(f"/family/invitations/{minor_id}/accept", headers=adult, json={**ACCEPT, **extra})
    assert answer.status_code == 201, answer.text
    return child, adult, minor_id


@pytest.mark.parametrize("years,code", [(11, "too_young"), (0, "too_young"), (15, "guardian_needed")])
def test_age_is_checked_before_anything_is_stored(client, official, years, code):
    _, answer = register(client, "bia@example.com", years_ago(years))
    assert answer.status_code in (403, 422) and answer.headers["X-Error-Code"] == code
    with SessionLocal() as db:
        from app.models import PendingRegistration
        assert db.scalar(select(PendingRegistration.key)) is None


def test_minors_stay_closed_without_the_official_check(client, monkeypatch, official):
    monkeypatch.setattr(family.settings, "serpro_consumer_secret", "")
    _, answer = register(client, "bia@example.com", years_ago(15), guardian_email="alice@example.com")
    assert answer.status_code == 403 and answer.headers["X-Error-Code"] == "minors_unavailable"
    assert login(client)  # Adults are not affected.


def test_the_store_age_wins_over_the_typed_one(client, official):
    _, answer = register(client, "bia@example.com", years_ago(20), store_upper_age=15)
    assert answer.status_code == 409 and answer.headers["X-Error-Code"] == "age_conflict"
    assert register(client, "bia@example.com", years_ago(20), store_upper_age=99)[1].status_code == 202


def test_birthdays():
    assert family.age(date(2008, 12, 26), date(2026, 12, 25)) == 17
    assert family.age(date(2008, 12, 25), date(2026, 12, 25)) == 18
    assert family.age(date(2008, 2, 29), date(2026, 2, 28)) == 17


def test_nothing_works_before_the_authorization(client, official, mail):
    child = teen(client)
    assert mail[0][0] == "alice@example.com" and "Bia" in mail[0][2] and "Souza" not in mail[0][2]
    for method, path in (("GET", "/outlook"), ("GET", "/entries"), ("GET", "/reports/weekly"), ("GET", "/news"), ("GET", "/advisor/preferences")):
        answer = client.request(method, path, headers=child)
        assert answer.status_code == 403 and answer.headers["X-Error-Code"] == "guardian_required", path
    state = client.get("/family/me", headers=child).json()
    assert state["state"] == "guardian_required" and state["invite"]["email"] == "al•••@example.com"
    # Leaving and asking for the own data stay available.
    assert client.get("/privacy/archive", headers=child).status_code == 200
    assert client.get("/auth/sessions", headers=child).status_code == 200


def test_only_the_invited_adult_can_accept(client, official, mail):
    child = teen(client)
    bob, _ = login(client, "bob@example.com")
    with SessionLocal() as db:
        minor_id = db.scalar(select(User.id).where(User.email == "bia@example.com"))
    assert client.get("/family/invitations", headers=bob).json() == []
    assert client.post(f"/family/invitations/{minor_id}/accept", headers=bob, json=ACCEPT).status_code == 404
    assert client.post(f"/family/invitations/{minor_id}/accept", headers=child, json=ACCEPT).status_code == 403
    alice, _ = login(client)
    wrong = client.post(f"/family/invitations/{minor_id}/accept", headers=alice, json={**ACCEPT, "password": "x"})
    assert wrong.status_code == 403 and not [c for c in official["calls"] if "consulta" in c]


@pytest.mark.parametrize("change", [
    {"nome": "OUTRA PESSOA QUALQUER"}, {"nascimento": "11051990"}, {"situacao": {"codigo": "3"}}, {"ni": "11144477735"}])
def test_the_official_record_must_match(client, official, mail, change):
    teen(client)
    alice, _ = login(client)
    minor_id = client.get("/family/invitations", headers=alice).json()[0]["minor_id"]
    official["record"] = {**official["record"], **change}
    answer = client.post(f"/family/invitations/{minor_id}/accept", headers=alice, json=ACCEPT)
    assert answer.status_code == 422 and answer.headers["X-Error-Code"] == "cpf_mismatch"
    with SessionLocal() as db:
        assert db.scalar(select(GuardianLink.id)) is None


@pytest.mark.parametrize("status,expected", [("down", 503), (500, 503), (403, 503), (404, 422), (206, 422)])
def test_a_silent_service_never_authorizes(client, official, mail, status, expected):
    teen(client)
    alice, _ = login(client)
    minor_id = client.get("/family/invitations", headers=alice).json()[0]["minor_id"]
    official["status"] = status
    assert client.post(f"/family/invitations/{minor_id}/accept", headers=alice, json=ACCEPT).status_code == expected
    with SessionLocal() as db:
        assert db.scalar(select(GuardianLink.id)) is None


@pytest.mark.parametrize("typed,known,same", [
    ("Maria Aparecida da Silva", "MARIA APARECIDA DA SILVA", True), ("Maria Silva", "MARIA APARECIDA DA SILVA", True),
    ("José D'Ávila", "JOSE DAVILA", True), ("Maria", "MARIA APARECIDA DA SILVA", False), ("Maria Souza Silva", "MARIA APARECIDA DA SILVA", False),
    ("Aparecida Silva", "MARIA APARECIDA DA SILVA", False)])
def test_names(typed, known, same):
    assert cpf.same_person(typed, known) is same


def test_cpf_digits():
    assert cpf.valid(CPF) and not cpf.valid("52998224724") and not cpf.valid("1" * 11) and not cpf.valid("123")


def test_authorization_opens_the_account_and_keeps_the_limits(client, official, mail):
    child, alice, minor_id = authorized(client)
    assert client.get("/outlook", headers=child).status_code == 200
    with SessionLocal() as db:
        link = db.scalar(select(GuardianLink))
        assert CPF not in str(link.data) and CPF.encode() not in link.protected_data and link.data["version"] == "2026-12"
        assert db.get(UserProfile, minor_id).purge_at is None
    assert client.post("/advisor/credit/compare", headers=child, json={"balance_cents": 1000, "monthly_percent": 1.0, "months": 2}).status_code == 403
    assert client.post("/reports/weekly/insights", headers=child).status_code == 403
    pref = client.get("/advisor/preferences", headers=child).json()
    assert client.put("/advisor/preferences", headers=child, json={**pref, "ai_statement_consent": True}).status_code == 403
    assert client.get("/openfinance/status", headers=child).json()["allowed"] is False
    assert client.get("/family/minors", headers=child).status_code == 403


def test_the_guardian_sees_totals_and_never_purchases(client, official, mail):
    child, alice, minor_id = authorized(client)
    for kind, category, cents, text in (("income", "outras_receitas", 10000, "Mesada"), ("expense", "jogos", 2500, "Presente secreto")):
        assert client.post("/entries", headers=child, json={"request_id": str(uuid4()), "kind": kind, "category": category,
                           "amount_cents": cents, "on_date": str(today()), "description": text}).status_code == 201
    answer = client.get("/family/minors", headers=alice)
    assert answer.json()[0]["summary"] | {"goals": []} == {"month": today().strftime("%Y-%m"), "income_cents": 10000, "expense_cents": 2500,
                                                            "available_cents": 7500, "goals": []}
    assert "secreto" not in answer.text and "jogos" not in answer.text
    bob, _ = login(client, "bob@example.com")
    assert client.get("/family/minors", headers=bob).json() == []
    for call in (client.patch(f"/family/minors/{minor_id}", headers=bob, json={"paused": True}),
                 client.post(f"/family/minors/{minor_id}/export", headers=bob, json={"password": PASSWORD}),
                 client.delete(f"/family/minors/{minor_id}/authorization", headers=bob),
                 client.post("/privacy/challenge", headers=bob, json={"purpose": "minor_erase", "password": PASSWORD, "minor_id": minor_id})):
        assert call.status_code == 404


def test_controls_are_applied_and_shown_to_the_minor(client, official, mail):
    child, alice, minor_id = authorized(client)
    url = f"/family/minors/{minor_id}"
    assert client.patch(url, headers=alice, json={"bank_allowed": True}).status_code == 204
    assert client.get("/openfinance/status", headers=child).json()["allowed"] is True
    assert client.patch(url, headers=alice, json={"paused": True}).status_code == 204
    paused = client.get("/outlook", headers=child)
    assert paused.status_code == 403 and paused.headers["X-Error-Code"] == "account_paused"
    assert client.patch(url, headers=alice, json={"paused": False}).status_code == 204
    assert client.post(url + "/export", headers=alice, json={"password": "errada"}).status_code == 403
    assert client.post(url + "/export", headers=alice, json={"password": PASSWORD}).json()["section"] == "profile"
    guardian = client.get("/family/me", headers=child).json()["guardian"]
    assert [e["action"] for e in guardian["events"]] == ["exported", "resumed", "paused", "bank_allowed", "authorized"]


def test_erasing_a_minor_needs_the_code(client, official, mail, monkeypatch):
    codes = []
    monkeypatch.setattr("app.identity_changes.send_code", lambda *message: codes.append(message))
    child, alice, minor_id = authorized(client)
    challenge = client.post("/privacy/challenge", headers=alice, json={"purpose": "minor_erase", "password": PASSWORD, "minor_id": minor_id})
    assert challenge.status_code == 202 and client.get("/outlook", headers=child).status_code == 200
    challenge_id = challenge.json()["challenge_id"]
    assert client.post("/privacy/confirm", headers=alice, json={"challenge_id": challenge_id, "code": "000000"}).status_code == 422
    assert client.post("/privacy/confirm", headers=alice, json={"challenge_id": challenge_id, "code": codes[0][1]}).status_code == 204
    with SessionLocal() as db:
        assert db.get(User, minor_id) is None and db.scalar(select(GuardianLink.id)) is None
        assert db.scalar(select(User.id).where(User.email == "alice@example.com"))
    assert client.get("/outlook", headers=alice).status_code == 200 and client.get("/outlook", headers=child).status_code == 401


def test_an_erased_guardian_leaves_the_minor_waiting(client, official, mail):
    from app.identity_changes import erase

    child, alice, minor_id = authorized(client)
    with SessionLocal() as db:
        erase(db, db.scalar(select(User.id).where(User.email == "alice@example.com")))
        db.commit()
        assert db.get(UserProfile, minor_id).purge_at > time.time()
    assert client.get("/outlook", headers=child).headers["X-Error-Code"] == "guardian_required"


def test_without_a_guardian_the_account_ends(client, official, mail, monkeypatch):
    child, alice, minor_id = authorized(client)
    assert client.delete(f"/family/minors/{minor_id}/authorization", headers=alice).status_code == 204
    assert client.get("/outlook", headers=child).headers["X-Error-Code"] == "guardian_required"
    maintenance.run()
    with SessionLocal() as db:
        profile = db.get(UserProfile, minor_id)
        assert time.time() + 29 * 86400 < profile.purge_at
        profile.purge_at = 1
        db.commit()
    maintenance.run()
    with SessionLocal() as db:
        assert db.get(User, minor_id) is None


def test_turning_eighteen_ends_the_supervision(client, official, mail):
    child, alice, minor_id = authorized(client)
    with SessionLocal() as db:
        profile = db.get(UserProfile, minor_id)
        profile.data = {**profile.data, "birth": years_ago(18)}
        db.commit()
    assert client.get("/family/minors", headers=alice).json() == []
    assert client.patch(f"/family/minors/{minor_id}", headers=alice, json={"paused": True}).status_code == 404
    assert client.get("/family/me", headers=child).json()["minor"] is False
    assert client.post("/advisor/credit/compare", headers=child, json={"balance_cents": 1000, "monthly_percent": 1.0, "months": 2}).status_code == 200


def test_old_accounts_inform_the_birth_date_once(client, official, mail):
    headers, _ = login(client)
    with SessionLocal() as db:
        db.delete(db.scalar(select(UserProfile)))
        db.commit()
    assert client.get("/outlook", headers=headers).headers["X-Error-Code"] == "birth_required"
    assert client.post("/family/birth", headers=headers, json={"birth_date": "1990-05-10"}).status_code == 204
    assert client.get("/outlook", headers=headers).status_code == 200
    assert client.post("/family/birth", headers=headers, json={"birth_date": "2012-05-10"}).status_code == 409


def test_invitations_cannot_be_used_to_send_spam(client, official, mail):
    child = teen(client)
    codes = [client.post("/family/invite", headers=child, json={"guardian_email": f"p{i}@example.com"}).status_code for i in range(3)]
    assert codes == [202, 202, 429] and len(mail) == 3
