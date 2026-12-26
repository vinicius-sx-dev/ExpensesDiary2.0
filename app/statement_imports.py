"""Bounded authenticated upload -> encrypted preview -> atomic user confirmation."""

import hashlib
import hmac
import json
import logging
import os
import secrets
import subprocess
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

import anyio
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app import statement_ai
from app.accounts import owned_account, transfer_candidates
from app.balance import lock_wallet
from app.categories import EXPENSE_CATEGORIES, INCOME_CATEGORIES
from app.classification import learned_categories, suggest
from app.config import settings
from app.crypto import cipher
from app.db import SessionLocal, get_db
from app.import_jobs import clear_job, enqueue, job_info, matching_lease
from app.ingestion import make_entry
from app.models import (
    AccountTransfer,
    AdvisorSettings,
    Entry,
    ExternalStatementReceipt,
    ImportLease,
    StatementImport,
    StatementJob,
    StatementReceipt,
    TransferImportLink,
    User,
)
from app.process_limits import child_env, find_tesseract
from app.quotas import admit
from app.refunds import owned, record_refund
from app.schemas import RefundInput, Strict, today
from app.security import current_user
from app.statement_generic import line_amounts
from app.statement_parser import MAX_BYTES, MAX_ROWS, Rows
from app.statement_parsers import REGISTRY

logger = logging.getLogger("expenses_diary.statement_import")
router = APIRouter(prefix="/imports", tags=["Extratos"])
OCR_FORMATS = {"jpeg", "jpg", "png"}
FORMATS = {"csv", "pdf", "xml", "ofx", "docx", "xlsx", "txt"} | OCR_FORMATS
MIMES = {
    "jpeg": {"image/jpeg"},
    "jpg": {"image/jpeg"},
    "png": {"image/png"},
    "csv": {"text/csv", "text/plain", "application/vnd.ms-excel"},
    "pdf": {"application/pdf"},
    "xml": {"application/xml", "text/xml"},
    "ofx": {"application/x-ofx", "application/ofx", "text/plain"},
    "xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
    "txt": {"text/plain", "text/tab-separated-values"},
    "docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
}


class UnreadableStatement(HTTPException):
    """The file is safe, but the local reader could not explain it."""

    def __init__(self, *args, lines=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.lines = list(lines)


class MemoryMultipartParser(MultiPartParser):
    # Total body is capped before parsing. Never spill a bank statement to /tmp.
    spool_max_size = MAX_BYTES + 65536


def fingerprint(data, uid):
    return hmac.new(
        (settings.statement_identity_key or settings.statement_encryption_key).encode(), str(uid).encode() + b":" + data, hashlib.sha256
    ).hexdigest()


def ai_allowed(uid):
    """Requires the server key and the owner's explicit consent."""
    if not statement_ai.configured():
        return False
    with SessionLocal() as db:
        row = db.get(AdvisorSettings, uid)
        return bool(row and row.data.get("ai_statement_consent"))


def acquire_slot():
    """Two concurrent uploads/parsers across all API workers; leases survive crashes."""
    now, token = int(time.time()), secrets.token_hex(16)
    with SessionLocal() as db:
        for slot in (1, 2):
            if db.get(ImportLease,slot) is None:
                try:
                    db.add(ImportLease(id=slot, token="", expires_at=0))
                    db.commit()
                except IntegrityError:
                    db.rollback()
            changed = db.execute(
                update(ImportLease)
                .where(ImportLease.id == slot, ImportLease.expires_at <= now)
                .values(token=token, expires_at=now + 60)
            )
            db.commit()
            if changed.rowcount:
                return token
    raise HTTPException(
        429, "Importador ocupado. Tente novamente em instantes.", headers={"Retry-After": "15"}
    )


def release_slot(token):
    with SessionLocal() as db:
        db.execute(
            update(ImportLease).where(ImportLease.token == token).values(expires_at=0, token="")
        )
        db.commit()


def image_reader() -> str:
    """The OCR program, or a clear answer when this server cannot read images."""
    if not settings.statement_ocr_enabled:
        raise HTTPException(415, "OCR de imagens está desativado. Você pode lançar manualmente ou enviar um extrato digital.")
    program = find_tesseract(settings.tesseract_path)
    if not program:
        logger.error("Tesseract not found. Install it or set TESSERACT_PATH.")
        raise HTTPException(503, "A leitura de imagens não está instalada neste servidor. Registre à mão ou envie um extrato digital.",
                            headers={"X-Error-Code": "worker_unavailable"})
    return program


def parse_isolated(data, fmt, institution=None, holder=""):
    image = fmt in OCR_FORMATS or fmt == "pdfscan"
    program = image_reader() if image else ""
    windows_dev = (
        os.name == "nt"
        and settings.environment != "production"
        and settings.allow_windows_import_dev
    )

    if os.name != "posix" and not windows_dev:
        raise HTTPException(
            503, "Importação requer Linux ou ambiente Windows de desenvolvimento autorizado."
        )
    try:
        worker_env = {
            **child_env(),
            "STATEMENT_HOLDER": holder.replace("\x00", "")[:120],
            **({"TESSERACT": program} if image else {}),
        }
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                str(Path(__file__).with_name("statement_ocr.py" if image else "statement_worker.py")),
                fmt,
                *([institution] if institution else []),
            ],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=25 if os.name == "nt" else 12,  # Antivirus slows the first start on Windows.
            cwd=(os.environ.get("TEMP", os.environ.get("TMP")) if os.name == "nt" else "/tmp"),
            env=worker_env,
            check=False,
        )
        if len(result.stdout) > 512 * 1024:
            raise ValueError()
        output = json.loads(result.stdout)
        rows = Rows(output.get("rows") or [], output.get("notes"))
        if result.returncode or "rows" not in output:
            code = output.get("error")
            messages = {
                "worker_unavailable": "O processador de extratos está indisponível. Verifique a instalação do servidor e tente novamente.",
                "missing_text_layer": "O PDF contém página sem texto legível. Exporte um PDF textual, CSV ou OFX.",
                "institution_mismatch": "O arquivo pertence a outra instituição. Confira o banco selecionado.",
                "ocr_review_unavailable": "Não foi possível validar todas as linhas do documento impresso. Confira e registre manualmente.",
                "invalid_institution": "Selecione uma instituição financeira válida.",
                "unsupported_layout": "Layout não reconhecido, arquivo corrompido ou protegido. Confira o banco e exporte CSV/OFX. Nenhum lançamento foi salvo.",
            }
            raise UnreadableStatement(
                503 if code == "worker_unavailable" else 422,
                messages.get(code, messages["unsupported_layout"]),
                lines=output.get("lines") or [],
                headers={"X-Error-Code": code if code in messages else "unsupported_layout"},
            )
        if not 1 <= len(rows) <= MAX_ROWS:
            raise ValueError()
        rows.lines = output.get("lines") or []
        return rows
    except subprocess.TimeoutExpired:
        raise HTTPException(
            504,
            "O processamento excedeu o tempo limite. Envie um período menor.",
            headers={"X-Error-Code": "processing_timeout"},
        ) from None
    except (subprocess.SubprocessError, ValueError, OSError):
        raise HTTPException(
            503,
            "O processador de extratos está indisponível. Tente novamente.",
            headers={"X-Error-Code": "worker_unavailable"},
        ) from None


def envelope(row, uid):
    try:
        data = json.loads(cipher().decrypt(row.payload, ttl=3600))
        if data["user_id"] != uid or data["id"] != row.id:
            raise ValueError()
        if row.expires_at <= int(time.time()):
            raise ValueError()
        return data
    except (InvalidToken, ValueError, KeyError):
        raise HTTPException(410, "Prévia expirada ou indisponível. Envie o extrato novamente.")


def preview(row, db, uid):
    document = envelope(row, uid)
    rows = document["rows"]
    if not rows:
        return envelope_view(row, document, [])
    existing = Counter(
        db.execute(
            select(Entry.on_date, Entry.kind, Entry.amount_cents).where(
                Entry.user_id == uid,
                Entry.on_date >= date.fromisoformat(min(r["on_date"] for r in rows)),
                Entry.on_date <= date.fromisoformat(max(r["on_date"] for r in rows)),
            )
        ).all()
    )
    # The same side of a transfer already confirmed from another file of the same period.
    moved = Counter(db.execute(select(
        AccountTransfer.on_date, TransferImportLink.side, AccountTransfer.amount_cents,
    ).join(TransferImportLink, TransferImportLink.transfer_id == AccountTransfer.id).where(
        AccountTransfer.user_id == uid, TransferImportLink.fingerprint != row.fingerprint,
        AccountTransfer.on_date.between(date.fromisoformat(min(r["on_date"] for r in rows)),
                                        date.fromisoformat(max(r["on_date"] for r in rows))),
    )).all()) if any(r.get("review_reason") for r in rows) else Counter()
    identities = [r["source_identity"] for r in rows if "source_identity" in r]
    proven = {}
    for offset in range(0, len(identities), 500):
        proven.update(dict(db.execute(select(ExternalStatementReceipt.identity, ExternalStatementReceipt.evidence).where(
            ExternalStatementReceipt.user_id == uid, ExternalStatementReceipt.identity.in_(identities[offset:offset+500])
        )).all()))
    imported = set(db.scalars(select(StatementReceipt.line_index).where(
        StatementReceipt.user_id == uid, StatementReceipt.fingerprint == row.fingerprint
    )))
    learned = learned_categories(db, uid, [r for r in rows if "category" not in r])
    output = []
    for index, r in enumerate(rows):
        if index in imported or r.get("dropped"):
            continue
        r = dict(r)
        identity = r.pop("source_identity", None)
        if identity in proven:
            if proven[identity] != field_evidence(r, uid):
                raise HTTPException(409, "O identificador da operação já existe com campos diferentes. Revise o extrato.")
            r["verified_duplicate"] = True
        key = (date.fromisoformat(r["on_date"]), r["kind"], r["amount_cents"])
        duplicate = existing[key] > 0
        if duplicate:
            existing[key] -= 1
        elif r.get("review_reason") in {"internal_transfer", "card_payment"}:
            side = (key[0], "source" if r["kind"] == "expense" else "destination", key[2])
            duplicate = moved[side] > 0
            moved[side] -= duplicate
        output.append(dict(r, **({} if "category" in r else suggest(r, learned)), index=index, possible_duplicate=duplicate or bool(r.get("verified_duplicate"))))
    return envelope_view(row, document, output)


def envelope_view(row, document, output):
    return {
        "questions": [q for q in document.get("questions", []) if q["status"] == "pending"],
        "ai": document.get("ai", {"status": "off"}),
        "id": row.id,
        "expires_at": row.expires_at,
        "schema_version": document.get("v", 1),
        "currency": "BRL",
        "source_format": document.get("format"),
        "institution": document.get("institution"),
        "notes": document.get("notes", {}),
        "draft": document.get("draft"),
        "draft_version": document.get("draft_version", 0),
        "rows": output,
        "income_cents": sum(r["amount_cents"] for r in output if r["kind"] == "income"),
        "expense_cents": sum(r["amount_cents"] for r in output if r["kind"] == "expense"),
    }


def field_evidence(row, uid):
    return fingerprint(f"fields:{row['on_date']}:{row['kind']}:{row['amount_cents']}".encode(), uid)


def store_preview(data, fmt, uid, institution=None, job_lease=None):
    allowed = ai_allowed(uid)
    with SessionLocal() as db:
        holder = db.scalar(select(User.name).where(User.id == uid)) or ""
    try:
        rows = parse_isolated(data, fmt, institution, holder)
        lines = getattr(rows, "lines", [])
    except UnreadableStatement as exc:
        lines = exc.lines
        if not lines or not any(line_amounts(line) for line in lines):
            raise
        if not allowed:
            if statement_ai.configured():
                raise HTTPException(422, "Não reconhecemos este layout. Autorize a leitura por IA para tentar novamente. "
                                    "Nomes e documentos são removidos antes do envio.",
                                    headers={"X-Error-Code": "ai_consent_required"}) from None
            raise
        rows = Rows([], {"ai_only": 1})
    for row in rows:
        if "source_identity" in row:
            row["source_identity"] = fingerprint(("ofx:" + row["source_identity"]).encode(), uid)
    digest = fingerprint(data, uid)
    now = int(time.time())
    with SessionLocal() as db:
        lock_wallet(db, uid)
        job = matching_lease(db, uid, *job_lease) if job_lease else None
        if job_lease and (job is None or job.fingerprint != digest):
            raise HTTPException(409, "O trabalho expirou ou foi cancelado.")
        db.execute(
            delete(StatementImport).where(
                StatementImport.user_id == uid,
                StatementImport.status == "pending",
                StatementImport.expires_at <= now,
            )
        )
        existing = db.scalar(
            select(StatementImport)
            .where(StatementImport.user_id == uid, StatementImport.fingerprint == digest)
            .with_for_update()
        )
        if existing:
            if existing.status == "confirmed":
                raise HTTPException(409, "Este arquivo já foi confirmado. Consulte os lançamentos.")
            response = preview(existing, db, uid)
            if job:
                job.preview_id = existing.id
                clear_job(job, "ready")
                db.commit()
            return response
        pending = db.scalars(
            select(StatementImport)
            .where(StatementImport.user_id == uid, StatementImport.status == "pending")
            .with_for_update()
        ).all()
        if len(pending) >= 3:
            raise HTTPException(
                409, "Confirme ou descarte as prévias pendentes antes de enviar outro extrato."
            )
        learned = learned_categories(db, uid, rows)
        notes = getattr(rows, "notes", {})
        rows = [dict(r, **suggest(r, learned)) for r in rows]
        identifier = str(uuid4())
        exact = fmt in {"ofx", "xml"}
        payload = cipher().encrypt(json.dumps({
            "lines": lines if allowed else [], "questions": statement_ai.local_questions(lines, notes),
            "ai": {"status": "not_needed" if exact else "pending" if allowed and lines else "off"},
            "v": 1, "format": fmt, "institution": institution, "id": identifier, "user_id": uid, "rows": rows, "notes": notes,
        }).encode())
        if len(payload) > 1024 * 1024:
            raise HTTPException(413, "A prévia excedeu o limite. Exporte um período menor.")
        row = StatementImport(
            id=identifier,
            user_id=uid,
            fingerprint=digest,
            payload=payload,
            expires_at=now + 3600,
            status="pending",
            imported_count=0,
        )
        db.add(row)
        db.flush()
        response = preview(row, db, uid)
        if job:
            job.preview_id = row.id
            clear_job(job, "ready")
        db.commit()
        return response


@router.post("/preview")
async def upload(
    request: Request,
    format: str | None = Query(None),
    queued: bool = Query(False),
    institution: str | None = Query(None),
    user=Depends(current_user),
):
    cipher()
    mime = request.headers.get("content-type", "").split(";")[0].strip().lower()
    multipart = mime == "multipart/form-data"
    if not multipart:
        validate_upload_metadata(format, institution, mime)
    await run_in_threadpool(admit, [
        ("import-minute", str(user.id), 6, 60), ("import-day", str(user.id), 120, 86400),
        ("import-global", "all", settings.import_global_hourly_limit, 3600),
    ])
    # Bound the wait within admission capacity. Never hold a DB connection while waiting.
    deadline = time.monotonic() + settings.admission_timeout
    delay = .025
    while True:
        try:
            token = await run_in_threadpool(acquire_slot)
            break
        except HTTPException as exc:
            if exc.status_code != 429 or time.monotonic() + delay > deadline:
                raise
            await anyio.sleep(delay)
            delay = min(.15, delay * 2)
    try:
        data = bytearray()
        try:
            with anyio.fail_after(20):
                async for chunk in request.stream():
                    if len(data) + len(chunk) > MAX_BYTES + (65536 if multipart else 0):
                        raise HTTPException(
                            413, "Limite de 5 MiB por arquivo. Divida o histórico por período."
                        )
                    data.extend(chunk)
        except TimeoutError:
            raise HTTPException(408, "Tempo limite de envio excedido.")
        if multipart:
            # Parse only AFTER authentication, rate limit and the total streamed size cap.
            async def stream():
                yield bytes(data)

            try:
                form = await MemoryMultipartParser(
                    request.headers, stream(), max_files=1, max_fields=2, max_part_size=256
                ).parse()
            except MultiPartException:
                raise HTTPException(
                    400, "Envio multipart inválido. Selecione o arquivo novamente."
                ) from None
            try:
                if len(form.multi_items()) != len(form) or set(form) not in ({"file"}, {"file", "institution"}):
                    raise HTTPException(422, "Envie um arquivo e a instituição selecionada.")
                file, selected = form["file"], form.get("institution")
                if not isinstance(file, UploadFile) or (selected is not None and not isinstance(selected, str)):
                    raise HTTPException(422, "Arquivo ou instituição inválidos.")
                file_format = (file.filename or "").rsplit(".", 1)[-1].lower()
                validate_upload_metadata(
                    file_format, selected, (file.content_type or "application/octet-stream").lower()
                )
                if file.size is None or not 0 < file.size <= MAX_BYTES:
                    raise HTTPException(413, "O arquivo precisa ter entre 1 byte e 5 MiB.")
                content = await file.read(MAX_BYTES + 1)
            finally:
                await form.close()
        else:
            content, file_format, selected = bytes(data), format or "", institution
        if queued:
            if file_format == "pdf" and selected is None:
                file_format = "pdfscan"
            if file_format not in OCR_FORMATS | {"pdfscan"}:
                raise HTTPException(415, "Fila de OCR indisponível para este arquivo.")
            image_reader()
            if not content:
                raise HTTPException(422, "Arquivo vazio.")
            from fastapi.responses import JSONResponse
            response = await run_in_threadpool(enqueue, content, file_format, user.id, fingerprint(content, user.id))
            return JSONResponse(response, status_code=202)
        return await run_in_threadpool(store_preview, content, file_format, user.id, selected)
    finally:
        await run_in_threadpool(release_slot, token)


def validate_upload_metadata(fmt, institution, mime):
    if institution is not None and institution not in REGISTRY:
        raise HTTPException(422, "Selecione uma instituição financeira válida.")
    if fmt in OCR_FORMATS and institution is not None:
        raise HTTPException(422, "Use o layout genérico para imagens.")
    if fmt not in FORMATS:
        raise HTTPException(415, "Use CSV, OFX, XML, PDF textual, DOCX, XLSX ou TXT tabulado.")
    if mime not in MIMES[fmt] | {"application/octet-stream"}:
        raise HTTPException(415, "Tipo de conteúdo incompatível com o formato informado.")


@router.get("")
def pending(user=Depends(current_user), db=Depends(get_db)):
    return [
        {"id": r.id, "expires_at": r.expires_at}
        for r in db.scalars(
            select(StatementImport).where(
                StatementImport.user_id == user.id,
                StatementImport.status == "pending",
                StatementImport.expires_at > int(time.time()),
            )
        ).all()
    ]


@router.get("/jobs")
def list_jobs(user=Depends(current_user), db=Depends(get_db)):
    return [job_info(row) for row in db.scalars(select(StatementJob).where(
        StatementJob.user_id == user.id, StatementJob.expires_at > int(time.time()),
        StatementJob.status.in_(("queued", "extracting", "failed")),
    ).order_by(StatementJob.expires_at.desc()).limit(10))]


@router.get("/jobs/{job_id}")
def get_job(job_id: UUID, user=Depends(current_user), db=Depends(get_db)):
    row = db.scalar(select(StatementJob).where(StatementJob.user_id == user.id, StatementJob.id == str(job_id)))
    if row is None:
        raise HTTPException(404, "Trabalho não encontrado.")
    if row.expires_at <= int(time.time()):
        raise HTTPException(410, "Trabalho expirado.")
    return job_info(row)


@router.delete("/jobs/{job_id}", status_code=204)
def cancel_job(job_id: UUID, user=Depends(current_user), db=Depends(get_db)):
    lock_wallet(db, user.id)
    row = db.scalar(select(StatementJob).where(
        StatementJob.user_id == user.id, StatementJob.id == str(job_id),
    ).with_for_update())
    if row is None:
        raise HTTPException(404, "Trabalho não encontrado.")
    if row.status == "ready":
        raise HTTPException(409, "Descarte a prévia pronta para remover a revisão.")
    clear_job(row, "cancelled")
    db.commit()


@router.get("/{item_id}")
def get_preview(item_id: UUID, user=Depends(current_user), db=Depends(get_db)):
    row = db.scalar(
        select(StatementImport).where(
            StatementImport.id == str(item_id), StatementImport.user_id == user.id
        )
    )
    if row is None or row.status != "pending":
        raise HTTPException(404, "Prévia não encontrada.")
    return preview(row, db, user.id)


class Classification(Strict):
    index: int = Field(strict=True, ge=0, lt=MAX_ROWS)
    category: str = Field(max_length=60)
    essential_reviewed: bool = Field(default=False, strict=True)
    essential: bool = Field(default=False, strict=True)
    niche: Literal["fast_food", "subscriptions", "impulse", "beauty", "tattoo", "travel"] | None = None
    unplanned: bool = Field(default=False, strict=True)


class Reconciliation(Strict):
    transfer_id: int | None = Field(default=None, strict=True, gt=0)
    separate_transfer: bool = Field(default=False, strict=True)
    as_regular: bool = Field(default=False, strict=True)
    index: int = Field(strict=True, ge=0, lt=MAX_ROWS)
    counterpart_account_id: int | None = Field(default=None, strict=True, gt=0)
    purchase_id: int | None = Field(default=None, strict=True, gt=0)


class OCRReview(Strict):
    index: int = Field(strict=True, ge=0, lt=MAX_ROWS)
    on_date: date
    amount_cents: int = Field(strict=True, gt=0, le=10_000_000_000)
    kind: Literal["income", "expense"]
    corrected: bool = Field(default=False, strict=True)


class ConfirmImport(Strict):
    ocr_reviews: list[OCRReview] = Field(default_factory=list, max_length=100)
    links: list[Reconciliation] = Field(default_factory=list, max_length=MAX_ROWS)
    account_id: int | None = Field(default=None, gt=0, strict=True)
    selected: list[Annotated[int, Field(strict=True)]] = Field(min_length=1, max_length=MAX_ROWS)
    classifications: list[Classification] = Field(default_factory=list, max_length=MAX_ROWS)
    duplicate_indices: list[Annotated[int, Field(strict=True, ge=0, lt=MAX_ROWS)]] = Field(default_factory=list, max_length=MAX_ROWS)
    allow_duplicates: bool = Field(default=False, strict=True)


class ReviewDraft(Strict):
    version: int = Field(strict=True, ge=0)
    account_id: int | None = Field(default=None, gt=0, strict=True)
    selected: list[Annotated[int, Field(strict=True, ge=0, lt=MAX_ROWS)]] = Field(max_length=MAX_ROWS)
    classifications: list[Classification] = Field(default_factory=list, max_length=MAX_ROWS)
    links: list[Reconciliation] = Field(default_factory=list, max_length=MAX_ROWS)


@router.put("/{item_id}/draft")
def save_draft(item_id: UUID, payload: ReviewDraft, user=Depends(current_user), db=Depends(get_db)):
    uid = user.id
    lock_wallet(db, uid)
    row = db.scalar(select(StatementImport).where(StatementImport.id == str(item_id),
                    StatementImport.user_id == uid, StatementImport.status == "pending").with_for_update())
    if not row:
        raise HTTPException(404, "Prévia não encontrada.")
    doc = envelope(row, uid)
    if payload.version != doc.get("draft_version", 0):
        raise HTTPException(409, "A revisão foi atualizada. Retome a versão salva.")
    for indices in (payload.selected, [c.index for c in payload.classifications], [link.index for link in payload.links]):
        if len(set(indices)) != len(indices) or any(i >= len(doc["rows"]) for i in indices):
            raise HTTPException(422, "Linha de revisão inválida.")
    for choice in payload.classifications:
        allowed = EXPENSE_CATEGORIES if doc["rows"][choice.index]["kind"] == "expense" else INCOME_CATEGORIES
        if choice.category not in allowed:
            raise HTTPException(422, "Categoria incompatível.")
    doc["draft_version"] = payload.version + 1
    doc["draft"] = payload.model_dump(exclude={"version"}, exclude_unset=True)
    ciphertext = cipher().encrypt(json.dumps(doc).encode())
    if len(ciphertext) > 1024 * 1024:
        raise HTTPException(413, "A revisão excedeu o limite de armazenamento.")
    row.payload = ciphertext
    db.commit()
    return {"draft_version": doc["draft_version"]}


def reconcile_transfer(db, uid, account_id, item, link, fingerprint, index):
    side = "source" if item["kind"] == "expense" else "destination"
    day = date.fromisoformat(item["on_date"])
    candidates = transfer_candidates(uid, account_id, item["kind"], item["amount_cents"], day)
    if link.transfer_id is not None:
        if link.separate_transfer or "counterpart_account_id" in link.model_fields_set:
            raise HTTPException(422, "Escolha uma única forma de conciliar a transferência.")
        transfer = db.scalar(candidates.where(AccountTransfer.id == link.transfer_id).with_for_update())
        if transfer is None:
            raise HTTPException(404, "Transferência compatível não encontrada.")
        if db.scalar(select(TransferImportLink.id).where(
            TransferImportLink.transfer_id == transfer.id, TransferImportLink.side == side,
        )):
            raise HTTPException(409, "O comprovante desta ponta já está vinculado.")
    else:
        if "counterpart_account_id" not in link.model_fields_set or link.counterpart_account_id == account_id:
            raise HTTPException(422, "Transferência exige duas contas diferentes.")
        other = link.counterpart_account_id
        if other is not None:
            owned_account(db, uid, other, active=True)
        source, destination = (account_id, other) if side == "source" else (other, account_id)
        if not link.separate_transfer and db.scalar(candidates.where(
            AccountTransfer.source_id == source, AccountTransfer.destination_id == destination,
        ).limit(1)):
            raise HTTPException(409, "Confira a transferência existente ou confirme que este documento é de outro movimento.")
        transfer = AccountTransfer(user_id=uid, request_id=str(uuid4()), source_id=source,
                                   destination_id=destination, amount_cents=item["amount_cents"], on_date=day)
        db.add(transfer)
        db.flush()
    db.add(TransferImportLink(user_id=uid, transfer_id=transfer.id, side=side,
                              fingerprint=fingerprint, line_index=index))


@router.post("/{item_id}/confirm")
def confirm(item_id: UUID, payload: ConfirmImport, user=Depends(current_user), db=Depends(get_db)):
    uid = user.id
    db.rollback()  # Start the confirmation read view after acquiring the wallet lock.
    lock_wallet(db, uid)
    row = db.scalar(
        select(StatementImport)
        .where(StatementImport.id == str(item_id), StatementImport.user_id == uid)
        .with_for_update()
    )
    if row is None:
        raise HTTPException(404, "Prévia não encontrada.")
    if row.status == "confirmed":
        return {"imported_count": row.imported_count, "already_confirmed": True}
    if payload.account_id is not None:
        owned_account(db, uid, payload.account_id, active=True)
    document = envelope(row, uid)
    rows = document["rows"]
    if len(set(payload.selected)) != len(payload.selected) or any(
        i < 0 or i >= len(rows) for i in payload.selected
    ):
        raise HTTPException(422, "Seleção inválida.")
    if any(q["status"] == "pending" for q in document.get("questions", [])):
        raise HTTPException(409, "Responda ou ignore as dúvidas do extrato antes de confirmar.",
                            headers={"X-Error-Code": "questions_pending"})
    choices = {c.index: c for c in payload.classifications}
    if len(choices) != len(payload.classifications) or not set(choices).issubset(payload.selected):
        raise HTTPException(422, "Classificações inválidas.")
    checked = preview(row, db, uid)["rows"]
    by_index = {r["index"]: r for r in checked}
    remaining = set(payload.selected).intersection(by_index)
    if not remaining:
        return {"imported_count": 0, "already_confirmed": True}
    if document.get("format") in OCR_FORMATS | {"pdfscan"} or any(r.get("ocr_evidence") for r in checked):
        reviews = {review.index: review for review in payload.ocr_reviews}
        if len(reviews) != len(payload.ocr_reviews) or not set(reviews).issubset(payload.selected):
            raise HTTPException(422, "Revisão de imagem inválida.")
        for index in remaining:
            review = reviews.get(index)
            item = by_index[index]
            if review is not None and review.corrected and not item.get("review_reason"):
                # The owner is the authority on the paper receipt.
                if not date(2000, 1, 1) <= review.on_date <= today():
                    raise HTTPException(422, "Data fora do período permitido.")
                if review.kind != item["kind"] and index not in choices:
                    item["category"] = "outros" if review.kind == "expense" else "outras_receitas"
                changed_day = item["on_date"] != review.on_date.isoformat()
                item.update(on_date=review.on_date.isoformat(), amount_cents=review.amount_cents, kind=review.kind)
                if changed_day and item.get("context"):
                    item["context"] = {k: v for k, v in item["context"].items() if k != "occurred_at"}
            elif review is None or (review.on_date.isoformat(), review.amount_cents, review.kind) != (
                item["on_date"], item["amount_cents"], item["kind"],
            ):
                raise HTTPException(422, "Confira data, valor e direção no original antes de confirmar a imagem.")
    elif payload.ocr_reviews:
        raise HTTPException(422, "Revisão de imagem incompatível com o formato.")
    authorized = set(payload.duplicate_indices)
    if not authorized.issubset(payload.selected):
        raise HTTPException(422, "Autorização de duplicidade fora da seleção.")
    unapproved = remaining - authorized
    if not payload.allow_duplicates and any(
        r["possible_duplicate"] and r["index"] in unapproved for r in checked
    ):
        raise HTTPException(409, "Há possíveis duplicatas. Atualize a prévia e confirme a revisão.")
    links = {link.index: link for link in payload.links}
    if len(links) != len(payload.links) or not set(links).issubset(payload.selected):
        raise HTTPException(422, "Vínculos inválidos.")
    for i in sorted(remaining):
        r = by_index[i]
        if r.get("verified_duplicate"):
            raise HTTPException(409, "Operação já confirmada por identificador do extrato.")
        if identity := rows[i].get("source_identity"):
            db.add(ExternalStatementReceipt(user_id=uid, identity=identity, evidence=field_evidence(r, uid)))
        link = links.get(i)
        reason = r.get("review_reason")
        if link and link.as_regular and reason:
            # The owner says it is ordinary income or spending, not an own transfer.
            if link.purchase_id or link.transfer_id or "counterpart_account_id" in link.model_fields_set:
                raise HTTPException(422, "Escolha uma única forma de tratar a movimentação.")
        elif reason or link:
            if not link or not reason:
                raise HTTPException(422, "Selecione a contraparte para conciliar a movimentação.")
            key = str(uuid4())
            day = date.fromisoformat(r["on_date"])
            if reason in {"internal_transfer", "card_payment"} and link.purchase_id is None:
                reconcile_transfer(db, uid, payload.account_id, r, link, row.fingerprint, i)
            elif (reason == "refund" and link.purchase_id and "counterpart_account_id" not in link.model_fields_set
                  and link.transfer_id is None and not link.separate_transfer):
                purchase = owned(db, Entry, link.purchase_id, uid)
                if purchase.account_id != payload.account_id:
                    raise HTTPException(422, "A compra deve pertencer à conta do extrato.")
                record_refund(db, uid, purchase.id, RefundInput(
                    request_id=UUID(key), amount_cents=r["amount_cents"], on_date=day))
            else:
                raise HTTPException(422, "Vínculo incompatível com a movimentação.")
            db.add(StatementReceipt(user_id=uid, fingerprint=row.fingerprint, line_index=i))
            continue
        choice = choices.get(i)
        category = choice.category if choice else r["category"]
        allowed = EXPENSE_CATEGORIES if r["kind"] == "expense" else INCOME_CATEGORIES
        if category not in allowed or (r["kind"] == "income" and choice and (
            choice.essential or choice.niche or choice.unplanned
        )):
            raise HTTPException(422, "Categoria ou contexto incompatível com a movimentação.")
        context = dict(r.get("context") or {})
        if choice:
            context.update(niche=choice.niche, unplanned=choice.unplanned)
        entry = make_entry(
            user_id=uid, account_id=payload.account_id, source="statement", request_id=str(uuid4()),
            on_date=date.fromisoformat(r["on_date"]), amount_cents=r["amount_cents"],
            kind=r["kind"], category=category, description="",
            essential_reviewed=bool(choice and (choice.essential or choice.essential_reviewed)),
            essential=choice.essential if choice else False, payment_method="other",
            context=context,
        )
        entry.context = {**entry.context, "classification_reviewed": choice is not None,
                         **({"document_engine": r["ocr_evidence"]["engine"],
                             "document_format": document["format"]} if r.get("ocr_evidence") else {})}
        db.add(entry)
        db.add(StatementReceipt(user_id=uid, fingerprint=row.fingerprint, line_index=i))
    row.imported_count = len(rows) - len(checked) + len(remaining)
    if row.imported_count == len(rows):
        row.status, row.payload = "confirmed", b""
    db.commit()
    return {"imported_count": len(remaining), "already_confirmed": False}


def locked_preview(db, uid, item_id):
    lock_wallet(db, uid)
    row = db.scalar(select(StatementImport).where(
        StatementImport.id == str(item_id), StatementImport.user_id == uid,
        StatementImport.status == "pending").with_for_update())
    if row is None:
        raise HTTPException(404, "Prévia não encontrada.")
    return row, envelope(row, uid)


def save_document(row, document):
    payload = cipher().encrypt(json.dumps(document).encode())
    if len(payload) > 1024 * 1024 or len(document["rows"]) > MAX_ROWS:
        raise HTTPException(413, "A revisão excedeu o limite de armazenamento.")
    row.payload = payload


@router.post("/{item_id}/verify")
def verify(item_id: UUID, user=Depends(current_user), db=Depends(get_db)):
    """Second reading. The database is free while the provider answers."""
    uid = user.id
    row = db.scalar(select(StatementImport).where(
        StatementImport.id == str(item_id), StatementImport.user_id == uid, StatementImport.status == "pending"))
    if row is None:
        raise HTTPException(404, "Prévia não encontrada.")
    document = envelope(row, uid)
    if document.get("ai", {}).get("status") not in {"pending", "failed"} or not document.get("lines"):
        return preview(row, db, uid)
    if not ai_allowed(uid):
        raise HTTPException(403, "Autorize a leitura por IA nas configurações.",
                            headers={"X-Error-Code": "ai_consent_required"})
    lines = document["lines"]
    db.rollback()
    admit([("ai-import", str(uid), 20, 3600), ("ai-global", "all", settings.ai_global_hourly_limit, 3600)])
    try:
        movements, discarded = statement_ai.read(lines)
    except statement_ai.AIUnavailable:
        movements = discarded = None
    row, document = locked_preview(db, uid, item_id)
    if document["ai"]["status"] not in {"pending", "failed"}:
        return preview(row, db, uid)
    notes = document.get("notes", {})
    if movements is None or (notes.get("ai_only") and not movements):
        if notes.get("ai_only") and not document["rows"]:
            db.delete(row)
            db.commit()
            raise HTTPException(503 if movements is None else 422,
                                "A IA não conseguiu ler este arquivo agora. Tente novamente ou exporte CSV/OFX.",
                                headers={"X-Error-Code": "ai_unavailable" if movements is None else "unsupported_layout"})
        document["ai"] = {"status": "failed"}
    else:
        rows, questions, agreed = statement_ai.reconcile(document["rows"], lines, notes, movements)
        answered = {q["id"]: q for q in document.get("questions", []) if q["status"] != "pending"}
        document["rows"] = rows
        document["questions"] = [answered.get(q["id"], q) for q in questions]
        if (document.get("format") in OCR_FORMATS | {"pdfscan"}):
            for item in rows:
                item.setdefault("ocr_evidence", {"page": 1, "bbox": [0, 0, 1, 1], "engine": "ai-review-v1",
                                                 "text": lines[item["line"]] if item.get("line") is not None else ""})
        document["ai"] = {"status": "done", "agreed": agreed, "discarded": discarded,
                          "added": sum(1 for r in rows if r.get("read_by") == "ai"),
                          "partial": len(lines) > statement_ai.MAX_LINES}
    save_document(row, document)
    result = preview(row, db, uid)
    db.commit()
    return result


class Answer(Strict):
    question_id: str = Field(max_length=40)
    action: Literal["accept", "ignore"]
    on_date: date | None = None
    amount_cents: int | None = Field(default=None, strict=True, gt=0, le=10_000_000_000)
    kind: Literal["income", "expense"] | None = None


@router.post("/{item_id}/answers")
def answer(item_id: UUID, payload: Answer, user=Depends(current_user), db=Depends(get_db)):
    uid = user.id
    row, document = locked_preview(db, uid, item_id)
    item = next((q for q in document.get("questions", []) if q["id"] == payload.question_id), None)
    if item is None:
        raise HTTPException(404, "Dúvida não encontrada.")
    if item["status"] != "pending":
        return preview(row, db, uid)
    rows = document["rows"]

    def flip(target, kind):
        target["kind"] = kind
        for key in ("category", "classification_source"):
            target.pop(key, None)
        target.update(suggest(target, learned_categories(db, uid, [target])))

    if payload.action == "ignore":
        if item["type"] == "row":
            rows[item["index"]]["dropped"] = True
    elif item["type"] == "invert":
        for target in rows:
            if target["kind"] == "income" and not target.get("review_reason"):
                flip(target, "expense")
    else:
        if payload.kind is None or payload.on_date is None or payload.amount_cents is None:
            raise HTTPException(422, "Informe data, valor e se foi entrada ou saída.")
        if not date(2000, 1, 1) <= payload.on_date <= today():
            raise HTTPException(422, "Data fora do período permitido.")
        if item["type"] == "row":
            target = rows[item["index"]]
        else:
            target = {}
            if document.get("format") in OCR_FORMATS | {"pdfscan"}:
                target["ocr_evidence"] = {"page": 1, "bbox": [0, 0, 1, 1], "engine": "user-answer-v1", "text": item["text"]}
            rows.append(target)
        target.update(on_date=payload.on_date.isoformat(), amount_cents=payload.amount_cents, read_by="user")
        flip(target, payload.kind)
    item["status"] = "accepted" if payload.action == "accept" else "ignored"
    save_document(row, document)
    result = preview(row, db, uid)
    db.commit()
    return result


@router.delete("/{item_id}", status_code=204)
def discard(item_id: UUID, user=Depends(current_user), db=Depends(get_db)):
    lock_wallet(db, user.id)
    result = db.execute(
        delete(StatementImport).where(
            StatementImport.id == str(item_id),
            StatementImport.user_id == user.id,
            StatementImport.status == "pending",
        )
    )
    if not result.rowcount:
        raise HTTPException(404, "Prévia não encontrada.")
    db.commit()
