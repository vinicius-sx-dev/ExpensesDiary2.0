"""Merchant extraction shared by API and restricted workers. No I/O or settings.

Names of people in transfers are discarded on purpose; companies and known brands are kept.
"""
import re
import unicodedata

BRANDS = (
    # pattern, display name, category
    (r"ifood|ifd(?=\s?\*)", "iFood", "delivery"),
    (r"rappi", "Rappi", "delivery"),
    (r"ze delivery", "Zé Delivery", "delivery"),
    (r"uber\s?\*?\s?eats", "Uber Eats", "delivery"),
    (r"uber", "Uber", "aplicativo"),
    (r"99\s?(?:app|pop|taxi|\*)|99\s?tecnologia", "99", "aplicativo"),
    (r"netflix", "Netflix", "streaming"),
    (r"spotify", "Spotify", "streaming"),
    (r"disney\s?(?:plus|\+)", "Disney+", "streaming"),
    (r"globoplay", "Globoplay", "streaming"),
    (r"youtube\s?premium|google\s?\*?\s?youtube", "YouTube", "streaming"),
    (r"prime\s?video|amazon\s?prime", "Amazon Prime", "streaming"),
    (r"hbo\s?max", "HBO Max", "streaming"),
    (r"openai|chatgpt", "OpenAI", "servicos_digitais"),
    (r"google\s?one|icloud|apple\.com/bill", "Armazenamento em nuvem", "servicos_digitais"),
    (r"steam(?:games)?|steampowered", "Steam", "jogos"),
    (r"playstation|psn", "PlayStation", "jogos"),
    (r"xbox", "Xbox", "jogos"),
    (r"nintendo", "Nintendo", "jogos"),
    (r"epic\s?games|riot\s?games|garena|nuuvem", "Jogos digitais", "jogos"),
    (r"sympla", "Sympla", "eventos"),
    (r"eventim", "Eventim", "eventos"),
    (r"ingresso\.com|ticketmaster|ticket360", "Ingressos", "eventos"),
    (r"mc\s?donald'?s?|arcos dourados", "McDonald's", "restaurante"),
    (r"burger king", "Burger King", "restaurante"),
    (r"outback", "Outback", "restaurante"),
    (r"droga\s?raia", "Droga Raia", "medicamentos"),
    (r"drogasil", "Drogasil", "medicamentos"),
    (r"pague menos", "Pague Menos", "medicamentos"),
    (r"panvel", "Panvel", "medicamentos"),
    (r"carrefour", "Carrefour", "mercado"),
    (r"assai", "Assaí", "mercado"),
    (r"atacadao", "Atacadão", "mercado"),
    (r"pao de acucar", "Pão de Açúcar", "mercado"),
    (r"petz", "Petz", "racao"),
    (r"cobasi", "Cobasi", "racao"),
    (r"smart\s?fit", "Smart Fit", "academia"),
    (r"sem parar|veloe", "Pedágio", "pedagio"),
    (r"amazon", "Amazon", None),
    (r"mercado\s?livre", "Mercado Livre", None),
    (r"shopee", "Shopee", None),
    (r"magalu|magazine luiza", "Magalu", None),
    (r"aliexpress", "AliExpress", None),
    (r"shein", "Shein", "roupas"),
    (r"booking\.com|airbnb|decolar|latam|gol linhas", "Viagem", "viagem"),
)
WORDS = (
    ("mercado", r"supermercados?|mercado(?! (?:pago|livre|bitcoin))|mercearia|hortifruti|atacarejo|sacolao|acougue"),
    ("padaria", r"padaria|panificadora|confeitaria"),
    ("restaurante", r"restaurante|pizzaria|lanchonete|hamburgueri\w*|burger|churrascaria|sushi|pastelaria|lanches|espetinho"),
    ("cafe", r"cafeteria|cafe|sorveteria|gelateria\w*|acai"),
    ("medicamentos", r"farmacias?|drogarias?|\w*farma"),
    ("gasolina", r"posto|auto ?posto|combustiveis|shell|ipiranga|petrobras"),
    ("eventos", r"ingressos?|casa noturna|boate|balada|adega|choperia"),
    ("beleza", r"barbearia|cabeleireiro|salao de beleza|manicure|estetica"),
    ("academia", r"academia|crossfit"),
    ("estacionamento", r"estacionamento|estapar|zona azul"),
    ("veterinario", r"veterinari[ao]"),
    ("livros", r"livraria"),
    ("roupas", r"calcados|renner|riachuelo|c&a"),
)
DOCUMENT = re.compile(r"[\d•*.]{3,}[./-]?[\d•*]{2,}\S*")
PURCHASE = re.compile(
    r"^(?:compra(?: aprovada)?(?: (?:com|no|de|em))?(?: cartao)?(?: (?:de )?(?:debito|credito))?(?: (?:a vista|via nupay|nacional|visa|mastercard|elo))?"
    r"|(?:pagto|pagamento|debito) cartao(?: (?:de )?(?:debito|credito))?|cartao de debito)\s*[-:|*]?\s+", re.I)
COMPANY = re.compile(r"\b(ltda|s/?a|eireli|me|epp|mei|comercio|servicos|instituicao de pagamento|associacao|instituto|fundacao|prefeitura|municipio|cooperativa)\b\.?", re.I)
TRANSFER = re.compile(r"\b(pix|transferencia|transf|ted|doc)\b", re.I)


def fold(value):
    return "".join(c for c in unicodedata.normalize("NFKD", value or "") if not unicodedata.combining(c)).casefold()


def known(value):
    """Return (brand, category). Two different keyword categories mean no answer."""
    text = fold(value)
    for pattern, name, category in BRANDS:
        if re.search(rf"(?<![a-z0-9])(?:{pattern})(?![a-z])", text):
            return name, category
    found = {category for category, words in WORDS if re.search(rf"\b(?:{words})\b", text)}
    return None, found.pop() if len(found) == 1 else None


def clean(value):
    value = re.sub(r"\bparc(?:ela)?\.?\s*\d{1,2}\s*(?:/|de)\s*\d{1,2}|\b\d{1,2}/\d{1,2}\b", " ", value, flags=re.I)
    value = DOCUMENT.sub(" ", value)
    value = " ".join(value.split()).strip(" -/|*:.")
    if not 2 <= len(value) <= 120 or re.search(r"[<>\x00-\x1f\x7f]|https?://|[\u202a-\u202e\u2066-\u2069]", value, re.I):
        return ""
    return value


VOCABULARY = set("""
pix transferencia transf ted doc tef enviada enviado recebida recebido realizada realizado pelo pela por de da do das dos
no na em com para a o e compra cartao debito credito aprovada pagamento pagto pag fatura boleto pago deposito saque salario
proventos rendimento rendimentos resgate aplicacao estorno estornada devolucao devolvido reembolso tarifa taxa iof juros
multa anuidade mensalidade pacote servicos cheque especial saldo anterior final inicial atual dia disponivel bloqueado total
entradas entrada saidas saida creditos debitos periodo extrato conta corrente poupanca data valor historico descricao
lancamento lancamentos documento tipo hora origem destino forma r$ d c brl limite vencimento minimo parcela parc
automatico automatica guardado dinheiro resgatado emprestimo consignado financiamento seguro imposto darf das inss fgts
energia luz agua gas telefone internet aluguel condominio valor pagar cupom fiscal nota nfc-e recibo comprovante
janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro cofrinho guardado cliente periodo agencia
jan fev mar abr mai jun jul ago set out nov dez
""".split())
NUMERIC = re.compile(r"^[+\-−(]?(?:r\$)?[+\-−]?(?:\d{1,2}[/.\-]\d{1,2}(?:[/.\-]\d{2,4})?|\d{4}-\d{2}-\d{2}|\d{1,2}:\d{2}(?::\d{2})?|\d{1,3}(?:\.\d{3})*,\d{2}|\d+[.,]\d{2}|(?:0?[1-9]|[12]\d|3[01])|20\d{2})[)]?[+\-−cd]?$", re.I)


def redact(line):
    """Keep dates, amounts, banking words and shops. Everything else may identify a person."""
    text = " ".join(line.split())
    # Judge the description without dates and amounts around it.
    label = " ".join(t for t in text.replace("|", " ").split() if not NUMERIC.match(t) and t not in {"R$", "C", "D"})
    keep = set(fold(merchant_from(label)).split())
    if not keep and known(label)[1] and not TRANSFER.search(fold(label)):
        keep = set(fold(clean(label)).split())
    result = []
    for token in text.replace("|", " | ").split():
        plain = fold(token).strip(".,;:*()")
        if token in {"|", "-", "+", "−", "(+)", "(-)", "+R$", "-R$", "−R$"} or NUMERIC.match(token) or plain in VOCABULARY or (plain in keep and not re.search(r"\d{3}", token)):
            result.append(token[:40])
        elif not result or result[-1] != "…":
            result.append("…")
    return " ".join(result)[:240]


INTERNAL = re.compile(
    r"\b(cofrinho|caixinha|dinheiro guardado|dinheiro resgatado|aplicacao|resgate|cdb|rdb|lci|lca|tesouro direto|"
    r"fundo de investimento|bb (?:mm|acoes|rf|renda fixa))\b")
SWEEP = re.compile(r"\b(rende facil|invest\w*\.? (?:com )?resgate autom\w*|aplic\w* aut\w* mais|contamax|invest facil)\b")


def is_owner(text, owner):
    """The counterpart carries the holder's full name: a transfer between own accounts."""
    words, names = fold(text).split(), fold(owner).split()
    return len(names) >= 2 and all(name in words for name in names) and len(words) <= len(names) + 4


def reason_for(label, owner=""):
    plain = fold(label)
    if INTERNAL.search(plain):
        return "internal_transfer"
    if TRANSFER.search(plain) and is_owner(re.sub(r"\b(pix|transf\w*|ted|doc|enviad[oa]|recebid[oa]|[-–])\b|[-\d:/]", " ", plain), owner):
        return "internal_transfer"
    return ""


def merchant_from(description, *, card=False):
    text = " ".join((description or "").split())
    brand, _ = known(text)
    if brand:
        return brand
    # Match on folded text only when folding kept every position.
    folded = fold(text)
    source = folded if len(folded) == len(text) else text
    purchase = PURCHASE.match(source)
    if purchase:
        shop = clean(text[purchase.end():])
        # "Compra no débito" alone names no shop.
        return "" if all(fold(word) in VOCABULARY for word in shop.split()) else shop
    if card:
        return clean(text)
    if TRANSFER.search(source) and COMPANY.search(source):
        for part in re.split(r"\s+-\s+|\s{2,}|:", text):
            words = part.split()
            while words and fold(words[0]).strip(".") in VOCABULARY:
                words.pop(0)
            if len(words) > 1 and COMPANY.search(fold(" ".join(words))):
                return clean(" ".join(words))
    return ""
