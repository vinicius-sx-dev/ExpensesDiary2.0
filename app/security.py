import secrets
import time

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy import select, update

from app.config import settings
from app.db import get_db
from app.models import GuardianLink, LoginSession, User, UserProfile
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


def signed_in(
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
            select(LoginSession, User, UserProfile, GuardianLink)
            .join(User, User.id == LoginSession.user_id)
            .outerjoin(UserProfile, UserProfile.user_id == User.id)
            .outerjoin(GuardianLink, GuardianLink.minor_id == User.id)
            .where(LoginSession.id == claims["sid"])
        ).first()
        if pair is None:
            raise error
        session, user, profile, link = pair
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
    from app.family import is_minor

    # Not columns: what the age and the guardian allow in this request.
    user.minor = is_minor(profile)
    user.bank_allowed = not user.minor or bool(link and link.bank_allowed)
    user.gate = ("birth_required" if profile is None else None if not user.minor
                 else "guardian_required" if link is None else "account_paused" if link.paused else None)
    # Release the read-only authentication connection before taking independent quota connections.
    db.commit()
    admit([("user", str(user.id), 180, 60), ("session-device", session.device_hash, 180, 60)])
    request.state.session_id = session.id
    return user


GATES = {
    "birth_required": "Informe sua data de nascimento para continuar.",
    "guardian_required": "Sua conta espera a autorização do seu responsável.",
    "account_paused": "Seu responsável pausou esta conta.",
}


def current_user(user=Depends(signed_in)):
    """Every private route uses this one. Only leaving, erasing and the family screen use signed_in."""
    if user.gate:
        raise HTTPException(403, GATES[user.gate], headers={"X-Error-Code": user.gate})
    return user


def adult_only(user=Depends(current_user)):
    if user.minor:
        raise HTTPException(403, "Este recurso não está disponível para menores de 18 anos.",
                            headers={"X-Error-Code": "adult_only"})
    return user


def bank_user(user=Depends(current_user)):
    if not user.bank_allowed:
        raise HTTPException(403, "Peça ao seu responsável para liberar a conexão com bancos.",
                            headers={"X-Error-Code": "bank_not_allowed"})
    return user
