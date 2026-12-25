import hmac
import re
import secrets
import time
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app import guard
from app.config import settings
from app.crypto import seal, unseal
from app.db import get_db
from app.family import check_birth, create_profile, invite, limits_for, send_invite
from app.mail import send_code
from app.models import (
    LoginChallenge,
    LoginSession,
    PasswordReset,
    PendingRegistration,
    PushDevice,
    User,
)
from app.schemas import (
    Login,
    Profile,
    Refresh,
    Register,
    ResetPassword,
    ResetRequest,
    UserRead,
    Verify,
)
from app.security import (
    DUMMY_HASH,
    auth_limits,
    current_user,
    digest,
    passwords,
    signed_in,
    token_pair,
)

router = APIRouter(prefix="/auth", tags=["Autenticação"])


def registration_key(email, device_hash):
    return digest(f"register:{device_hash}:{email}")


@router.post("/register", status_code=202)
def register(payload: Register, request: Request, db=Depends(get_db)):
    if not settings.registration_enabled:
        raise HTTPException(403, "Novos cadastros estão temporariamente indisponíveis.")
    email = str(payload.email).lower()
    dev = auth_limits(request, email)
    guardian = str(payload.guardian_email).lower() if payload.guardian_email else None
    minor = check_birth(payload.birth_date, guardian, email, payload.store_upper_age)
    hashed = passwords.hash(payload.password)
    response = {"message": "Se o cadastro puder ser realizado, acesse com e-mail e senha."}
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        return response
    key = registration_key(email, dev)
    pending = db.get(PendingRegistration, key, with_for_update=True)
    if pending is None:
        pending = PendingRegistration(key=key)
        db.add(pending)
    pending.protected_data = seal({"name": payload.name, "email": email, "password_hash": hashed,
                                   "birth": payload.birth_date.isoformat(), "signal": payload.store_upper_age,
                                   "guardian": guardian if minor else None},
                                  0, "registration", key)
    pending.expires_at = int(time.time()) + 3600
    pending.challenge_id = pending.challenge_expires_at = pending.code_hash = None
    pending.attempts = 0
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
    return response


def issue_registration_code(db, pending, email):
    code = f"{secrets.randbelow(1_000_000):06d}"
    challenge_id = secrets.token_hex(32)
    pending.challenge_id = challenge_id
    pending.attempts = 0
    pending.challenge_expires_at = min(int(time.time()) + 300, pending.expires_at)
    pending.code_hash = digest("registration:" + challenge_id + code)
    deliver_code(db, email, code, challenge_id)
    return {"challenge_id": challenge_id, "expires_in": max(0, pending.challenge_expires_at - int(time.time()))}


def deliver_code(db, email, code, challenge_id):
    db.commit()
    try:
        send_code(email, code)
    except Exception:
        db.execute(delete(LoginChallenge).where(LoginChallenge.id==challenge_id))
        db.execute(delete(PasswordReset).where(PasswordReset.id==challenge_id))
        db.execute(update(PendingRegistration).where(PendingRegistration.challenge_id==challenge_id)
                   .values(code_hash=None,challenge_id=None,challenge_expires_at=None))
        db.commit()
        raise HTTPException(503, "Não foi possível enviar o código. Tente novamente mais tarde.") from None


@router.post("/login")
def login(payload: Login, request: Request, db=Depends(get_db)):
    email = str(payload.email).lower()
    dev = auth_limits(request, email)
    uid = db.scalar(select(User.id).where(User.email == email))
    user = db.get(User, uid, with_for_update=True) if uid is not None else None
    if not user:
        pending = db.get(PendingRegistration, registration_key(email, dev), with_for_update=True)
        valid_pending = settings.registration_enabled and pending and pending.expires_at > int(time.time())
        material = unseal(pending.protected_data, 0, "registration", pending.key) if valid_pending else None
        if not passwords.verify(payload.password, material["password_hash"] if material else DUMMY_HASH) or not material:
            raise HTTPException(401, "Credenciais inválidas")
        return issue_registration_code(db, pending, email)
    if not passwords.verify(payload.password, user.password_hash):
        raise HTTPException(401, "Credenciais inválidas")
    # Serialize new challenges per account; only the most recent challenge stays active.
    db.execute(
        update(LoginChallenge).where(LoginChallenge.user_id == user.id).values(consumed=True)
    )
    code = f"{secrets.randbelow(1_000_000):06d}"
    challenge_id = secrets.token_hex(32)
    challenge = LoginChallenge(
        id=challenge_id,
        user_id=user.id,
        device_hash=dev,
        code_hash=digest(challenge_id + code),
        expires_at=int(time.time()) + 300,
    )
    db.add(challenge)
    deliver_code(db, user.email, code, challenge_id)
    return {"challenge_id": challenge_id, "expires_in": 300}


@router.post("/verify")
def verify(payload: Verify, request: Request, db=Depends(get_db)):
    dev = auth_limits(request)
    uid = db.scalar(select(LoginChallenge.user_id).where(LoginChallenge.id == payload.challenge_id))
    error = HTTPException(401, "Código inválido ou expirado")
    if uid is None:
        return verify_registration(db, dev, payload, error, device_label(request))
    db.get(User, uid, with_for_update=True)
    challenge = db.get(LoginChallenge, payload.challenge_id, with_for_update=True)
    if (
        not challenge
        or challenge.consumed
        or challenge.attempts >= 5
        or challenge.expires_at <= int(time.time())
        or challenge.device_hash != dev
    ):
        raise error
    challenge.attempts += 1
    if not hmac.compare_digest(challenge.code_hash, digest(challenge.id + payload.code)):
        db.commit()
        raise error
    challenge.consumed = True
    return create_session(db, challenge.user_id, dev, device_label(request))


def verify_registration(db, dev, payload, error, label):
    if not settings.registration_enabled:
        raise error
    pending = db.scalar(select(PendingRegistration).where(
        PendingRegistration.challenge_id == payload.challenge_id,
    ).with_for_update())
    if (not pending or pending.attempts >= 5 or not pending.challenge_expires_at
            or pending.challenge_expires_at <= int(time.time())):
        raise error
    material = unseal(pending.protected_data, 0, "registration", pending.key)
    if not hmac.compare_digest(pending.key, registration_key(material["email"], dev)):
        raise error
    pending.attempts += 1
    expected = digest("registration:" + payload.challenge_id + payload.code)
    if not hmac.compare_digest(pending.code_hash, expected):
        db.commit()
        raise error
    user = User(name=material["name"], email=material["email"], password_hash=material["password_hash"])
    db.add(user)
    guardian = material["guardian"]
    try:
        db.flush()
        db.delete(pending)
        create_profile(db, user.id, date.fromisoformat(material["birth"]), bool(guardian), material["signal"])
        if guardian:
            invite(db, user, guardian)
        name = user.name
        pair = create_session(db, user.id, dev, label)
    except IntegrityError:
        db.rollback()
        raise error from None
    if guardian:
        try:
            limits_for(user.id, guardian)
        except HTTPException:
            return pair  # The minor can send it again later.
        send_invite(guardian, name)
    return pair


SESSION_IDLE = 30 * 86400  # Without opening the app.
SESSION_LIMIT = 180 * 86400  # Then the e-mail code is asked again, even in daily use.


def device_label(request):
    """Phone model shown in the list of devices. Plain characters only."""
    return " ".join(re.sub(r"[^\w .()+-]", " ", request.headers.get("X-Device-Name", ""), flags=re.A).split())[:60]


def create_session(db, uid, dev, label=""):
    raw = secrets.token_urlsafe(48)
    session = LoginSession(
        id=secrets.token_hex(32),
        user_id=uid,
        device_hash=dev,
        refresh_hash=digest(raw),
        expires_at=int(time.time()) + SESSION_IDLE,
        device_label=label,
    )
    db.add(session)
    db.commit()
    return token_pair(session, session.id + "." + raw)


@router.post("/password-reset/request", status_code=202)
def request_reset(payload: ResetRequest, request: Request, db=Depends(get_db)):
    email = str(payload.email).lower()
    dev = auth_limits(request, email)
    challenge_id = secrets.token_hex(32)
    uid = db.scalar(select(User.id).where(User.email == email))
    user = db.get(User, uid, with_for_update=True) if uid is not None else None
    if user is not None:
        db.execute(update(PasswordReset).where(
            PasswordReset.user_id == user.id, PasswordReset.device_hash == dev,
        ).values(consumed=True))
        code = f"{secrets.randbelow(1_000_000):06d}"
        db.add(PasswordReset(id=challenge_id, user_id=user.id, device_hash=dev,
                             code_hash=digest("reset:" + challenge_id + code),
                             expires_at=int(time.time()) + 300))
        try:
            deliver_code(db, email, code, challenge_id)
        except HTTPException:
            # Keep public status and response uniform for arbitrary email addresses.
            pass
    return {"challenge_id": challenge_id, "message": "Se possível, enviaremos um código de recuperação."}


@router.post("/password-reset/confirm", status_code=204)
def confirm_reset(payload: ResetPassword, request: Request, db=Depends(get_db)):
    dev = auth_limits(request)
    error = HTTPException(401, "Código inválido ou expirado")
    uid = db.scalar(select(PasswordReset.user_id).where(PasswordReset.id == payload.challenge_id))
    if uid is None:
        raise error
    user = db.get(User, uid, with_for_update=True)
    row = db.get(PasswordReset, payload.challenge_id, with_for_update=True)
    if (not user or not row or row.consumed or row.device_hash != dev
            or row.attempts >= 5 or row.expires_at <= int(time.time())):
        raise error
    row.attempts += 1
    if not hmac.compare_digest(row.code_hash, digest("reset:" + row.id + payload.code)):
        db.commit()
        raise error
    user.password_hash = passwords.hash(payload.password)
    db.execute(update(PasswordReset).where(PasswordReset.user_id == uid).values(consumed=True))
    db.execute(update(LoginChallenge).where(LoginChallenge.user_id == uid).values(consumed=True))
    db.execute(update(LoginSession).where(LoginSession.user_id == uid).values(revoked=True))
    db.execute(delete(PushDevice).where(PushDevice.user_id == uid))
    db.commit()


@router.post("/refresh")
def refresh(payload: Refresh, request: Request, db=Depends(get_db)):
    dev = auth_limits(request)
    try:
        sid, raw = payload.refresh_token.split(".", 1)
    except ValueError:
        raise HTTPException(401, "Sessão inválida")
    session = db.scalar(select(LoginSession).where(LoginSession.id == sid).with_for_update())
    if (
        not session
        or session.revoked
        or session.expires_at <= int(time.time())
        or session.device_hash != dev
    ):
        raise HTTPException(401, "Sessão inválida")
    received = digest(raw)
    if hmac.compare_digest(session.refresh_hash, received):
        session.previous_hash = received
    elif session.confirmed or not hmac.compare_digest(session.previous_hash or "", received):
        # The newer pair is already in use, so this copy is a replay.
        session.revoked = True
        db.commit()
        guard.note("replay", guard.origin(request))
        raise HTTPException(401, "Sessão inválida")
    # Otherwise the last answer was lost on the way: issue another pair for the same token.
    now = int(time.time())
    raw = secrets.token_urlsafe(48)
    session.refresh_hash = digest(raw)
    session.rotation = (session.rotation or 0) + 1
    session.confirmed = False
    session.last_used_at = now
    session.expires_at = max(session.expires_at, min(now + SESSION_IDLE, session.created_at + SESSION_LIMIT))
    if label := device_label(request):
        session.device_label = label
    db.commit()
    return token_pair(session, session.id + "." + raw)


@router.post("/logout", status_code=204)
def logout(request: Request, user=Depends(signed_in), db=Depends(get_db)):
    db.execute(
        update(LoginSession)
        .where(LoginSession.id == request.state.session_id, LoginSession.user_id == user.id)
        .values(revoked=True)
    )
    db.execute(delete(PushDevice).where(PushDevice.user_id == user.id, PushDevice.session_id == request.state.session_id))
    db.commit()


@router.post("/logout-all", status_code=204)
def logout_all(user=Depends(signed_in), db=Depends(get_db)):
    db.execute(update(LoginSession).where(LoginSession.user_id == user.id).values(revoked=True))
    db.execute(delete(PushDevice).where(PushDevice.user_id == user.id))
    db.commit()


@router.get("/sessions")
def sessions(request: Request, user=Depends(signed_in), db=Depends(get_db)):
    rows = db.scalars(select(LoginSession).where(
        LoginSession.user_id == user.id, LoginSession.revoked.is_(False),
        LoginSession.expires_at > int(time.time()),
    ).order_by(LoginSession.last_used_at.desc()).limit(100))
    return [{"id": row.id, "expires_at": row.expires_at, "current": row.id == request.state.session_id,
             "device": row.device_label, "last_used_at": row.last_used_at} for row in rows]


@router.delete("/sessions/{session_id}", status_code=204)
def end_session(session_id: str, user=Depends(signed_in), db=Depends(get_db)):
    """Disconnect one device, such as a lost phone. Unknown ids answer the same way."""
    db.execute(update(LoginSession).where(
        LoginSession.id == session_id, LoginSession.user_id == user.id).values(revoked=True))
    db.execute(delete(PushDevice).where(PushDevice.user_id == user.id, PushDevice.session_id == session_id))
    db.commit()


@router.get("/me", response_model=UserRead)
def me(user=Depends(signed_in)):
    return user


@router.patch("/me", response_model=UserRead)
def profile(payload: Profile, user=Depends(current_user), db=Depends(get_db)):
    user.name = payload.name.strip()
    if len(user.name) < 2:
        raise HTTPException(422, "Nome inválido")
    db.commit()
    return user
