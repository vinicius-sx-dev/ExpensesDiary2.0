"""Render original ExpensesDiary art. Requires Pillow and FFmpeg with libx264."""
import math
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw


WIDTH, HEIGHT, FPS, SECONDS = 854, 480, 24, 5
OUT = Path(__file__).resolve().parents[1] / "mobile" / "assets" / "ambient"
PAPER = "#EDF1DF"
INK = "#265344"


def scene(name, angle):
    image = Image.new("RGB", (WIDTH, HEIGHT), PAPER)
    draw = ImageDraw.Draw(image)
    for y in range(HEIGHT):
        mix = y / HEIGHT
        draw.line((0, y, WIDTH, y), fill=(int(246 - 14 * mix), int(247 - 10 * mix), int(240 - 20 * mix)))
    draw.ellipse((180, 82, 674, 423), fill="#E2EBD4")
    draw.ellipse((245, 351, 609, 396), fill="#CDDAC3")
    if name == "goals":
        draw.rounded_rectangle((333, 272, 521, 365), radius=28, fill="#BA755F")
        draw.ellipse((333, 250, 521, 308), fill="#8D5447")
        draw.ellipse((349, 257, 505, 294), fill="#62483A")
        sway = 17 * math.sin(angle)
        points = [(427, 278), (423 + sway * .5, 222), (441 + sway, 158), (430 + sway, 93)]
        draw.line(points, fill=INK, width=10, joint="curve")
        for x, y, side in [(425, 224, -1), (439, 170, 1), (431, 131, -1), (431, 110, 1)]:
            x += sway * ((270 - y) / 180)
            end = x + side * (77 + 6 * math.sin(angle + y))
            draw.polygon([(x, y), ((x + end) / 2, y - 55), (end, y - 35), ((x + end) / 2, y + 6)],
                         fill="#498363" if side == 1 else "#729D65")
    elif name == "imports":
        draw.rounded_rectangle((315, 122, 538, 351), radius=20, fill="#AFC3AD")
        draw.rounded_rectangle((302, 105, 525, 337), radius=20, fill="#FBFAF4")
        for index in range(5):
            y = 144 + 33 * index
            for left, width in [(324, 98), (457, 44)]:
                draw.rounded_rectangle((left, y, left + width, y + 9), radius=4, fill="#709484")
        y = 226 + int(77 * math.sin(angle))
        draw.rounded_rectangle((286, y, 542, y + 11), radius=5, fill="#C4885E")
        for index in range(3):
            y = 281 + index * 24 + 8 * math.sin(angle + index)
            draw.ellipse((500, y, 571, y + 29), fill="#9D7040")
            draw.ellipse((500, y - 6, 571, y + 21), fill="#E4B66E")
    else:
        draw.ellipse((238, 163, 616, 373), fill="#A6BBAD")
        draw.ellipse((238, 152, 616, 357), fill="#F8F9EE")
        draw.ellipse((265, 174, 589, 335), outline="#D8E3D7", width=8)
        for points, color in [
            ([(330, 265), (436, 207), (534, 274), (419, 311)], "#A36E43"),
            ([(329, 249), (436, 195), (546, 256), (419, 297)], "#5C8657"),
            ([(333, 239), (436, 184), (538, 244), (419, 283)], "#C56A5B"),
            ([(329, 221), (436, 168), (537, 229), (419, 267)], "#E6B576"),
        ]:
            draw.polygon(points, fill=color)
        for index in range(3):
            x = 384 + index * 42 + math.sin(angle + index) * 9
            y = 124 + math.cos(angle + index) * 14
            draw.arc((x, y - 37, x + 30, y + 33), 98, 285, fill="#92AA96", width=5)
    return image


def render(name):
    OUT.mkdir(parents=True, exist_ok=True)
    scene(name, 0).save(OUT / f"{name}.jpg", quality=87, optimize=True)
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
        "-pixel_format", "rgb24", "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate", str(FPS),
        "-i", "-", "-an", "-c:v", "libx264", "-crf", "24", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(OUT / f"{name}.mp4"),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        for frame in range(FPS * SECONDS):
            encoder.stdin.write(scene(name, math.tau * frame / (FPS * SECONDS)).tobytes())
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError(f"FFmpeg failed for {name}")


if __name__ == "__main__":
    for scene_name in ("goals", "imports", "recipes"):
        render(scene_name)
