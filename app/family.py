"""Accounts from 12 to 17 years old: authorization, supervision and limits.

Rules (docs/MENORES.md): no use before the authorization; the guardian is an adult with an account,
signed in with the invited e-mail, whose CPF the Receita Federal confirms; the guardian sees totals and
goals, never each purchase; the minor always sees what is visible and every action taken.
"""

import time
from datetime import date
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import EmailStr, Field, field_validator
from sqlalchemy import func, select

from app import cpf
from app.balance import balance_at
from app.config import settings
from app.crypto import seal, unseal
from app.db import SessionLocal, get_db
from app.mail import send_text
from app.models import (
    Entry,
    Goal,
    GuardianInvite,
    GuardianLink,
    PluggyItem,
    User,
    UserProfile,
)
from app.reserves import reserve_total
from app.schemas import Strict, today
from app.security import current_user, digest, limit, passwords, signed_in

router = APIRouter(prefix="/family", tags=["Família"])
MIN_AGE, ADULT = 12, 18
CONSENT_VERSION = "2026-12"
WAIT_FIRST, WAIT_AGAIN = 7 * 86400, 30 * 86400
INVITE = 7 * 86400
SEES = ["Total que entrou e saiu no mês", "Saldo registrado", "Nome e progresso dos objetivos"]
BLOCKED = ["Plano pago", "Comparação de empréstimos", "Leitura de extratos e comentários por IA"]


def age(birth, on=None):
    on = on or today()
    return on.year - birth.year - ((on.month, on.day) < (birth.month, birth.day))


def available():
    return settings.minors_enabled and cpf.configured()


def refuse(status, code, detail):
    return HTTPException(status, detail, headers={"X-Error-Code": code})


def check_birth(birth, guardian_email, own_email, signal=None):
    """Shared by the registration and by accounts older than this rule. Returns True for a minor."""
    years = age(birth)
    if years < 0 or years > 120:
        raise refuse(422, "birth_invalid", "Confira a data de nascimento.")
    if years < MIN_AGE:
        raise refuse(403, "too_young", "O app ainda não aceita contas de menores de 12 anos.")
    if years >= ADULT:
        # The store knows a younger age: the most protective information wins.
        if signal is not None and signal < ADULT:
            raise refuse(409, "age_conflict", "A idade informada não combina com a da sua conta na loja de "
                         "aplicativos. Corrija na loja ou informe a data de nascimento certa.")
        return False
    if not available():
        raise refuse(403, "minors_unavailable", "Contas para menores de 18 anos ainda não estão disponíveis.")
    if not guardian_email:
        raise refuse(422, "guardian_needed", "Informe o e-mail do seu responsável.")
    if guardian_email == own_email:
        raise refuse(422, "guardian_needed", "O e-mail do responsável deve ser diferente do seu.")
    return True


def create_profile(db, uid, birth, minor, signal=None):
    row = UserProfile(user_id=uid, minor=minor, purge_at=int(time.time()) + WAIT_FIRST if minor else None)
    row.data = {"birth": birth.isoformat(), "declared_at": int(time.time()), "store_signal": signal}
    db.add(row)
    return row


def is_minor(profile):
    return bool(profile and profile.minor and age(date.fromisoformat(profile.data["birth"])) < ADULT)


def invite(db, minor, email):
    row = db.get(GuardianInvite, minor.id)
    if row is None:
        row = GuardianInvite(minor_id=minor.id)
        db.add(row)
    row.email_hash = digest("guardian:" + email)
    row.protected_email = seal(email, minor.id, "guardian_email", minor.id)
    row.expires_at = int(time.time()) + INVITE


def send_invite(email, name):
    """Best effort: the minor can ask to send it again."""
    first = name.split()[0][:40]
    try:
        send_text(email, "Autorização para usar a Caderneta", (
            f"{first} informou este e-mail como o do seu responsável e quer usar a Caderneta, "
            "um aplicativo para aprender a organizar o próprio dinheiro.\n\n"
            "Sem a sua autorização, a conta não funciona e é apagada em 7 dias.\n\n"
            "Para decidir:\n1. Instale a Caderneta.\n2. Entre ou crie sua conta com este mesmo e-mail.\n"
            "3. Abra Configurações, Família.\n\n"
            "Nunca pedimos senha, código ou CPF por e-mail. Se você não conhece essa pessoa, ignore a mensagem."))
        return True
    except Exception:
        return False


def limits_for(minor_id, email):
    limit("guardian-invite", str(minor_id), 3, 86400)
    limit("guardian-target", email, 3, 86400)
    limit("guardian-global", "all", 200, 3600)


def link_of(db, minor_id):
    return db.scalar(select(GuardianLink).where(GuardianLink.minor_id == minor_id))


def remember(link, action, when=None):
    data = link.data
    data["events"] = ([{"at": when or int(time.time()), "action": action}] + data.get("events", []))[:50]
    link.data = data


def masked(email):
    name, _, host = email.partition("@")
    return f"{name[:2]}{'•' * max(1, len(name) - 2)}@{host}"


@router.get("/me")
def mine(user=Depends(signed_in), db=Depends(get_db)):
    """Open even before the authorization: it explains what is missing."""
    result = {"state": user.gate or "ok", "minor": user.minor, "minors_available": available(), "guardian": None, "invite": None}
    if user.minor:
        link = link_of(db, user.id)
        waiting = db.get(GuardianInvite, user.id)
        if link:
            result["guardian"] = {"name": db.get(User, link.guardian_id).name, "since": link.created_at,
                                  "bank_allowed": link.bank_allowed, "sees": SEES, "blocked": BLOCKED,
                                  "events": link.data.get("events", [])[:20]}
        elif waiting:
            email = unseal(waiting.protected_email, user.id, "guardian_email", user.id)
            result["invite"] = {"email": masked(email), "expires_at": waiting.expires_at}
    return result


class Birth(Strict):
    birth_date: date
    guardian_email: EmailStr | None = None


@router.post("/birth", status_code=204)
def set_birth(payload: Birth, user=Depends(signed_in), db=Depends(get_db)):
    """Only for accounts created before the birth date was required. It cannot be changed later."""
    limit("birth", str(user.id), 5, 86400)
    if db.get(UserProfile, user.id):
        raise HTTPException(409, "A data de nascimento já foi informada. Para corrigir, fale com o atendimento.")
    email = str(payload.guardian_email).lower() if payload.guardian_email else None
    minor = check_birth(payload.birth_date, email, user.email)
    if minor:
        limits_for(user.id, email)
    create_profile(db, user.id, payload.birth_date, minor)
    if minor:
        invite(db, user, email)
    db.commit()
    if minor:
        send_invite(email, user.name)


class Invitation(Strict):
    guardian_email: EmailStr


@router.post("/invite", status_code=202)
def resend(payload: Invitation, user=Depends(signed_in), db=Depends(get_db)):
    if not user.minor or link_of(db, user.id):
        raise HTTPException(409, "Esta conta não está esperando uma autorização.")
    if not available():
        raise refuse(403, "minors_unavailable", "Contas para menores de 18 anos ainda não estão disponíveis.")
    email = str(payload.guardian_email).lower()
    if email == user.email:
        raise HTTPException(422, "O e-mail do responsável deve ser diferente do seu.")
    limits_for(user.id, email)
    invite(db, user, email)
    profile = db.get(UserProfile, user.id)
    profile.purge_at = max(profile.purge_at or 0, int(time.time()) + WAIT_FIRST)
    db.commit()
    return {"sent": send_invite(email, user.name)}


# --- the guardian


def adult(user=Depends(current_user)):
    if user.minor:
        raise HTTPException(403, "Somente um adulto pode autorizar.")
    return user


@router.get("/invitations")
def invitations(user=Depends(adult), db=Depends(get_db)):
    """Only the owner of the invited e-mail, proved at sign-in, sees the request."""
    rows = db.execute(select(User, UserProfile).join(GuardianInvite, GuardianInvite.minor_id == User.id).join(
        UserProfile, UserProfile.user_id == User.id).where(
        GuardianInvite.email_hash == digest("guardian:" + user.email), GuardianInvite.expires_at > int(time.time()),
    ).order_by(User.id).limit(10)).all()
    return [{"minor_id": minor.id, "name": minor.name, "age": age(date.fromisoformat(profile.data["birth"])),
             "sees": SEES, "blocked": BLOCKED, "version": CONSENT_VERSION} for minor, profile in rows if is_minor(profile)]


class Acceptance(Strict):
    password: str = Field(min_length=1, max_length=128)
    legal_name: str = Field(min_length=5, max_length=120)
    cpf: str = Field(max_length=14)
    relationship: Literal["mae", "pai", "tutor", "guarda"]
    is_guardian: Literal[True]
    accepts_data_use: Literal[True]
    version: Literal["2026-12"]
    bank_allowed: bool = Field(default=False, strict=True)

    @field_validator("cpf")
    @classmethod
    def digits(cls, value):
        value = "".join(c for c in value if c.isdigit())
        if not cpf.valid(value):
            raise ValueError("CPF inválido")
        return value


@router.post("/invitations/{minor_id}/accept", status_code=201)
def accept(minor_id: int, payload: Acceptance, user=Depends(adult), db=Depends(get_db)):
    limit("guardian-accept", str(user.id), 5, 3600)
    limit("guardian-accept-day", str(user.id), 10, 86400)
    if not available():
        raise refuse(503, "minors_unavailable", "A verificação de CPF não está disponível agora.")
    if not passwords.verify(payload.password, user.password_hash):
        raise HTTPException(403, "Senha incorreta.")
    waiting = select(GuardianInvite).where(
        GuardianInvite.minor_id == minor_id, GuardianInvite.email_hash == digest("guardian:" + user.email),
        GuardianInvite.expires_at > int(time.time()))
    if db.scalar(waiting) is None:
        raise HTTPException(404, "Pedido não encontrado.")
    uid = user.id
    birth = date.fromisoformat(db.get(UserProfile, uid).data["birth"])
    db.rollback()  # No connection is held while the official service answers.
    try:
        confirmed = cpf.client.confirm(payload.cpf, birth, payload.legal_name)
    except cpf.CpfUnavailable:
        raise refuse(503, "cpf_unavailable", "A consulta oficial não respondeu. Nada foi autorizado; tente mais tarde.") from None
    if not confirmed:
        raise refuse(422, "cpf_mismatch", "O CPF, o nome completo e a data de nascimento da sua conta não "
                     "combinam com o registro oficial. Confira e tente de novo.")
    row = db.scalar(waiting.with_for_update())
    profile = db.get(UserProfile, minor_id, with_for_update=True)
    if row is None or not is_minor(profile) or link_of(db, minor_id):
        raise HTTPException(404, "Pedido não encontrado.")
    now = int(time.time())
    link = GuardianLink(id=str(uuid4()), guardian_id=uid, minor_id=minor_id, bank_allowed=payload.bank_allowed, created_at=now)
    link.data = {
        "relationship": payload.relationship, "version": CONSENT_VERSION, "accepted_at": now,
        "evidence": {"method": "serpro-consulta-cpf-v3", "matched": ["cpf", "nascimento", "nome"], "at": now,
                     "cpf_digest": digest("cpf:" + payload.cpf)},
        "events": [{"at": now, "action": "authorized_with_bank" if payload.bank_allowed else "authorized"}]}
    db.add(link)
    db.delete(row)
    profile.purge_at = None
    db.commit()
    return {"minor_id": minor_id}


@router.post("/invitations/{minor_id}/decline", status_code=204)
def decline(minor_id: int, user=Depends(adult), db=Depends(get_db)):
    row = db.scalar(select(GuardianInvite).where(
        GuardianInvite.minor_id == minor_id, GuardianInvite.email_hash == digest("guardian:" + user.email)))
    if row is None:
        raise HTTPException(404, "Pedido não encontrado.")
    db.delete(row)
    db.commit()


def supervised(db, guardian_id, minor_id, lock=False):
    """The link ends by itself on the 18th birthday."""
    query = select(GuardianLink).where(GuardianLink.guardian_id == guardian_id, GuardianLink.minor_id == minor_id)
    link = db.scalar(query.with_for_update() if lock else query)
    if link is None or not is_minor(db.get(UserProfile, minor_id)):
        raise HTTPException(404, "Conta não encontrada.")
    return link


def summary(db, uid):
    now = today()
    totals = dict(db.execute(select(Entry.kind, func.sum(Entry.amount_cents)).where(
        Entry.user_id == uid, Entry.on_date.between(now.replace(day=1), now)).group_by(Entry.kind)).all())
    goals = [{"title": goal.title, "target_cents": goal.target_cents,
              "saved_cents": reserve_total(db, uid, now, goal_id=goal.id)}
             for goal in db.scalars(select(Goal).where(Goal.user_id == uid).order_by(Goal.id).limit(20))]
    return {"month": now.strftime("%Y-%m"), "income_cents": int(totals.get("income") or 0),
            "expense_cents": int(totals.get("expense") or 0),
            "available_cents": balance_at(db, uid, now)["available_cents"], "goals": goals}


@router.get("/minors")
def minors(user=Depends(adult), db=Depends(get_db)):
    limit("family-read", str(user.id), 60, 60)
    result = []
    for link, minor, profile in db.execute(select(GuardianLink, User, UserProfile).join(
            User, User.id == GuardianLink.minor_id).join(UserProfile, UserProfile.user_id == User.id).where(
            GuardianLink.guardian_id == user.id).order_by(GuardianLink.created_at)).all():
        if is_minor(profile):
            result.append({"minor_id": minor.id, "name": minor.name, "paused": link.paused, "bank_allowed": link.bank_allowed,
                           "since": link.created_at, "summary": summary(db, minor.id)})
    return result


class Control(Strict):
    paused: bool | None = Field(default=None, strict=True)
    bank_allowed: bool | None = Field(default=None, strict=True)


@router.patch("/minors/{minor_id}", status_code=204)
def control(minor_id: int, payload: Control, user=Depends(adult), db=Depends(get_db)):
    from app.openfinance.routes import forget

    link = supervised(db, user.id, minor_id, lock=True)
    if payload.paused is not None and payload.paused != link.paused:
        link.paused = payload.paused
        remember(link, "paused" if payload.paused else "resumed")
    if payload.bank_allowed is not None and payload.bank_allowed != link.bank_allowed:
        link.bank_allowed = payload.bank_allowed
        remember(link, "bank_allowed" if payload.bank_allowed else "bank_revoked")
        if not payload.bank_allowed:
            forget(db, db.scalars(select(PluggyItem.id).where(PluggyItem.user_id == minor_id)).all())
    db.commit()


class Password(Strict):
    password: str = Field(min_length=1, max_length=128)


@router.post("/minors/{minor_id}/export")
def export(minor_id: int, payload: Password, request: Request, cursor: str | None = None,
           user=Depends(adult), db=Depends(get_db)):
    """The complete copy has each purchase: it needs the password and the minor is told."""
    from app.archive import archive_page

    link = supervised(db, user.id, minor_id, lock=not cursor)
    limit("guardian-password", str(user.id), 60, 3600)
    if not passwords.verify(payload.password, user.password_hash):
        raise HTTPException(403, "Senha incorreta.")
    if not cursor:
        limit("guardian-export", str(user.id), 5, 86400)
        remember(link, "exported")
        db.commit()
    return archive_page(db, db.get(User, minor_id), cursor)


@router.delete("/minors/{minor_id}/authorization", status_code=204)
def withdraw(minor_id: int, user=Depends(adult), db=Depends(get_db)):
    """The account stops at once and is erased in 30 days without another authorization."""
    from app.openfinance.routes import forget

    link = supervised(db, user.id, minor_id, lock=True)
    forget(db, db.scalars(select(PluggyItem.id).where(PluggyItem.user_id == minor_id)).all())
    db.get(UserProfile, minor_id).purge_at = int(time.time()) + WAIT_AGAIN
    db.delete(link)
    db.commit()


def release(db, guardian_id):
    """Called when the guardian erases the own account: the minors wait for another adult."""
    for link in db.scalars(select(GuardianLink).where(GuardianLink.guardian_id == guardian_id)).all():
        profile = db.get(UserProfile, link.minor_id)
        if is_minor(profile):
            profile.purge_at = int(time.time()) + WAIT_AGAIN
        db.delete(link)


def purge():
    """Daily. Erases accounts of minors that nobody authorized in time."""
    from app.identity_changes import erase

    done = 0
    with SessionLocal() as db:
        ids = list(db.scalars(select(UserProfile.user_id).where(UserProfile.purge_at <= int(time.time())).limit(500)))
    for uid in ids:
        with SessionLocal.begin() as db:
            profile = db.get(UserProfile, uid, with_for_update=True)
            if profile is None or not profile.purge_at or profile.purge_at > int(time.time()):
                continue
            if is_minor(profile) and link_of(db, uid) is None:
                erase(db, uid)
                done += 1
            else:
                profile.purge_at = None
    return done


