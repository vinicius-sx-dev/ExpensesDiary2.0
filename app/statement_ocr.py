"""Bounded, opt-in reader for one page of printed, signed BRL movements.

Also reads printed receipts and one-page statements by content. Runs as a disposable process with no API config or credentials. It re-encodes
pixels before invoking the fixed OCR binary, then validates all visible lines.
"""

import csv
import io
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from typing import TYPE_CHECKING

from PIL import Image, ImageOps, UnidentifiedImageError

if TYPE_CHECKING or __package__:
    from .merchant_text import clean, known, merchant_from, redact
    from .process_limits import child_env, limit_process
    from .statement_generic import read_lines as read_statement
    from .statement_parser import MAX_BYTES, InvalidStatement, Rows, movement, norm, reject
else:
    from merchant_text import clean, known, merchant_from, redact
    from process_limits import child_env, limit_process
    from statement_generic import read_lines as read_statement
    from statement_parser import MAX_BYTES, InvalidStatement, Rows, movement, norm, reject

LIMIT_PIXELS = 6_000_000
LIMIT_ROWS = 100
SIGN_ROW = re.compile(r"(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})\s+([+\-−]\s*\d+(?:[,.]\d{2})?)")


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


def plain_lines(raw):
    lines = defaultdict(list)
    for row in csv.DictReader(io.StringIO(raw[:1_000_000].decode("utf-8", "replace")), delimiter="\t"):
        if row.get("level") == "5" and (row.get("text") or "").strip():
            lines[tuple(int(row[key]) for key in ("block_num", "par_num", "line_num"))].append(row)
    ordered = sorted(lines.values(), key=lambda line: min(int(row["top"]) for row in line))
    return [" ".join(row["text"].strip() for row in line) for line in ordered][:400]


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
    boxes = [
        [
            round(min(int(t["left"]) for t in line) / width, 4),
            round(min(int(t["top"]) for t in line) / height, 4),
            round(max(int(t["left"]) + int(t["width"]) for t in line) / width, 4),
            round(max(int(t["top"]) + int(t["height"]) for t in line) / height, 4),
        ]
        for line in words
    ]
    if any(not (0 <= x < right <= 1 and 0 <= y < bottom <= 1) for x, y, right, bottom in boxes):
        reject()
    header = recognized[0].upper() == "DATA VALOR BRL" if recognized else False
    if header:
        return read_table(recognized, words, boxes)
    receipt = read_receipt(recognized)
    if receipt:
        item, used = receipt
        item["ocr_evidence"] = {
            "page": 1,
            "bbox": boxes[used[-1]],
            "text": " | ".join(recognized[index][:120] for index in used),
            "engine": "tesseract-receipt-brl-v3",
        }
        return Rows([item], {"ocr": 1})
    # Tesseract collapses columns to single spaces; the content reader does not rely on them.
    result = read_statement(recognized)
    if len(result) > LIMIT_ROWS:
        reject()
    for item in result:
        item["ocr_evidence"] = {
            "page": 1, "bbox": [0, 0, 1, 1], "engine": "tesseract-statement-brl-v1",
            "text": f"{item['on_date']} | {item['amount_cents']}",
        }
    return result


def read_table(recognized, words, boxes):
    result = []
    for text, tokens, box in zip(recognized[1:], words[1:], boxes[1:]):
        match = SIGN_ROW.fullmatch(text)
        if not match or min(float(row["conf"]) for row in tokens) < 70:
            reject()
        raw_amount = match[2].replace(" ", "")
        item = movement(match[1], raw_amount, decimal_comma="." not in raw_amount)
        item["ocr_evidence"] = {"page": 1, "bbox": box, "text": text, "engine": "tesseract-printed-brl-v1"}
        result.append(item)
    if not result:
        reject()
    return Rows(result, {"ocr": 1})


MONEY = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+,\d{2}|\d+,\d{2})(?![\d,])")
FULL_DATE = re.compile(r"\b(\d{2}/\d{2}/\d{4})\b")
# Most specific first: the paid total wins over the gross total and item prices.
TOTALS = (
    r"valor (?:a pagar|pago)|total (?:a pagar|pago|r\$)",
    r"valor total|total geral|total da (?:nota|compra)",
    r"^total\b(?! de itens| itens)",
    r"^valor\b",
)
RECEIPT = re.compile(r"nfc-?e|cupom fiscal|documento auxiliar|comprovante|recibo|cnpj|danfe")


def read_receipt(recognized):
    """One total, one date. The user still has to retype and confirm every field."""
    plain = [norm(line) for line in recognized]
    if not any(RECEIPT.search(line) for line in plain):
        return None
    dates = {match for line in recognized for match in FULL_DATE.findall(line)}
    if any("saldo" in line for line in plain) or not dates:
        return None
    for pattern in TOTALS:
        hits = []
        for index, line in enumerate(plain):
            if not re.search(pattern, line) or re.search(r"tribut|desconto|troco", line):
                continue
            values = MONEY.findall(recognized[index])
            if not values and index + 1 < len(recognized):  # Label and amount on two lines.
                values = MONEY.findall(recognized[index + 1]) if MONEY.fullmatch(
                    plain[index + 1].replace("r$", "").strip()) else []
            if len(values) == 1:
                hits.append((index, values[0]))
        if hits:
            break
    else:
        return None
    if len({value for _, value in hits}) != 1:
        reject()  # Conflicting totals: ask for manual entry instead of choosing one.
    index, value = hits[0]
    issued = [match for number, line in enumerate(recognized)
              if re.search(r"emiss|data", plain[number]) for match in FULL_DATE.findall(line)]
    chosen = issued[0] if issued else sorted(dates, key=lambda d: d[::-1])[0] if len(dates) == 1 else None
    if not chosen:
        reject()
    income = any(re.search(r"tipo:? receita|pix recebido|voce recebeu", line) for line in plain)
    item = movement(chosen, value, "receita" if income else "despesa")
    merchant = ""
    for number, line in enumerate(plain):
        target = re.match(r"^(?:destino|para|recebedor|favorecido|estabelecimento)\s*:?\s+(.+)", line)
        if target:
            merchant = merchant_from("compra " + recognized[number][target.start(1):]) if known(line)[1] else ""
            break
    else:
        if "comprovante" not in plain[0] and "recibo" not in plain[0] and re.search(r"[a-z]{3}", plain[0]):
            merchant = clean(recognized[0])
    if merchant:
        item["context"] = {"merchant": merchant}
    return item, sorted({0, index})


def render_page(content):
    """The only page as pixels. The library ships with its own binary on every system."""
    import pypdfium2

    try:
        with pypdfium2.PdfDocument(content) as document:
            page = document[0]
            image = page.render(scale=1800 / max(page.get_size()), may_draw_forms=False).to_pil()
    except (pypdfium2.PdfiumError, ValueError, ZeroDivisionError):
        reject()
    output = io.BytesIO()
    image.convert("RGB").save(output, format="PNG")
    return output.getvalue()


def main():
    limit_process(cpu_seconds=10, processes=2)
    if not os.environ.get("TESSERACT"):
        raise RuntimeError("worker_unavailable")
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
        content, fmt = render_page(content), "png"
    if fmt not in {"jpeg", "jpg", "png"} or not 0 < len(content) <= MAX_BYTES:
        reject()
    image, (width, height) = safe_pixels(content, fmt)
    result = subprocess.run(
        [os.environ["TESSERACT"], "stdin", "stdout", "-l", "eng", "--psm", "6", "tsv"],
        input=image,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env={**child_env(), "OMP_THREAD_LIMIT": "1"},
        timeout=16 if os.name == "nt" else 8,
        check=False,
    )
    if result.returncode:
        raise RuntimeError("worker_unavailable")
    lines = [redact(line) for line in plain_lines(result.stdout)]
    try:
        rows = read_lines(result.stdout, width, height)
    except (InvalidStatement, ValueError, KeyError, TypeError):
        sys.stdout.write(json.dumps({"error": "ocr_review_unavailable", "lines": lines}, separators=(",", ":")))
        sys.exit(2)
    sys.stdout.write(json.dumps({"rows": rows, "notes": rows.notes, "lines": lines}, separators=(",", ":")))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.TimeoutExpired, MemoryError):
        print('{"error":"worker_unavailable"}')
        sys.exit(2)
    except (InvalidStatement, ValueError, KeyError, TypeError):
        print('{"error":"ocr_review_unavailable"}')
        sys.exit(2)
