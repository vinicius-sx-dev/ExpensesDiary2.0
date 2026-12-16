"""Synthetic layout test, no bank or customer data."""

import io, json, random, subprocess, sys
from PIL import Image, ImageDraw, ImageFont

rng = random.Random(7704)
for i in range(36):
    fmt = ["png", "jpeg", "pdfscan"][i % 3]
    d = rng.randint(1, 28)
    cents = rng.randint(1100, 99999)
    kind = rng.choice(["DESPESA", "RECEITA"])
    img = Image.new("RGB", (1040, 525), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", rng.randint(41, 56)
    )
    for j, line in enumerate(
        [
            "COMPROVANTE",
            f"DATA {d:02}/06/2025",
            f"VALOR R$ {cents // 100},{cents % 100:02}",
            f"TIPO {kind}",
        ]
    ):
        draw.text((60, j * 105 + 35), line, font=font, fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PDF" if fmt == "pdfscan" else fmt.upper(), quality=93)
    result = subprocess.run(
        [sys.executable, "app/statement_ocr.py", fmt],
        input=buf.getvalue(),
        capture_output=True,
        timeout=13,
    )
    expected = dict(
        on_date=f"2025-06-{d:02}",
        amount_cents=cents,
        kind="expense" if kind == "DESPESA" else "income",
    )
    actual = json.loads(result.stdout)[0] if not result.returncode else {}
    print(
        json.dumps(
            dict(
                i=i,
                format=fmt,
                expected=expected,
                actual={k: actual.get(k) for k in expected},
                fields={k: actual.get(k) == v for k, v in expected.items()},
            )
        )
    )
