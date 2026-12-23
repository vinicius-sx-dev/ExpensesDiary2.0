import secrets
import time

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy import select, update

from app.config import settings
from app.db import get_db
from app.models import LoginSession, User
from app.quotas import admit
from app.quotas import digest as digest
from app.quotas import limit as limit

passwords = PasswordHash.recommended()
DUMMY_HASH = passwords.hash(secrets.token_urlsafe(32))
bearer = HTTPBearer(auto_error=False)


def device(request: Request):
    raw = request.headers.get("x-device-id", "")
    try:
        from uuid import UUID

        canonical = str(UUID(raw))
    except ValueError:
        raise HTTPException(400, "Identificador de instalação inválido")
    return digest(canonical)


def auth_limits(request: Request, account: str = ""):
    ip = request.client.host if request.client else "unknown"
    dev = device(request)
    buckets = [("auth-ip", ip, 30, 900), ("auth-device", dev, 20, 900)]
    if account:
        buckets.append(("auth-account", account.lower(), 10, 900))
    admit(buckets)
    return dev


def token_pair(session: LoginSession, refresh: str):
    now = int(time.time())
    access = jwt.encode(
        {
            "sub": str(session.user_id),
            "sid": session.id,
            "rot": session.rotation or 0,
            "iat": now,
            "nbf": now,
            "exp": now + 600,
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "jti": secrets.token_hex(16),
            "type": "access",
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": 600,
    }


def current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db=Depends(get_db),
):
    error = HTTPException(
        401, "Sessão inválida ou expirada", headers={"WWW-Authenticate": "Bearer"}
    )
    if not credentials:
        raise error
    try:
        claims = jwt.decode(
            credentials.credentials,
            settings.jwt_secret,
            algorithms=["HS256"],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": ["sub", "sid", "exp", "iat", "nbf", "iss", "aud", "jti", "type"]},
        )
        if claims["type"] != "access":
            raise error
        pair = db.execute(
            select(LoginSession, User)
            .join(User, User.id == LoginSession.user_id)
            .where(LoginSession.id == claims["sid"])
        ).first()
        if pair is None:
            raise error
        session, user = pair
        if (
            not session
            or session.revoked
            or session.expires_at <= int(time.time())
            or str(session.user_id) != claims["sub"]
            or session.device_hash != device(request)
        ):
            raise error
    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError):
        raise error
    if not session.confirmed and claims.get("rot") == session.rotation:
        # One write per refresh: from now on, reusing the replaced token means theft.
        db.execute(update(LoginSession).where(
            LoginSession.id == session.id, LoginSession.rotation == session.rotation).values(confirmed=True))
    # Release the read-only authentication connection before taking independent quota connections.
    db.commit()
    admit([("user", str(user.id), 180, 60), ("session-device", session.device_hash, 180, 60)])
    request.state.session_id = session.id
    return user
