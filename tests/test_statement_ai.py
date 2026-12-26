"""The provider is simulated: these tests prove the guards, not the quality of a real model."""
import json
from datetime import timedelta

import pytest
from test_security_finance import login

from app import statement_ai
from app.config import settings
from app.merchant_text import redact
from app.schemas import today

DAY = today() - timedelta(days=5)
D = f"{DAY:%d/%m/%Y}"


def csv(*rows):
    return ("Data;Descrição;Valor\n" + "\n".join(rows) + "\n").encode()


def move(line, amount, direction="out", confidence="high", category="outros", day=DAY):
    return {"line": line, "on_date": str(day), "amount": amount, "direction": direction,
            "confidence": confidence, "category": category}


@pytest.fixture
def ai(monkeypatch, client):
    """Install a fake provider; returns (headers, set_answer, sent_texts)."""
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    headers, _ = login(client)
    state, sent = {"answer": []}, []

    def fake(context, body):
        sent.append("\n".join(t for _, t in [*context, *body]))
        if state["answer"] is None:
            raise statement_ai.AIUnavailable()
        return state["answer"]

    monkeypatch.setattr(statement_ai, "ask", fake)
    client.put("/advisor/preferences", headers=headers, json={"ai_statement_consent": True})
    return headers, lambda value: state.update(answer=value), sent


def upload(client, headers, data, fmt="csv"):
    return client.post(f"/imports/preview?format={fmt}", content=data,
                       headers={**headers, "Content-Type": "application/octet-stream"})


def verify(client, headers, preview):
    return client.post(f"/imports/{preview['id']}/verify", headers=headers)


def test_agreement_adds_category_and_no_question(client, ai):
    headers, answer, sent = ai
    preview = upload(client, headers, csv(f"{D};Compra no débito - LOJA XYZ;-10,00")).json()
    assert preview["ai"]["status"] == "pending"
    answer([move(1, "-10,00", category="hobbies")])
    result = verify(client, headers, preview).json()
    assert result["ai"] == {"status": "done", "agreed": 1, "discarded": 0, "added": 0, "partial": False}
    assert result["questions"] == [] and result["rows"][0]["category"] == "hobbies"
    # A repeated call does not contact the provider again.
    verify(client, headers, preview)
    assert len(sent) == 1


def test_signed_file_wins_and_hallucinations_are_discarded(client, ai):
    headers, answer, _ = ai
    preview = upload(client, headers, csv(f"{D};Compra no débito - LOJA XYZ;-10,00")).json()
    answer([move(1, "-10,00", "in"), move(1, "99,00"), move(77, "10,00"), move(1, "10,00", day=DAY - timedelta(days=1)), {"x": 1}])
    result = verify(client, headers, preview).json()
    assert [(r["amount_cents"], r["kind"]) for r in result["rows"]] == [(1000, "expense")]
    assert result["ai"]["discarded"] >= 3 and result["questions"] == []


def test_unknown_layout_needs_consent_then_ai_then_user(client, ai):
    headers, answer, _ = ai
    data = f"relatorio;livre;x\nem {D};MERCADO SOL;gastou 45,90 hoje\nem {D};COISA;foram 12,00 ali\nem {D};OUTRA;eram 7,00 la\n".encode()
    client.put("/advisor/preferences", headers=headers, json={"ai_statement_consent": False})
    refused = upload(client, headers, data)
    assert refused.status_code == 422 and refused.headers["X-Error-Code"] == "ai_consent_required"
    client.put("/advisor/preferences", headers=headers, json={"ai_statement_consent": True})
    preview = upload(client, headers, data).json()
    assert preview["rows"] == [] and preview["ai"]["status"] == "pending"
    answer([move(1, "45,90", category="mercado"), move(2, "12,00", confidence="low")])
    result = verify(client, headers, preview).json()
    assert [(r["amount_cents"], r["read_by"]) for r in result["rows"]] == [(4590, "ai")]
    questions = {q["id"]: q for q in result["questions"]}
    assert set(questions) == {"line-2", "line-3"} and questions["line-2"]["kind"] == "expense"
    path = f"/imports/{preview['id']}"
    blocked = client.post(path + "/confirm", headers=headers, json={"selected": [0]})
    assert blocked.status_code == 409 and blocked.headers["X-Error-Code"] == "questions_pending"
    incomplete = client.post(path + "/answers", headers=headers, json={"question_id": "line-2", "action": "accept"})
    assert incomplete.status_code == 422
    accepted = client.post(path + "/answers", headers=headers, json={
        "question_id": "line-2", "action": "accept", "on_date": str(DAY), "amount_cents": 1200, "kind": "expense"})
    assert accepted.status_code == 200, accepted.text
    final = client.post(path + "/answers", headers=headers, json={"question_id": "line-3", "action": "ignore"}).json()
    assert final["questions"] == [] and len(final["rows"]) == 2
    done = client.post(path + "/confirm", headers=headers, json={"selected": [0, 1]})
    assert done.json()["imported_count"] == 2


def test_provider_failure_keeps_local_reading_and_drops_empty_preview(client, ai):
    headers, answer, _ = ai
    answer(None)
    preview = upload(client, headers, csv(f"{D};Compra no débito - LOJA;-10,00")).json()
    result = verify(client, headers, preview).json()
    assert result["ai"]["status"] == "failed" and len(result["rows"]) == 1
    empty = upload(client, headers, f"a;b\nem {D};gastou 45,90\n".encode()).json()
    assert verify(client, headers, empty).status_code == 503
    assert client.get(f"/imports/{empty['id']}", headers=headers).status_code == 404


def test_file_without_direction_asks_once(client, ai):
    headers, _, _ = ai
    preview = upload(client, headers, csv(f"{D};IFOOD;45,90", f"{D};NETFLIX;55,90")).json()
    assert [q["type"] for q in preview["questions"]] == ["invert"]
    result = client.post(f"/imports/{preview['id']}/answers", headers=headers,
                         json={"question_id": "invert", "action": "accept"}).json()
    assert {(r["kind"], r["category"]) for r in result["rows"]} == {("expense", "delivery"), ("expense", "streaming")}


def test_other_user_cannot_verify_or_answer(client, ai):
    headers, _, _ = ai
    preview = upload(client, headers, csv(f"{D};IFOOD;45,90")).json()
    other, _ = login(client, "intruso@example.com")
    assert verify(client, other, preview).status_code == 404
    assert client.post(f"/imports/{preview['id']}/answers", headers=other,
                       json={"question_id": "invert", "action": "accept"}).status_code == 404


def test_personal_data_never_reaches_the_provider(client, ai):
    headers, answer, sent = ai
    answer([])
    data = csv(f"{D};Transferência enviada pelo Pix - MARIA APARECIDA SOUZA - 123.456.789-00 - Ag 1234 Conta 56789-0;-10,00",
               f"{D};Pix recebido JOSE CARLOS chave jose@example.com (41) 99999-1234;20,00")
    preview = upload(client, headers, data).json()
    verify(client, headers, preview)
    text = json.dumps(sent, ensure_ascii=False)
    for secret in ("MARIA", "APARECIDA", "SOUZA", "JOSE", "CARLOS", "123.456", "56789", "1234 ", "example.com", "99999"):
        assert secret not in text, secret
    assert "-10,00" in text and D in text


@pytest.mark.parametrize("line,kept", [
    ("04/11 COMPRA CARTAO DEBITO MERCADO SOL 45,90", "MERCADO SOL"),
    ("Cliente: FULANO DE TAL CPF 123.456.789-00", None),
    ("04/11 PIX ENVIADO PADARIA MODELO LTDA 10,00 C", "PADARIA"),
])
def test_redaction(line, kept):
    result = redact(line)
    assert (kept in result) if kept else not any(w in result for w in ("FULANO", "TAL", "123"))


def test_real_request_contract(monkeypatch):
    import httpx

    captured = {}

    def post(self, url, headers, json):
        captured.update(url=url, body=json)
        return httpx.Response(200, request=httpx.Request("POST", url), json={"choices": [{
            "finish_reason": "stop", "message": {"content": '{"movements": []}'}}]})

    monkeypatch.setattr(settings, "gemini_api_key", "k")
    monkeypatch.setattr(httpx.Client, "post", post)
    assert statement_ai.read([f"{D} COMPRA 10,00"]) == ([], 0)
    assert captured["body"]["response_format"]["json_schema"]["strict"] is True
    monkeypatch.setattr(httpx.Client, "post", lambda *a, **k: httpx.Response(429, request=httpx.Request("POST", "https://x")))
    with pytest.raises(statement_ai.AIUnavailable):
        statement_ai.read([f"{D} COMPRA 10,00"])
