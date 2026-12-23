"""Structures seen in real Banco do Brasil and PicPay exports. Every name and value is fictional."""
from uuid import uuid4

import pytest
from test_bank_statement_uploads import pdf
from test_security_finance import login

from app.merchant_text import redact
from app.statement_generic import read_lines, solve
from app.statement_parser import parse

BB = """Extrato de Conta Corrente
Cliente:  BRUNA TESTE FICTICIA
Período:  01 a 20/11/2026                        Agência: 0000-1    Conta: 11111-1
Dia              Lote        Documento                     Histórico                       Valor
31/10/2026                                                 Saldo Anterior                0,00 (+)
03/11/2026       13049       1102041                       BB MM Exemplo Full           50,00 (-)
03/11/2026                   9903                          BB Rende Fácil               50,00 (+)
Rende Facil
03/11/2026       13049                                     Saldo do dia                  0,00 (+)
10/11/2026       13105       121001                        Pix - Enviado               357,57 (-)
10/11 22:27 BRUNA TESTE FICTICIA
10/11/2026                   9903                          BB Rende Fácil              357,57 (+)
10/11/2026       14049                                     Saldo do dia                  0,00 (+)
17/11/2026       73389       226973389114938               Compra com Cartão            110,00 (-)
17/11 11:49 SUPERMERCADO EXEMPLO
17/11/2026       99020       600495000034907               Transferência recebida       810,00 (+)
16/11 12:31 OUTRA PESSOA
Extrato de Conta Corrente
Cliente: BRUNA TESTE FICTICIA
17/11/2026                   9903                          BB Rende Fácil              700,00 (-)
17/11/2026                                                 S A L D O                     0,00 (+)
Informações Adicionais
Invest. Resgate Autom.                                                                  410,04 (+)
Saldo                                                                                   410,04 (+)""".splitlines()


def test_bb_signs_sweeps_own_transfers_and_daily_balances():
    rows = read_lines(BB)
    assert [(r["kind"], r["amount_cents"], r.get("review_reason")) for r in rows] == [
        ("expense", 5000, "internal_transfer"), ("expense", 35757, "internal_transfer"),
        ("expense", 11000, None), ("income", 81000, None)]
    assert rows.notes["balanced"] == 1 and rows.notes["sweep_rows"] == 3
    assert rows[2]["context"] == {"merchant": "SUPERMERCADO EXEMPLO", "occurred_at": "2026-11-17T11:49:00-03:00"}
    # Posted on another day: the hour belongs to a different date and is not used.
    assert "context" not in rows[3]
    changed = [line.replace("810,00", "811,00") for line in BB]
    assert read_lines(changed).notes["totals_mismatch"] == 1


def picpay(balance="1.000,00"):
    return pdf([
        "Bruna Teste Ficticia",
        "CPF: 111.111.111-11  Conta: 1-0",
        "12 de novembro 2026     Saldo ao final do dia: R$ " + balance,
        "Hora     Tipo     Origem / Destino     Forma de pagamento     Valor",
        "Compra no crédito de R$",
        "21:41     Guardado no cofrinho     125.00 em Loja     Com saldo     -R$ 114,00",
        "10:00     Tipo que ainda nao existe     FULANA DE TAL     Com saldo     -R$ 6,00",
        "09:00     Pix recebido     BRUNA TESTE FICTICIA     +R$ 20,00",
        "11 de novembro 2026     Saldo ao final do dia: R$ 1.100,00",
        "Hora     Tipo     Origem / Destino     Forma de pagamento     Valor",
        "08:00     Compra realizada     Padaria Um Cidade Nova     Com saldo     -R$ 5,00",
        "Bra",
        "07:00     Compra realizada     Mercado Dois Cidade Nova Bra     Com saldo     -R$ 5,00",
        "06:00     Compra realizada     Bar Tres Cidade Nova Bra     Com saldo     -R$ 5,00",
    ])


def test_picpay_new_types_city_suffix_and_balance():
    rows = parse(picpay(), "pdf", "PICPAY")
    assert rows.notes == {"balanced": 1}
    assert [r.get("review_reason") for r in rows[:3]] == ["internal_transfer", None, "internal_transfer"]
    assert [r["context"].get("merchant") for r in rows[1:]] == [None, None, "Padaria Um", "Mercado Dois", "Bar Tres"]
    assert "FULANA" not in str(rows) and "counterpart" not in str(rows)
    assert parse(picpay("999,99"), "pdf", "PICPAY").notes == {"totals_mismatch": 1}


def item(cents, direction=0):
    return {"cents": cents, "direction": direction, "proof": "verb"}


def test_balance_solves_only_unique_answers():
    a, b = item(100), item(30)
    assert solve([("balance", 0), ("item", a), ("item", b), ("balance", 70)]) == (1, 1, 1)
    assert (a["direction"], b["direction"]) == (1, -1)
    c, d = item(50), item(50)
    assert solve([("balance", 0), ("item", c), ("item", d), ("balance", 0)]) == (0, 0, 0)
    assert c["direction"] == d["direction"] == 0  # Two answers fit: ask instead of guessing.
    assert solve([("item", item(1, 1))]) == (0, 0, 0)


def test_owner_can_say_it_was_not_an_own_transfer(client):
    headers, _ = login(client)
    data = "Data;Descrição;Valor\n03/11/2026;Aplicação CDB;-50,00\n03/11/2026;Compra no débito - LOJA;-10,00\n".encode()
    preview = client.post("/imports/preview?format=csv", content=data, headers={**headers, "Content-Type": "text/csv"}).json()
    assert preview["rows"][0]["review_reason"] == "internal_transfer"
    path = f"/imports/{preview['id']}/confirm"
    assert client.post(path, headers=headers, json={"selected": [0]}).status_code == 422
    assert client.post(path, headers=headers, json={"selected": [0], "links": [
        {"index": 0, "as_regular": True, "counterpart_account_id": None}]}).status_code == 422
    done = client.post(path, headers=headers, json={"selected": [0, 1], "links": [{"index": 0, "as_regular": True}]})
    assert done.json()["imported_count"] == 2, uuid4()


@pytest.mark.parametrize("line,secret", [
    ("22:24 Pix enviado IZAURA DE EXEMPLO Com saldo −R$ 29,00", "IZAURA"),
    ("Período: 01 a 23/12/2026 Agência: 0000-1 Conta: 11111-1", "11111"),
    ("10/11 22:27 BRUNA TESTE FICTICIA", "BRUNA"),
])
def test_real_lines_are_redacted_but_keep_the_sign(line, secret):
    assert secret not in redact(line)
    assert "29,00" not in line or "−R$ 29,00" in redact(line)


def test_same_period_in_another_format_marks_transfers_as_duplicates(client):
    headers, _ = login(client)
    account = client.post("/accounts", headers=headers, json={
        "request_id": str(uuid4()), "label": "Banco", "opening_cents": 0, "opening_date": "2026-11-01"}).json()["id"]
    base = "Data;Descrição;Valor\n03/11/2026;Aplicação CDB;-50,00\n"

    def preview(text):
        return client.post("/imports/preview?format=csv", content=text.encode(), headers={**headers, "Content-Type": "text/csv"}).json()

    first = preview(base)
    done = client.post(f"/imports/{first['id']}/confirm", headers=headers, json={
        "selected": [0], "account_id": account, "links": [{"index": 0, "counterpart_account_id": None}]})
    assert done.status_code == 200, done.text
    again = preview(base + "04/11/2026;Aplicação CDB;-50,00\n")
    assert [r["possible_duplicate"] for r in again["rows"]] == [True, False]
