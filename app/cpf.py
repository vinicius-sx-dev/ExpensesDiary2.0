"""Official CPF check through Serpro. The number is used once and never stored or logged.

A typed CPF alone proves nothing (ANPD guide, December 2026). Here the Receita Federal must know
the same number, birth date and name. This confirms identity, not kinship: the kinship is declared.
Try the contract with: python -m app.cpf
"""

import base64
import logging
import threading
import time
import unicodedata

import httpx

from app.config import settings
from app.monitoring import external

logger = logging.getLogger("expenses_diary.cpf")
HOST = "https://gateway.apiserpro.serpro.gov.br"
# Serpro publishes the base and the two parameters; confirm this path in the contract page.
PATH = "/consulta-cpf-df/v3/cpf/{cpf}/{birth:%d%m%Y}"
PARTICLES = {"da", "de", "do", "das", "dos", "e"}


class CpfUnavailable(Exception):
    pass


def configured():
    return bool(settings.serpro_consumer_key.strip() and settings.serpro_consumer_secret.strip())


def valid(cpf):
    if len(cpf) != 11 or not cpf.isdigit() or cpf == cpf[0] * 11:
        return False
    for size in (9, 10):
        total = sum(int(d) * (size + 1 - i) for i, d in enumerate(cpf[:size]))
        if (total * 10 % 11) % 10 != int(cpf[size]):
            return False
    return True


def names(text):
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().casefold()
    return [word for word in plain.replace("-", " ").replace("'", "").split() if word not in PARTICLES]


def same_person(typed, official):
    """First and last names must agree, and nothing typed may be missing from the official name."""
    a, b = names(typed), names(official)
    return len(a) >= 2 and len(b) >= 2 and a[0] == b[0] and a[-1] == b[-1] and set(a) <= set(b)


class Serpro:
    def __init__(self):
        self._token, self._expires, self._lock = "", 0.0, threading.Lock()

    def _send(self, method, path, **options):
        try:
            with external.labels("serpro").time(), httpx.Client(timeout=20, follow_redirects=False) as http:
                return http.request(method, HOST + path, **options)
        except httpx.HTTPError as exc:
            logger.warning("Serpro connection failed type=%s", type(exc).__name__)
            raise CpfUnavailable() from None

    def token(self, renew=False):
        with self._lock:
            if renew or time.monotonic() >= self._expires:
                pair = f"{settings.serpro_consumer_key.strip()}:{settings.serpro_consumer_secret.strip()}"
                response = self._send("POST", "/token", data={"grant_type": "client_credentials"},
                                      headers={"Authorization": "Basic " + base64.b64encode(pair.encode()).decode()})
                try:
                    if response.status_code != 200:
                        raise ValueError
                    data = response.json()
                    self._token = str(data["access_token"])
                    self._expires = time.monotonic() + min(3600, int(data.get("expires_in", 3600))) - 60
                except (ValueError, KeyError, TypeError):
                    logger.warning("Serpro refused the credentials status=%s", response.status_code)
                    raise CpfUnavailable() from None
            return self._token

    def confirm(self, cpf, birth, name):
        """True only when the official record is regular and matches everything."""
        if not valid(cpf):
            return False
        path = PATH.format(cpf=cpf, birth=birth)
        response = self._send("GET", path, headers={"Authorization": "Bearer " + self.token(), "Accept": "application/json"})
        if response.status_code == 401:
            response = self._send("GET", path, headers={"Authorization": "Bearer " + self.token(renew=True),
                                                        "Accept": "application/json"})
        if response.status_code in {400, 404}:
            return False
        if response.status_code != 200 or len(response.content) > 65536:
            # 206 means an incomplete record: it is not proof.
            logger.warning("Serpro answered status=%s", response.status_code)
            if response.status_code == 206:
                return False
            raise CpfUnavailable()
        try:
            data = response.json()
            official = [str(data.get(key) or "") for key in ("nome", "nomeSocial")]
            return (str(data["ni"]) == cpf and str(data["situacao"]["codigo"]) == "0"
                    and str(data.get("nascimento") or f"{birth:%d%m%Y}") == f"{birth:%d%m%Y}"
                    and any(same_person(name, value) for value in official))
        except (ValueError, KeyError, TypeError, AttributeError):
            logger.warning("Serpro answered in an unknown format")
            raise CpfUnavailable() from None


client = Serpro()

if __name__ == "__main__":
    if not configured():
        raise SystemExit("Preencha SERPRO_CONSUMER_KEY e SERPRO_CONSUMER_SECRET no .env.")
    client.token(renew=True)
    print("Credenciais aceitas pelo Serpro. Faça uma autorização de teste no app para conferir a consulta.")
