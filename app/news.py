"""Five headlines about the economy. Run hourly by the scheduler.

Only the title, the source and the link are kept: the story opens at the original site.
The feed is public (Agência Brasil), but it is still outside data: fixed addresses, bounded size,
no XML entities, no redirects, links only to the same site and plain text only.
"""

import hashlib
import logging
import re
import time
import unicodedata
from datetime import UTC
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import urlsplit

import httpx
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from fastapi import APIRouter, Depends
from sqlalchemy import delete, select

from app.config import settings
from app.db import SessionLocal, get_db
from app.models import NewsItem
from app.monitoring import external
from app.security import current_user

router = APIRouter(tags=["Notícias"])
logger = logging.getLogger("expenses_diary.news")
HOST = "agenciabrasil.ebc.com.br"
FEEDS = {"nacional": f"https://{HOST}/rss/economia/feed.xml", "mundo": f"https://{HOST}/rss/internacional/feed.xml"}
MAX_BYTES, SHOWN, FRESH = 2 * 1024 * 1024, 5, 72 * 3600
# What changes the pocket or the market comes first. Words without accents.
STRONG = ("selic", "copom", "juros", "inflacao", "ipca", "dolar", "ibovespa", "bolsa de valores", "salario minimo", "pib",
          "banco central", "imposto de renda", "reforma tributaria", "desemprego")
GOOD = ("bolsa", "cambio", "credito", "endividamento", "inadimplencia", "fgts", "inss", "aposentad", "pix", "tarifa", "energia",
        "combustive", "gasolina", "cesta basica", "emprego", "orcamento", "tesouro", "poupanca", "13o", "bolsa familia", "imposto",
        "exportac", "petroleo", "industria", "varejo", "consumo", "aluguel")
WORLD = ("fed", "federal reserve", "tarifa", "petroleo", "fmi", "recessao", "banco mundial", "juros", "inflacao", "mercados",
         "bolsas", "dolar", "opep", "guerra comercial", "banco central europeu", "crise financeira", "economia")
NEVER = ("mega-sena", "loteria", "quina", "lotofacil", "concurso", "dupla sena", "timemania")


def plain(text):
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().casefold()


def has(text, words):
    return sum(bool(re.search(r"\b" + re.escape(word), text)) for word in words)


def score(title, section):
    text = plain(title)
    if has(text, NEVER):
        return 0
    if section == "mundo":
        found = has(text, WORLD)
        return 20 + 10 * found if found else 0  # Politics and wars are not news about the economy.
    return 10 + 30 * min(2, has(text, STRONG)) + 10 * min(2, has(text, GOOD))


def parse(content, section, now):
    """Nothing from the feed is trusted: an invalid item is skipped, an invalid file is refused."""
    root = ElementTree.fromstring(content, forbid_dtd=True)
    result = []
    for item in list(root.iter("item"))[:100]:
        title = " ".join(re.sub(r"<[^>]*>|[\x00-\x1f<>]", " ", unescape(item.findtext("title") or "")).split())[:240]
        link = (item.findtext("link") or "").strip()
        try:
            url = urlsplit(link)
            moment = parsedate_to_datetime(item.findtext("pubDate") or "")
            published = int((moment if moment.tzinfo else moment.replace(tzinfo=UTC)).timestamp())
            port = url.port
        except (ValueError, TypeError, OverflowError):
            continue
        if (len(title) < 15 or len(link) > 400 or url.scheme != "https" or url.hostname != HOST or port
                or url.username or url.query or url.fragment or not re.fullmatch(r"/[\w./%-]+", url.path) or not now - FRESH <= published <= now + 3600):
            continue
        points = score(title, section)
        if points:
            result.append(dict(id=hashlib.sha256(link.encode()).hexdigest(), title=title, url=link, section=section,
                               score=points, published_at=min(published, now)))
    return result


def download(url):
    with external.labels("news").time(), httpx.Client(timeout=15, follow_redirects=False) as client:
        with client.stream("GET", url, headers={"User-Agent": "Caderneta/1.0 (leitor de RSS)"}) as response:
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError("unexpected status")
            content = b""
            for chunk in response.iter_bytes():
                content += chunk
                if len(content) > MAX_BYTES:
                    raise ValueError("feed too large")
            return content


def run():
    if not settings.news_enabled:
        return 0
    now, found, failures = int(time.time()), {}, 0
    for section, url in FEEDS.items():
        try:
            for item in parse(download(url), section, now):
                found.setdefault(item["id"], item)
        except (httpx.HTTPError, ValueError, ElementTree.ParseError, DefusedXmlException) as exc:
            failures += 1
            logger.warning("News feed failed section=%s type=%s", section, type(exc).__name__)
    if failures == len(FEEDS):
        raise RuntimeError("news feeds unavailable")  # The previous headlines stay.
    with SessionLocal.begin() as db:
        known = set(db.scalars(select(NewsItem.id).where(NewsItem.id.in_(found))))
        db.add_all(NewsItem(**item) for key, item in found.items() if key not in known)
        db.execute(delete(NewsItem).where(NewsItem.published_at < now - 7 * 86400))
    return len(found)


def choose(rows, now):
    """Mostly national. At most one story from abroad, only when it clearly matters."""
    def rank(row):
        return row.score - (now - row.published_at) / 3600 * 0.6

    chosen, titles, world = [], [], 0
    for row in sorted(rows, key=lambda r: (-rank(r), r.id)):
        words = {w for w in plain(row.title).split() if len(w) > 3}
        if row.section == "mundo" and (world or row.score < 30):
            continue
        if any(len(words & other) >= max(3, 0.6 * min(len(words), len(other))) for other in titles):
            continue  # The same subject again.
        world += row.section == "mundo"
        titles.append(words)
        chosen.append(row)
        if len(chosen) == SHOWN:
            break
    return sorted(chosen, key=lambda r: -r.published_at)


@router.get("/news")
def news(user=Depends(current_user), db=Depends(get_db)):
    now = int(time.time())
    rows = db.scalars(select(NewsItem).where(NewsItem.published_at > now - 7 * 86400).order_by(
        NewsItem.published_at.desc()).limit(300)).all()
    return {"source": "Agência Brasil", "results": [
        {"title": r.title, "url": r.url, "section": r.section, "published_at": r.published_at} for r in choose(rows, now)]}


if __name__ == "__main__":
    print("headlines", run())
