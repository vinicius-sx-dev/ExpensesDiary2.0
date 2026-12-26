import base64
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from test_security_finance import login

from app import backup
from app.config import settings
from app.db import engine


@pytest.fixture
def ready(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "backup_key", base64.urlsafe_b64encode(os.urandom(32)).decode())
    monkeypatch.setattr(settings, "backup_dir", str(tmp_path / "copias"))
    return tmp_path


def sealed(tmp_path, data):
    import io
    path = tmp_path / "x.bak"
    with open(path, "wb") as out:
        backup.encrypt(backup.compressed(io.BytesIO(data)), out)
    return path


@pytest.mark.parametrize("size", [0, 1, 1024 * 1024, 3 * 1024 * 1024 + 17])
def test_large_and_small_files_survive(ready, size):
    data = os.urandom(size) + b"-- Dump completed on 2026-12-25"
    path = sealed(ready, data)
    with open(path, "rb") as source:
        assert b"".join(backup.expanded(backup.decrypt(source))) == data
    assert backup.check(path) == len(data)


def test_very_repetitive_content_is_not_cut(ready):
    data = b"0" * (40 * 1024 * 1024) + b"-- Dump completed"
    assert backup.check(sealed(ready, data)) == len(data)


def test_any_change_is_refused(ready):
    path = sealed(ready, os.urandom(3 * 1024 * 1024) + b"-- Dump completed")
    good = path.read_bytes()
    first = len(backup.MAGIC) + 8
    size = int.from_bytes(good[first:first + 4], "big") + 4
    changes = [good[:-1], good[:first + size], good[: len(good) // 2], good[:200] + bytes([good[200] ^ 1]) + good[201:],
               good[:first] + good[first + size:], good[:first + size] + good[first:], b"x" + good, good + b"\0\0\0\0", b""]
    for changed in changes:
        path.write_bytes(changed)
        with pytest.raises(backup.BackupError):
            backup.check(path)


def test_another_key_reads_nothing(ready, monkeypatch):
    path = sealed(ready, b"-- Dump completed")
    monkeypatch.setattr(settings, "backup_key", base64.urlsafe_b64encode(os.urandom(32)).decode())
    with pytest.raises(backup.BackupError):
        backup.check(path)


@pytest.mark.parametrize("value", ["", "curta", base64.urlsafe_b64encode(b"x" * 16).decode()])
def test_weak_keys_are_refused(monkeypatch, value):
    monkeypatch.setattr(settings, "backup_key", value)
    with pytest.raises(backup.BackupError):
        backup.key()


def test_old_copies_are_thinned():
    now = datetime(2026, 12, 25, 6, tzinfo=UTC)
    names = [f"caderneta-{now - timedelta(days=i):%Y%m%dT%H%M%SZ}.bak" for i in range(400)] + ["outra-coisa.txt"]
    kept = backup.keep(names)
    assert set(names[:7]) <= kept and 14 <= len(kept) <= 18 and "outra-coisa.txt" not in kept
    assert backup.keep(names[:1]) == set(names[:1]) and backup.keep([]) == set()


mysql = pytest.mark.skipif(engine.dialect.name != "mysql", reason="needs MySQL")


class Cloud:
    def __init__(self):
        self.files = {"caderneta-20200101T000000Z.bak": b"old", "foto.png": b"keep"}

    def upload_file(self, path, bucket, name):
        self.files[name] = Path(path).read_bytes()

    def download_file(self, bucket, name, path):
        Path(path).write_bytes(self.files[name])

    def delete_object(self, Bucket, Key):
        del self.files[Key]

    def get_paginator(self, _):
        return type("P", (), {"paginate": lambda s, **k: [{"Contents": [{"Key": n} for n in self.files if n.startswith(k["Prefix"])]}]})()


@mysql
def test_a_copy_really_restores(client, ready, monkeypatch):
    headers, _ = login(client)
    from test_planning import income
    income(client, headers, 123456)
    cloud = Cloud()
    monkeypatch.setattr(backup, "client", lambda: cloud)
    monkeypatch.setattr(backup, "remote_configured", lambda: True)
    path = backup.create()
    assert path.stat().st_mode & 0o777 == 0o600 and b"alice@example.com" not in path.read_bytes() and b"CREATE TABLE" not in path.read_bytes()
    assert set(cloud.files) == {path.name, "foto.png"} and not list(path.parent.glob("*.part"))
    path.unlink()
    path = backup.download(path.name)

    target = engine.url.set(database=engine.url.database.removesuffix("_test") + "_restore_test")
    with engine.connect() as db:
        try:
            db.execute(text(f"DROP DATABASE IF EXISTS `{target.database}`"))
            db.execute(text(f"CREATE DATABASE `{target.database}`"))
        except Exception:
            pytest.skip("this user cannot create a database")
    try:
        url = target.render_as_string(hide_password=False)
        backup.restore(path, url)
        restored = create_engine(target)
        with restored.connect() as db, engine.connect() as original:
            for table in ("users", "finance_entries", "user_profiles", "login_sessions"):
                query = text(f"SELECT * FROM {table}")
                assert db.execute(query).all() == original.execute(query).all() != [], table
        restored.dispose()
        with pytest.raises(backup.BackupError, match="vazio"):
            backup.restore(path, url)
    finally:
        with engine.connect() as db:
            db.execute(text(f"DROP DATABASE `{target.database}`"))


@mysql
def test_a_failed_dump_leaves_no_copy(ready, monkeypatch):
    monkeypatch.setattr(settings, "database_url", str(engine.url.set(password="errada").render_as_string(hide_password=False)))
    with pytest.raises(backup.BackupError):
        backup.create()
    assert list((ready / "copias").iterdir()) == []


def test_production_without_a_folder_is_an_error(monkeypatch):
    assert backup.run() is None
    monkeypatch.setattr(settings, "environment", "production")
    with pytest.raises(backup.BackupError):
        backup.run()


def test_the_key_command_needs_no_configuration():
    out = subprocess.run([sys.executable, "-m", "app.backup", "key"], capture_output=True, text=True, env=os.environ)
    assert len(base64.urlsafe_b64decode(out.stdout.strip())) == 32
