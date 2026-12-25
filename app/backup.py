"""Encrypted copies of the database.

    python -m app.backup create            dump, compress, encrypt, upload and clean old copies
    python -m app.backup list              local and remote copies
    python -m app.backup check FILE        decrypts everything and confirms the dump is complete
    python -m app.backup download NAME     brings a remote copy to BACKUP_DIR
    python -m app.backup restore FILE --into mysql+pymysql://user:pass@host/EMPTY_DATABASE
    python -m app.backup key               generates BACKUP_KEY

Keep BACKUP_KEY and STATEMENT_ENCRYPTION_KEY outside the server: without them no copy can be read.
Format: magic, 8 random bytes, then blocks (4-byte size + AES-256-GCM). The block number and a mark of the
last one are authenticated, so a cut, reordered or changed file is refused.
"""

import argparse
import base64
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import zlib
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy.engine import make_url

from app.config import settings

MAGIC = b"CADERNETA-BACKUP-1\n"
BLOCK = 1024 * 1024
NAME = re.compile(r"^caderneta-(\d{8}T\d{6}Z)\.bak$")
DAYS, WEEKS, MONTHS = 7, 4, 6


class BackupError(Exception):
    pass


def key():
    try:
        value = base64.urlsafe_b64decode(settings.backup_key)
        if len(value) != 32:
            raise ValueError
        return AESGCM(value)
    except ValueError:
        raise BackupError("Defina BACKUP_KEY. Gere uma com: python -m app.backup key") from None


def folder():
    if not settings.backup_dir:
        raise BackupError("Defina BACKUP_DIR com uma pasta fora do projeto.")
    path = Path(settings.backup_dir)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def nonce(prefix, index):
    return prefix + index.to_bytes(4, "big")


def encrypt(chunks, out):
    cipher, prefix = key(), secrets.token_bytes(8)
    out.write(MAGIC + prefix)
    index, waiting = 0, None
    for chunk in chunks:
        if waiting is not None:
            write_block(out, cipher, prefix, index, waiting, False)
            index += 1
        waiting = chunk
    write_block(out, cipher, prefix, index, waiting or b"", True)


def write_block(out, cipher, prefix, index, data, last):
    sealed = cipher.encrypt(nonce(prefix, index), data, MAGIC + (b"last" if last else b"more"))
    out.write(len(sealed).to_bytes(4, "big") + sealed)


def decrypt(source):
    cipher = key()
    if source.read(len(MAGIC)) != MAGIC:
        raise BackupError("O arquivo não é uma cópia da Caderneta.")
    prefix, index = source.read(8), 0
    size = source.read(4)
    while size:
        length = int.from_bytes(size, "big")
        if not 16 <= length <= BLOCK + 1024:
            raise BackupError("Cópia danificada.")
        sealed, size = source.read(length), source.read(4)
        try:
            yield cipher.decrypt(nonce(prefix, index), sealed, MAGIC + (b"more" if size else b"last"))
        except InvalidTag:
            raise BackupError("Cópia danificada, incompleta ou de outra chave.") from None
        index += 1
    if not index:
        raise BackupError("Cópia incompleta.")


def compressed(stream):
    packer, buffer = zlib.compressobj(6), b""
    while piece := stream.read(BLOCK):
        buffer += packer.compress(piece)
        while len(buffer) >= BLOCK:
            yield buffer[:BLOCK]
            buffer = buffer[BLOCK:]
    buffer += packer.flush()
    for start in range(0, len(buffer), BLOCK):
        yield buffer[start:start + BLOCK]


def expanded(chunks):
    unpacker = zlib.decompressobj()
    for chunk in chunks:
        while chunk:
            yield unpacker.decompress(chunk, 8 * BLOCK)
            chunk = unpacker.unconsumed_tail
    yield unpacker.flush()
    if not unpacker.eof:
        raise BackupError("Cópia incompleta.")


@contextmanager
def options(url):
    """The password goes in a private file, never in the list of processes."""
    if url.get_backend_name() != "mysql" or not url.database:
        raise BackupError("O backup funciona somente com MySQL.")

    def quote(value):
        return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'

    handle, name = tempfile.mkstemp(prefix="caderneta-", suffix=".cnf")
    try:
        with os.fdopen(handle, "w") as out:
            out.write("[client]\n" + "".join(f"{k}={quote(v)}\n" for k, v in {
                "user": url.username or "", "password": url.password or "", "host": url.host or "127.0.0.1",
                "port": url.port or 3306, **({"ssl-ca": settings.database_ssl_ca, "ssl-mode": "VERIFY_IDENTITY"}
                                             if settings.database_ssl_ca else {})}.items()))
        yield name
    finally:
        os.unlink(name)


def program(name):
    found = shutil.which(name)
    if not found:
        raise BackupError(f"Instale o cliente do MySQL: {name} não foi encontrado.")
    return found


def create():
    target = folder() / f"caderneta-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.bak"
    part = target.with_suffix(".part")
    url = make_url(settings.database_url)
    try:
        with options(url) as config, open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            with subprocess.Popen([
                program("mysqldump"), f"--defaults-extra-file={config}", "--single-transaction", "--quick", "--hex-blob",
                "--no-tablespaces", "--set-gtid-purged=OFF", "--default-character-set=utf8mb4", url.database or "",
            ], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as dump:
                encrypt(compressed(dump.stdout), out)
            if dump.returncode:
                raise BackupError("O mysqldump falhou. Confira o acesso ao banco.")
            out.flush()
            os.fsync(out.fileno())
        check(part)  # A copy that cannot be read is not a copy.
        part.rename(target)
    finally:
        part.unlink(missing_ok=True)
    if remote_configured():
        client().upload_file(str(target), settings.backup_s3_bucket, target.name)
    clean()
    return target


def check(path):
    size, tail = 0, b""
    with open(path, "rb") as source:
        for piece in expanded(decrypt(source)):
            size += len(piece)
            tail = (tail + piece)[-200:]
    if b"Dump completed" not in tail:
        raise BackupError("O conteúdo está incompleto.")
    return size


def restore(path, into):
    """Only into an empty database, so that a mistake never overwrites real data."""
    from sqlalchemy import create_engine, inspect

    url = make_url(into)
    engine = create_engine(url)
    if inspect(engine).get_table_names():
        raise BackupError("O banco de destino precisa estar vazio.")
    engine.dispose()
    check(path)
    with options(url) as config, open(path, "rb") as source, subprocess.Popen(
        [program("mysql"), f"--defaults-extra-file={config}", "--default-character-set=utf8mb4", url.database or ""],
        stdin=subprocess.PIPE, stderr=subprocess.DEVNULL,
    ) as mysql:
        assert mysql.stdin is not None
        try:
            for piece in expanded(decrypt(source)):
                mysql.stdin.write(piece)
            mysql.stdin.close()
        except BrokenPipeError:
            pass
    if mysql.returncode:
        raise BackupError("O MySQL recusou a restauração.")


def keep(names):
    """The last 7 days, then one per week and one per month."""
    dated = sorted(((datetime.strptime(m[1], "%Y%m%dT%H%M%SZ"), n) for n in names if (m := NAME.match(n))), reverse=True)
    if not dated:
        return set()
    newest, chosen = dated[0][0], {dated[0][1]}
    weeks: dict[object, str] = {}
    months: dict[object, str] = {}
    for moment, name in dated:
        if moment > newest - timedelta(days=DAYS):
            chosen.add(name)
        if moment > newest - timedelta(weeks=WEEKS):
            weeks[moment.isocalendar()[:2]] = name
        if moment > newest - timedelta(days=31 * MONTHS):
            months[moment.year, moment.month] = name
    return chosen | set(weeks.values()) | set(months.values())


def clean():
    here = [p.name for p in folder().iterdir()]
    for name in {n for n in here if NAME.match(n)} - keep(here):
        (folder() / name).unlink()
    if remote_configured():
        there = remote_names()
        for name in set(there) - keep(there):
            client().delete_object(Bucket=settings.backup_s3_bucket, Key=name)


def remote_configured():
    return bool(settings.backup_s3_endpoint and settings.backup_s3_bucket and settings.backup_s3_access_key
                and settings.backup_s3_secret_key)


def client():
    import boto3
    from botocore.config import Config

    return boto3.client("s3", endpoint_url=settings.backup_s3_endpoint, region_name=settings.backup_s3_region,
                        aws_access_key_id=settings.backup_s3_access_key, aws_secret_access_key=settings.backup_s3_secret_key,
                        config=Config(connect_timeout=15, read_timeout=120, retries={"max_attempts": 3}))


def remote_names():
    pages = client().get_paginator("list_objects_v2").paginate(Bucket=settings.backup_s3_bucket, Prefix="caderneta-")
    return [item["Key"] for page in pages for item in page.get("Contents", []) if NAME.match(item["Key"])]


def download(name):
    if not NAME.match(name):
        raise BackupError("Nome inválido.")
    target = folder() / name
    if target.exists():
        raise BackupError("Esta cópia já está na pasta.")
    client().download_file(settings.backup_s3_bucket, name, str(target))
    os.chmod(target, 0o600)
    return target


def run():
    """Scheduled every day. Without a folder and a key there is no backup, and the owner is told."""
    if not settings.backup_dir and settings.environment != "production":
        return None
    return create()


def main():
    parser = argparse.ArgumentParser(description="Cópias criptografadas do banco")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("create", "list", "key"):
        commands.add_parser(name)
    for name in ("check", "download"):
        commands.add_parser(name).add_argument("file")
    into = commands.add_parser("restore")
    into.add_argument("file")
    into.add_argument("--into", required=True)
    args = parser.parse_args()
    try:
        if args.command == "key":
            print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())
        elif args.command == "create":
            print("Cópia pronta:", create())
        elif args.command == "list":
            print("\n".join(["No servidor:", *sorted(p.name for p in folder().iterdir() if NAME.match(p.name)),
                             *(["Na nuvem:", *sorted(remote_names())] if remote_configured() else [])]))
        elif args.command == "check":
            print("Cópia íntegra,", check(args.file), "bytes.")
        elif args.command == "download":
            print("Cópia salva em", download(args.file))
        else:
            restore(args.file, args.into)
            print("Restaurado. Rode agora: python scripts/erasure_journal.py plan JORNAL (contas excluídas não podem voltar).")
    except BackupError as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()
