"""Photos and scanned PDFs, on Linux and on Windows. Fictional data only."""
import subprocess
import sys
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import HTTPException
from PIL import Image, ImageDraw, ImageFont
from test_security_finance import login

from app import statement_imports
from app.config import settings
from app.process_limits import find_tesseract
from app.statement_imports import parse_isolated

APP = Path(__file__).parents[1] / "app"
needs_ocr = pytest.mark.skipif(not find_tesseract(), reason="Tesseract is not installed")


@pytest.fixture(autouse=True)
def reader_on(monkeypatch):
    monkeypatch.setattr(settings, "statement_ocr_enabled", True)


def picture(kind, lines=("DATA VALOR BRL", "2025-01-05 -12,34", "2025-01-06 +45,60")):
    image = Image.new("RGB", (1000, 420), "white")
    draw = ImageDraw.Draw(image)
    for index, text in enumerate(lines):
        draw.text((70, 50 + index * 90), text, font=ImageFont.load_default(size=52), fill="black")
    output = BytesIO()
    image.save(output, format=kind, quality=95)
    return output.getvalue()


@needs_ocr
@pytest.mark.parametrize("fmt,kind", [("png", "PNG"), ("jpg", "JPEG"), ("pdfscan", "PDF")])
def test_reads_photo_and_scanned_pdf(fmt, kind):
    rows = parse_isolated(picture(kind), fmt)
    assert [(r["on_date"], r["kind"], r["amount_cents"]) for r in rows] == [
        ("2025-01-05", "expense", 1234), ("2025-01-06", "income", 4560)]


@needs_ocr
def test_reads_a_receipt():
    rows = parse_isolated(picture("PNG", ("COMPROVANTE", "DATA 05/01/2025", "VALOR R$ 87,90")), "png")
    assert [(r["on_date"], r["amount_cents"]) for r in rows] == [("2025-01-05", 8790)]


@needs_ocr
def test_the_button_path_from_photo_to_preview(client):
    from app.statement_job_worker import run_once

    headers, _ = login(client)
    sent = client.post("/imports/preview", params={"format": "jpg", "queued": "true"}, content=picture("JPEG"),
                       headers={**headers, "Content-Type": "image/jpeg"})
    assert sent.status_code == 202, sent.text
    assert run_once()
    job = client.get(f"/imports/jobs/{sent.json()['job_id']}", headers=headers).json()
    assert job["status"] == "ready"


@needs_ocr
@pytest.mark.parametrize("fmt", ["png", "pdfscan"])
def test_broken_files_are_refused(fmt):
    with pytest.raises(HTTPException) as error:
        parse_isolated(b"%PDF-1.4 broken" if fmt == "pdfscan" else b"not an image", fmt)
    assert error.value.status_code == 422


def test_missing_program_is_said_at_once(client, monkeypatch):
    monkeypatch.setattr(statement_imports, "find_tesseract", lambda configured: "")
    headers, _ = login(client)
    for queued in ("true", "false"):
        answer = client.post("/imports/preview", params={"format": "png", "queued": queued}, content=picture("PNG"),
                             headers={**headers, "Content-Type": "image/png"})
        assert answer.status_code == 503 and "não está instalada" in answer.json()["detail"]


def limited(code, processes=1):
    return subprocess.run([sys.executable, "-c", f"from process_limits import limit_process\nlimit_process(2, {processes})\n{code}"],
                          cwd=APP, capture_output=True, timeout=60, text=True)


def test_the_reader_cannot_use_memory_or_cpu_without_end():
    assert limited("print('ok')").stdout.strip() == "ok"
    assert "MemoryError" in limited("x = bytearray(600 * 1024 * 1024)").stderr
    assert limited("while True: pass").returncode != 0


@pytest.mark.skipif(sys.platform != "win32", reason="Linux blocks new processes in the reader itself")
def test_windows_limits_new_programs():
    start = "import subprocess, sys\nsubprocess.run([sys.executable, '-c', 'print(1)'], check=True)"
    assert limited(start).returncode != 0
