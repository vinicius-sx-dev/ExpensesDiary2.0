"""Bounded, opt-in reader for one page of printed, signed BRL movements.

Runs as a disposable process with no API config or credentials. It re-encodes
pixels before invoking the fixed OCR binary, then validates all visible lines.
"""

import csv
import io
import json
import os
import re
import resource
import subprocess
import sys
from collections import defaultdict
from typing import TYPE_CHECKING

from PIL import Image, ImageOps, UnidentifiedImageError

if TYPE_CHECKING or __package__:
    from .statement_parser import MAX_BYTES, InvalidStatement, movement, reject
else:
    from statement_parser import MAX_BYTES, InvalidStatement, movement, reject

LIMIT_PIXELS = 6_000_000
LIMIT_ROWS = 100
TESSERACT = "/usr/bin/tesseract"
SIGN_ROW = re.compile(r"(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})\s+([+\-−]\s*\d+(?:[,.]\d{2})?)")


def limits():
    resource.setrlimit(resource.RLIMIT_AS, (384 * 1024 * 1024,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))


def safe_pixels(content, fmt):
    expected = "PNG" if fmt == "png" else "JPEG"
    try:
        with Image.open(io.BytesIO(content), formats=[expected]) as image:
            if (
                image.format != expected
                or getattr(image, "n_frames", 1) != 1
                or image.width * image.height > LIMIT_PIXELS
                or min(image.size) < 64
                or max(image.size) > 4200
            ):
                reject()
            rgb = ImageOps.exif_transpose(image).convert("RGBA")
            background = Image.new("RGBA", rgb.size, "white")
            background.alpha_composite(rgb)
            pixels = ImageOps.grayscale(background.convert("RGB"))
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError):
        reject()
    output = io.BytesIO()
    pixels.save(output, format="PNG")
    return output.getvalue(), pixels.size


def read_lines(raw, width, height):
    if len(raw) > 1_000_000:
        reject()
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8")), delimiter="\t")
    lines = defaultdict(list)
    for row in reader:
        if row.get("level") != "5" or not row.get("text", "").strip():
            continue
        key = tuple(int(row[key]) for key in ("block_num", "par_num", "line_num"))
        lines[key].append(row)
    words = sorted(lines.values(), key=lambda line: min(int(row["top"]) for row in line))
    recognized = [" ".join(row["text"].strip() for row in line) for line in words]
    if len(words) == 4 and recognized[0].upper() in ("COMPROVANTE", "RECIBO"):
        day = re.fullmatch(r"DATA:? (\d{2}/\d{2}/\d{4})", recognized[1].upper())
        value = re.fullmatch(r"VALOR:? R\$ (\d{1,8},\d{2})", recognized[2].upper())
        direction = re.fullmatch(r"TIPO:? (DESPESA|RECEITA)", recognized[3].upper())
        tokens = [token for line in words for token in line]
        if (
            not day
            or not value
            or not direction
            or not all(70 <= float(t["conf"]) <= 100 for t in tokens)
        ):
            reject()
        item = movement(day[1], value[1], direction[1])
        item["ocr_evidence"] = {
            "page": 1,
            "bbox": [0, 0, width, height],
            "text": " | ".join(recognized),
            "engine": "tesseract-receipt-brl-v2",
        }
        return [item]
    if not 2 <= len(recognized) <= LIMIT_ROWS + 1 or recognized[0].upper() != "DATA VALOR BRL":
        reject()
    result = []
    for text, tokens in zip(recognized[1:], words[1:]):
        match = SIGN_ROW.fullmatch(text)
        if not match or min(float(row["conf"]) for row in tokens) < 70:
            reject()
        raw_amount = match[2].replace(" ", "")
        item = movement(match[1], raw_amount, decimal_comma="." not in raw_amount)
        x = min(int(row["left"]) for row in tokens)
        y = min(int(row["top"]) for row in tokens)
        right = max(int(row["left"]) + int(row["width"]) for row in tokens)
        bottom = max(int(row["top"]) + int(row["height"]) for row in tokens)
        if not (0 <= x < right <= width and 0 <= y < bottom <= height):
            reject()
        item["ocr_evidence"] = {
            "page": 1,
            "bbox": [
                round(x / width, 4),
                round(y / height, 4),
                round(right / width, 4),
                round(bottom / height, 4),
            ],
            "text": text,
            "engine": "tesseract-printed-brl-v1",
        }
        result.append(item)
    return result


def main():
    limits()
    fmt = sys.argv[1]
    content = sys.stdin.buffer.read(MAX_BYTES + 1)
    if fmt == "pdfscan":
        from pypdf import PdfReader

        if not content.startswith(b"%PDF-") or len(content) > MAX_BYTES:
            reject()
        try:
            reader = PdfReader(io.BytesIO(content), strict=True)
            if (
                reader.is_encrypted
                or len(reader.pages) != 1
                or reader.pages[0].extract_text().strip()
            ):
                reject()
        except Exception:
            reject()
        rendered = subprocess.run(
            ["/usr/bin/pdftoppm", "-singlefile", "-scale-to", "1800", "-png", "-"],
            input=content,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=3,
            check=False,
            env={"LANG": "C.UTF-8", "PATH": os.defpath},
        )
        if rendered.returncode:
            reject()
        content, fmt = rendered.stdout, "png"
    if fmt not in {"jpeg", "jpg", "png"} or not 0 < len(content) <= MAX_BYTES:
        reject()
    image, (width, height) = safe_pixels(content, fmt)
    result = subprocess.run(
        [TESSERACT, "stdin", "stdout", "-l", "eng", "--psm", "6", "tsv"],
        input=image,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env={"PATH": os.defpath, "LANG": "C.UTF-8", "OMP_THREAD_LIMIT": "1"},
        timeout=8,
        check=False,
    )
    if result.returncode:
        raise RuntimeError("worker_unavailable")
    sys.stdout.write(json.dumps(read_lines(result.stdout, width, height), separators=(",", ":")))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.TimeoutExpired, MemoryError):
        print('{"error":"worker_unavailable"}')
        sys.exit(2)
    except (InvalidStatement, ValueError, KeyError, TypeError):
        print('{"error":"ocr_review_unavailable"}')
        sys.exit(2)
