"""Independent admission transaction. Only HMAC identifiers leave the process."""

import hashlib
import hmac
import time
from functools import lru_cache

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import OperationalError

from app.config import settings
from app.db import SessionLocal
from app.models import RateBucket


def digest(value: str):
    return hmac.new(settings.jwt_secret.encode(), value.encode(), hashlib.sha256).hexdigest()


def deny(wait):
    raise HTTPException(
        429,
        "Muitas tentativas. Aguarde e tente novamente.",
        headers={"Retry-After": str(max(1, wait))},
    )


SCRIPT = """
local wait = 0
for i,k in ipairs(KEYS) do
  if tonumber(redis.call('GET',k) or '0') >= tonumber(ARGV[2*i-1]) then
    wait = math.max(wait,tonumber(ARGV[2*i]))
  end
end
if wait > 0 then return wait end
for i,k in ipairs(KEYS) do
  redis.call('INCR',k)
  redis.call('EXPIRE',k,ARGV[2*i])
end
return 0
"""


@lru_cache(maxsize=2)
def redis_client(url):
    from redis import Redis

    return Redis.from_url(
        url,
        socket_connect_timeout=0.4,
        socket_timeout=0.4,
        retry_on_timeout=False,
        max_connections=16,
    )


def redis_admit(rows, now):
    from redis.exceptions import RedisError

    keys = [f"ed:{{{settings.environment}}}:{key}" for key, _, _ in rows]
    args = [v for _, maximum, end in rows for v in (maximum, end - now)]
    try:
        retry = redis_client(settings.redis_url).eval(SCRIPT, len(keys), *keys, *args)
    except (RedisError, ValueError):
        raise HTTPException(
            503, "Controle de acesso indisponível.", headers={"Retry-After": "1"}
        ) from None
    if retry:
        deny(retry)


def sql_admit(rows, now):
    for attempt in range(3):
        try:
            with SessionLocal.begin() as db:
                wait = 0
                for key, maximum, end in rows:
                    values = dict(key=key, count=0, expires_at=end)
                    if db.get_bind().dialect.name == "mysql":
                        stmt = (
                            mysql_insert(RateBucket)
                            .values(**values)
                            .on_duplicate_key_update(key=key)
                        )
                    else:
                        stmt = sqlite_insert(RateBucket).values(**values).on_conflict_do_nothing()
                    db.execute(stmt)
                    result = db.execute(
                        update(RateBucket)
                        .where(RateBucket.key == key, RateBucket.count < maximum)
                        .values(count=RateBucket.count + 1)
                    )
                    if not result.rowcount:
                        wait = max(wait, end - now)
                if wait:
                    deny(wait)
            return
        except OperationalError as exc:
            if attempt == 2 or exc.orig.args[0] not in (1205, 1213):
                raise
            time.sleep(0.01 * 2**attempt)


def admit(buckets):
    now = int(time.time())
    rows = sorted(
        (digest(f"{scope}:{identity}:{now // seconds}"), maximum, (now // seconds + 1) * seconds)
        for scope, identity, maximum, seconds in buckets
    )
    if not rows or len(set(row[0] for row in rows)) != len(rows):
        raise ValueError("Expected distinct buckets")
    if settings.rate_backend == "redis":
        redis_admit(rows, now)
    else:
        sql_admit(rows, now)


def limit(scope, identity, maximum, seconds):
    admit([(scope, identity, maximum, seconds)])
