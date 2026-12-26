"""Notices attacks, slows them down and warns the owner.

Every answer of the API is a clue: wrong passwords, codes, forged webhooks, searches for hidden pages.
Clues are added per origin and hour. Above the limit, the origin loses access to the public routes for
one hour and an e-mail is prepared. People already signed in keep working: mobile operators share one
address between many customers. Large floods must be stopped before the API (deploy/nginx, Cloudflare).
"""

import ipaddress
import logging
import re
import threading
import time
from collections import defaultdict

from prometheus_client import Counter
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError

from app.config import settings
from app.db import SessionLocal
from app.models import SecurityEvent
from app.monitoring import registry
from app.quotas import digest

logger = logging.getLogger("expenses_diary.security")
# kind: (events per origin and hour, block the origin, description)
RULES = {
    "password": (25, True, "Muitas senhas erradas"),
    "code": (15, True, "Muitos códigos errados"),
    "scan": (40, True, "Procura por páginas escondidas"),
    "probe": (120, False, "Muitos pedidos de registros que não existem"),
    "flood": (150, True, "Excesso de pedidos"),
    "webhook": (5, True, "Aviso bancário com assinatura falsa"),
    "malformed": (5, True, "Dados montados para derrubar o servidor"),
    "replay": (1, False, "Sessão copiada: um código de acesso antigo foi usado de novo"),
}
# The same attack spread over many addresses.
SPREAD = {"password": 200, "code": 80, "scan": 600, "flood": 1500}
BLOCK = 3600
PUBLIC = re.compile(r"^/(auth/(login|register|verify|refresh|password-reset/)|client-errors|openfinance/webhook)")

suspicious = Counter("ed_suspicious", "Suspicious answers", ["kind"], registry=registry)
_lock = threading.Lock()
_pending: dict[tuple[str, str, str, int], int] = defaultdict(int)
_flushed = 0.0
_blocked: tuple[float, frozenset[str]] = (0.0, frozenset())


def origin(request):
    return request.client.host if request.client else "unknown"


def masked(address):
    """Enough to recognise a network in the server log, not a person."""
    try:
        value = ipaddress.ip_address(address)
    except ValueError:
        return "desconhecido"
    size = 24 if value.version == 4 else 48
    return str(ipaddress.ip_network(f"{value}/{size}", strict=False))


def classify(method, path, status, route):
    if route is None:
        return "scan" if status == 404 else None
    if status == 429:
        return "flood"
    if status in {400, 401, 403, 422}:
        if path == "/auth/login" and status == 401:
            return "password"
        if path in {"/auth/verify", "/auth/password-reset/confirm"} and status == 401:
            return "code"
        if path == "/openfinance/webhook" and status in {400, 401}:
            return "webhook"
    if status == 404 and "{" in route:
        return "probe"
    return None


def note(kind, address):
    """Cheap by design: under an attack, many clues become one write."""
    global _flushed
    suspicious.labels(kind).inc()
    now = time.time()
    with _lock:
        if len(_pending) < 5000:
            _pending[kind, address, masked(address), int(now) // 3600] += 1
        if now - _flushed < 2 and kind != "replay":
            return
        _flushed = now
        batch = dict(_pending)
        _pending.clear()
    flush(batch, int(now))


def drain():
    """Writes what is waiting. Used by the scheduler and by tests."""
    with _lock:
        batch = dict(_pending)
        _pending.clear()
    if batch:
        flush(batch, int(time.time()))


def flush(batch, now):
    try:
        for (kind, address, hint, hour), times in sorted(batch.items()):
            record(kind, digest("origin:" + address), hint, hour, times, now)
    except SQLAlchemyError as exc:
        logger.warning("Security events not saved type=%s", type(exc).__name__)


def record(kind, source, hint, hour, times, now):
    maximum, block, _ = RULES[kind]
    key = digest(f"event:{kind}:{source}:{hour}")
    with SessionLocal() as db:
        row = db.get(SecurityEvent, key, with_for_update=True)
        if row is None:
            row = SecurityEvent(id=key, kind=kind, source=source, hint=hint, hour=hour, times=0, blocked_until=0)
            db.add(row)
        row.times += times
        if row.times >= maximum:
            row.alert = True
            if block:
                row.blocked_until = now + BLOCK
        db.commit()
        total = SPREAD.get(kind)
        if total and row.source != "all":
            spread = db.scalar(select(func.sum(SecurityEvent.times)).where(
                SecurityEvent.kind == kind, SecurityEvent.hour == hour, SecurityEvent.source != "all")) or 0
            everyone = digest(f"event:{kind}:all:{hour}")
            if spread >= total and db.get(SecurityEvent, everyone) is None:
                db.add(SecurityEvent(id=everyone, kind=kind, source="all", hint="vários endereços", hour=hour,
                                     times=int(spread), blocked_until=0, alert=True))
                db.commit()


def blocked(address):
    """Read at most every five seconds, so that a flood does not reach the database."""
    global _blocked
    now = time.time()
    if now - _blocked[0] > 5:
        try:
            with SessionLocal() as db:
                found = frozenset(db.scalars(select(SecurityEvent.source).where(SecurityEvent.blocked_until > int(now)).limit(20000)))
        except SQLAlchemyError:
            found = _blocked[1]
        _blocked = (now, found)
    return bool(_blocked[1]) and digest("origin:" + address) in _blocked[1]


def too_deep(body, maximum=32):
    """Thousands of nested lists would exhaust the reader before any validation."""
    depth, inside, skip = 0, False, False
    for byte in body:
        if inside:
            if skip:
                skip = False
            elif byte == 92:
                skip = True
            elif byte == 34:
                inside = False
        elif byte == 34:
            inside = True
        elif byte in (91, 123):
            depth += 1
            if depth > maximum:
                return True
        elif byte in (93, 125):
            depth -= 1
    return False


def recipient():
    return settings.security_alert_email or settings.error_alert_email


def alerts(send=None):
    """Every five minutes: one e-mail for everything new. Without an address, only the log and metrics."""
    drain()
    with SessionLocal() as db:
        rows = list(db.scalars(select(SecurityEvent).where(
            SecurityEvent.alert.is_(True), SecurityEvent.notified.is_(False)).order_by(SecurityEvent.times.desc()).limit(50)))
        if not rows:
            return 0
        lines = [f"- {RULES[row.kind][2]}: {row.times} vezes, origem {row.hint}"
                 + (", bloqueada por 1 hora" if row.blocked_until else "") for row in rows]
        text = ("A Caderneta percebeu um possível ataque.\n\n" + "\n".join(lines) + "\n\nO que fazer:\n"
                "1. Se a origem foi bloqueada e parou, nada.\n2. Se continuar ou vier de vários endereços, ligue o modo "
                "\"Under Attack\" da Cloudflare ou bloqueie a rede no firewall.\n3. Se houver \"sessão copiada\", ela já foi "
                "encerrada. Várias no mesmo dia pedem investigação.\n\nO endereço completo está no log do Nginx.")
        logger.error("Suspicious activity kinds=%s", ",".join(sorted({row.kind for row in rows})))
        if recipient():
            if send is None:
                from app.mail import send_text as send
            send(recipient(), "Caderneta: possível ataque", text)
        db.execute(update(SecurityEvent).where(SecurityEvent.id.in_([row.id for row in rows])).values(notified=True))
        db.commit()
        return len(rows)
