"""Turns the Unreal frames into the finished film: comic-book animation look (ink, halftone dots, colour fringing,
speed lines, sound words, panels), speech bubbles, titles and cards, plus the soundtrack.
    ../.venv/bin/python post.py                 -> ~/Desktop/RoboLamp_launch.mp4
    ../.venv/bin/python post.py --stills 12 400 -> out/check/*.png
"""
import json, math, multiprocessing as mp, pathlib, subprocess, sys
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter

import effects

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "out"
W, H, FPS = 1920, 1080, 25
exec_ns = {}
frames = [json.loads(l) for l in open(OUT / "frames.jsonl")]
cues = json.load(open(OUT / "cues.json"))
meta = json.load(open(OUT / "meta.json"))
# the burst list lives with the soundtrack so that pictures and pops stay together
src = (HERE / "sound.py").read_text()
BURSTS = eval(src[src.index("BURSTS = [") + 9:src.index("# ---------------------------------------------------------------- voices")].strip())

COL = dict(yellow=(255, 214, 10), cyan=(30, 220, 255), pink=(255, 45, 140), red=(255, 50, 40), white=(255, 255, 255))
CUTS = [i for i, f in enumerate(frames) if f["cut"] and i]
WIPES = [(11.0, "cyan"), (17.6, "pink"), (27.6, "yellow"), (42.5, "cyan"), (52.3, "pink"), (60.8, "yellow"), (68.0, "cyan"),
         (80.0, "pink"), (89.5, "yellow"), (103.6, "red"), (112.0, "cyan"), (121.5, "pink"), (130.5, "yellow"), (137.2, "cyan")]
SPEED = [(8.4, 10.6), (30.6, 33.0), (36.8, 39.0), (105.6, 108.0), (130.6, 133.0)]
ON_TWOS = [(30.6, 42.5), (130.6, 135.3)]
TRIPLE = [(34.5, 36.7)]
TRANSLATE = {"こんにちは！おかえりなさい。": "Hello! Welcome home.", "Ahora en español, por favor.": "Now in Spanish, please.",
             "¡Hola! Me alegra mucho verte.": "Hello! So happy to see you.", "Très bien ! That was perfect.": "Very good!"}


def font(size, kind="text", weight="Semibold"):
    if kind == "comic":
        return ImageFont.truetype("/System/Library/Fonts/Supplemental/Impact.ttf", size)
    if kind == "cjk":
        return ImageFont.truetype("/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc", size)
    f = ImageFont.truetype("/System/Library/Fonts/SFNS.ttf", size)
    try:
        f.set_variation_by_name(weight)
    except (OSError, ValueError):
        pass
    return f


def clamp(v, a=0.0, b=1.0):
    return min(b, max(a, v))


def pop_in(x):
    """0..1 with a small overshoot."""
    x = clamp(x)
    return 1 + 2.7 * (x - 1) ** 3 + 1.7 * (x - 1) ** 2


def project(f, p):
    c = f["cam"]
    eye, aim = np.array(c[:3]), np.array(c[3:6])
    fwd = (aim - eye) / np.linalg.norm(aim - eye)
    right = np.cross(fwd, [0, 0, 1]); right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    v = np.array(p) - eye
    depth = float(v @ fwd)
    if depth < 0.05:
        return None
    k = 1 / (depth * math.tan(math.radians(c[6]) / 2))
    x, y = float(v @ right) * k, float(v @ up) * k
    r = math.radians(c[8])
    x, y = x * math.cos(r) - y * math.sin(r), x * math.sin(r) + y * math.cos(r)
    return W / 2 * (1 + x), H / 2 - W / 2 * y


def anchor(f, where):
    if where == "lamp":
        return project(f, f["lamp"][5][:3])
    if where == "robot":
        return project(f, f["head"])
    if where == "keys":
        return project(f, meta["spots"]["keys"])
    if where == "door":
        return project(f, (3.45, 0.25, 1.7))
    return project(f, (-3.0, 1.65, 1.7))


# ------------------------------------------------------------------ the drawn look
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)


def dot_screen(cell, angle):
    c, s = math.cos(angle), math.sin(angle)
    u, v = (xx * c + yy * s) / cell, (-xx * s + yy * c) / cell
    return np.sqrt((u - np.floor(u) - 0.5) ** 2 + (v - np.floor(v) - 0.5) ** 2)


DOTS = dot_screen(8.0, math.radians(45))
DOTS2 = dot_screen(13.0, math.radians(15))


# lifts the shadows and mid tones of the night scene without clipping the highlights
_x = np.linspace(0, 1, 256)
_v = 0.035 + 0.965 * _x ** 0.6 * 1.1
_v = np.where(_v > 0.78, 0.78 + 0.22 * np.tanh((_v - 0.78) / 0.22), _v)          # soft shoulder for the highlights
BRIGHTEN = (np.clip(_v, 0, 1) * 255).astype(np.uint8)


DARK = "--dark" in sys.argv                      # the first cut, without the brightness lift


def comic(img, fringe):
    x = img.astype(np.float32) / 255
    lum = x @ np.array([0.299, 0.587, 0.114], np.float32)
    x = lum[..., None] + (x - lum[..., None]) * 1.28                        # richer colour
    x = np.clip((x - 0.5) * 1.08 + 0.515, 0, 1)
    steps = np.round(x * 6) / 6                                               # flatter, painted tones
    x = x * 0.74 + steps * 0.26
    soft = cv2.GaussianBlur(lum, (0, 0), 1.1)
    gx, gy = cv2.Sobel(soft, cv2.CV_32F, 1, 0), cv2.Sobel(soft, cv2.CV_32F, 0, 1)
    ink = np.clip((np.sqrt(gx * gx + gy * gy) - 0.32) * 1.8, 0, 1)
    x *= (1 - 0.72 * ink)[..., None]
    # Ben-Day dots: dark ones in the shadows, light ones across the half tones
    shade = np.clip((0.42 - lum) / 0.42, 0, 1)
    d = np.clip((0.55 * shade - DOTS) * 7, 0, 1)
    x *= (1 - 0.34 * d)[..., None]
    mid = np.clip(1 - np.abs(lum - 0.55) / 0.3, 0, 1)
    d2 = np.clip((0.34 * mid - DOTS2) * 9, 0, 1)
    x += d2[..., None] * 0.085
    out = np.clip(x * 255, 0, 255).astype(np.uint8)
    # printing plates slightly out of register
    if fringe:
        out[..., 0] = np.roll(out[..., 0], fringe, axis=1)
        out[..., 2] = np.roll(out[..., 2], -fringe, axis=1)
    return out


def speed_lines(draw, centre, seed, alpha):
    r = np.random.default_rng(seed)
    cx, cy = centre
    for _ in range(90):
        a = r.uniform(0, 2 * math.pi)
        r0, r1 = r.uniform(520, 820), 1400
        w = r.uniform(0.002, 0.008)
        draw.polygon([(cx + r0 * math.cos(a), cy + r0 * math.sin(a)), (cx + r1 * math.cos(a - w), cy + r1 * math.sin(a - w)),
                      (cx + r1 * math.cos(a + w), cy + r1 * math.sin(a + w))], fill=(255, 255, 255, int(alpha * r.uniform(60, 170))))


def lettering(text, f, fill, stroke=8, shadow=True):
    """Comic display type: black outline with magenta and cyan shadows."""
    box = f.getbbox(text, stroke_width=stroke)
    pad = 26
    im = Image.new("RGBA", (box[2] - box[0] + 2 * pad, box[3] - box[1] + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    o = (pad - box[0], pad - box[1])
    if shadow:
        d.text((o[0] - 9, o[1] + 3), text, font=f, fill=COL["pink"] + (235,), stroke_width=stroke, stroke_fill=COL["pink"] + (235,))
        d.text((o[0] + 10, o[1] + 9), text, font=f, fill=COL["cyan"] + (235,), stroke_width=stroke, stroke_fill=COL["cyan"] + (235,))
    d.text(o, text, font=f, fill=fill + (255,), stroke_width=stroke, stroke_fill=(10, 8, 18, 255))
    return im


def stamp(layer, im, centre, scale=1.0, angle=0.0, alpha=1.0):
    if scale <= 0.02 or alpha <= 0.02:
        return
    if scale != 1.0:
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.BICUBIC)
    if angle:
        im = im.rotate(angle, Image.BICUBIC, expand=True)
    if alpha < 1:
        im = im.copy()
        im.putalpha(im.getchannel("A").point(lambda v: int(v * alpha)))
    x, y = int(centre[0] - im.width / 2), int(centre[1] - im.height / 2)
    if x + im.width <= 0 or y + im.height <= 0 or x >= W or y >= H:       # still sliding in from off screen
        return
    layer.alpha_composite(im, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))


def burst(layer, word, where, colour, age):
    f = font(88 if len(word) < 8 else 68, "comic")
    text = lettering(word, f, (255, 255, 255), 7, shadow=False)
    R = text.width * 0.62
    size = int(R * 2.6)
    im = Image.new("RGBA", (size, int(size * 0.72)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, cy = im.width / 2, im.height / 2
    for r, col in ((1.0, (10, 8, 18)), (0.93, COL[colour])):
        pts = []
        for i in range(28):
            a = i * math.pi / 14
            k = r * (1.0 if i % 2 == 0 else 0.72)
            pts.append((cx + cx * k * math.cos(a), cy + cy * k * math.sin(a)))
        d.polygon(pts, fill=col + (255,))
    im.alpha_composite(text, (int(cx - text.width / 2), int(cy - text.height / 2)))
    stamp(layer, im, where, pop_in(age / 0.22), 9 if int(age * 12) % 2 else 6, clamp((1.15 - age) / 0.2))


def wrap(text, f, width):
    words = list(text) if f.getbbox(text)[2] > width and " " not in text else text.split(" ")
    joiner = "" if " " not in text else " "
    lines = [""]
    for w in words:
        t = (lines[-1] + joiner + w).strip()
        if f.getbbox(t)[2] > width and lines[-1]:
            lines.append(w)
        else:
            lines[-1] = t
    return lines


def bubble(layer, f, s, t, card_side):
    who = s["who"]
    a = anchor(f, "lamp" if who == "Lamp" else "robot")
    age = t - s["t"]
    fnt = font(38, "cjk") if s["lang"] == "ja" else font(40, "text", "Bold")
    lines = wrap(s["text"], fnt, 520)
    note = TRANSLATE.get(s["text"])
    small = font(28, "text", "Medium")
    tw = max([fnt.getbbox(l)[2] for l in lines] + ([small.getbbox(note)[2]] if note else []) + [200])
    bw, bh = tw + 70, len(lines) * 52 + 74 + (40 if note else 0)
    onscreen = a is not None and -100 < a[0] < W + 100 and -100 < a[1] < H + 100
    if onscreen:
        side = -1 if a[0] > W / 2 else 1
        cx = a[0] + side * (bw / 2 + 120)
        cy = a[1] - 170 - bh / 2 if a[1] > 420 else a[1] + 200 + bh / 2
    else:
        cx, cy = W / 2 + (-430 if who == "Lamp" else 430), H - 200
    if card_side and (cx - W / 2) * card_side > 0 and cy < 640:
        cx = W / 2 - card_side * 430
    cx = clamp(cx, bw / 2 + 40, W - bw / 2 - 40)
    low = 330 if any(m["style"] == "chapter" and m["t"] <= t < m["t"] + m["dur"] for m in cues["titles"]) else 40
    cy = clamp(cy, bh / 2 + 36, H - bh / 2 - low)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    fill = (255, 255, 255, 250) if who == "Lamp" else (205, 242, 255, 250)
    box = (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2)
    if onscreen:
        vx, vy = a[0] - cx, a[1] - cy
        dist = math.hypot(vx, vy) or 1
        tip = (cx + vx * max(0.0, 1 - 80 / dist), cy + vy * max(0.0, 1 - 80 / dist))
        px, py = -vy / dist * 30, vx / dist * 30
        d.polygon([(cx + px, cy + py), tip, (cx - px, cy - py)], fill=fill, outline=(10, 8, 18, 255), width=6)
    d.rounded_rectangle(box, 44, fill=fill, outline=(10, 8, 18, 255), width=6)
    tag = "ROBOLAMP" if who == "Lamp" else "UNITREE G1"
    d.text((box[0] + 34, box[1] + 16), tag, font=font(28, "comic"), fill=(214, 20, 110, 255) if who == "Lamp" else (0, 110, 190, 255))
    for i, line in enumerate(lines):
        d.text((box[0] + 34, box[1] + 56 + i * 52), line, font=fnt, fill=(16, 14, 24, 255))
    if note:
        d.text((box[0] + 34, box[1] + 62 + len(lines) * 52), note, font=small, fill=(100, 96, 116, 255))
    k = pop_in(age / 0.2)
    if k < 0.999:
        crop = im.crop((int(box[0] - 8), int(box[1] - 8), int(box[2] + 8), int(box[3] + 8)))
        stamp(layer, crop, (cx, cy), 0.6 + 0.4 * k, 0, clamp(age / 0.1))
    else:
        layer.alpha_composite(im)


CARDS = {}
CARD_SIDE = {"recognise": -1, "worksheet": 1, "language": -1, "wellbeing": -1, "air": -1, "home": 1, "agents": -1}


def card(name):
    if name not in CARDS:
        art = Image.open(OUT / "tex" / ("P_%s.png" % name)).convert("RGBA").resize((600, 375), Image.LANCZOS)
        im = Image.new("RGBA", (660, 435), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle((24, 24, 660, 435), fill=(0, 0, 0, 150))                        # offset shadow
        d.rectangle((0, 0, 636, 411), fill=(255, 255, 255, 255), outline=(10, 8, 18, 255), width=6)
        d.rectangle((15, 15, 621, 396), fill=(6, 12, 24, 255), outline=(10, 8, 18, 255), width=4)
        im.alpha_composite(art, (18, 18))
        CARDS[name] = im
    return CARDS[name]


def titles(layer, t):
    for m in cues["titles"]:
        age, left = t - m["t"], m["t"] + m["dur"] - t
        if age < 0 or left < 0:
            continue
        a = clamp(left / 0.35)
        style = m["style"]
        if style == "hero":
            im = lettering(m["text"], font(210, "text", "Black"), (255, 255, 255), 6)
            stamp(layer, im, (W / 2, H * 0.80), 0.85 + 0.15 * pop_in(age / 0.45) + age * 0.012, 0, a)
        elif style == "tag":
            im = lettering(m["text"], font(62, "text", "Medium"), (255, 255, 255), 4, shadow=False)
            stamp(layer, im, (W / 2, H * 0.84), 1.0 + age * 0.015, 0, a * clamp(age / 0.4))
        elif style == "chapter":
            im = lettering(m["text"].upper(), font(96, "comic"), (255, 255, 255), 8)
            x = 70 + im.width / 2 - (1 - clamp(age / 0.3)) ** 2 * 900
            stamp(layer, im, (x, H - 190), 1.0, 3, a)
            if m["sub"]:
                f = font(36, "text", "Bold")
                tw = f.getbbox(m["sub"])[2]
                box = Image.new("RGBA", (tw + 56, 68), (0, 0, 0, 0))
                d = ImageDraw.Draw(box)
                d.rectangle((0, 0, tw + 55, 67), fill=COL["yellow"] + (255,), outline=(10, 8, 18, 255), width=5)
                d.text((28, 11), m["sub"], font=f, fill=(16, 14, 24, 255))
                stamp(layer, box, (100 + box.width / 2 - (1 - clamp((age - 0.15) / 0.3)) ** 2 * 900, H - 82), 1.0, 1.2, a)
        elif style == "mode":
            im = lettering(m["text"], font(150, "comic"), COL["yellow"], 9)
            stamp(layer, im, (W / 2, 175), 0.7 + 0.3 * pop_in(age / 0.2), -3, a if left < 0.2 else 1)
        elif style == "end":
            shade = Image.new("RGBA", (W, H), (2, 2, 8, int(120 * clamp(age / 1.0))))
            layer.alpha_composite(shade)
            im = lettering(m["text"], font(230, "text", "Black"), (255, 255, 255), 7)
            stamp(layer, im, (W / 2, H * 0.40), 0.8 + 0.2 * pop_in(age / 0.5) + age * 0.008)
            sub = lettering(m["sub"], font(58, "text", "Medium"), (255, 255, 255), 4, shadow=False)
            stamp(layer, sub, (W / 2, H * 0.60), 1.0, 0, clamp((age - 0.8) / 0.5))
            soon = lettering("A CONCEPT FILM  ·  MADE IN SIMULATION", font(30, "text", "Bold"), (170, 190, 215), 3, shadow=False)
            stamp(layer, soon, (W / 2, H * 0.92), 1.0, 0, clamp((age - 1.6) / 0.5))


def reticle(layer, f, t):
    """The scan when the lamp recognises the robot."""
    a = anchor(f, "robot")
    if not (10.4 <= t < 14.0) or a is None or not (0 < a[0] < W and 0 < a[1] < H):
        return
    c = f["cam"]
    dist = np.linalg.norm(np.array(f["head"]) - np.array(c[:3]))
    R = clamp(0.2 * W / 2 / (dist * math.tan(math.radians(c[6]) / 2)), 70, 300)
    k = 1.8 - 0.8 * pop_in((t - 10.4) / 0.5)
    d = ImageDraw.Draw(layer)
    r = R * k
    col = (90, 255, 180, 255)
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = a[0] + sx * r, a[1] + sy * r
            d.line([(x, y - sy * r * 0.45), (x, y), (x - sx * r * 0.45, y)], fill=col, width=8)
    d.arc((a[0] - r * 1.3, a[1] - r * 1.3, a[0] + r * 1.3, a[1] + r * 1.3), t * 220, t * 220 + 70, fill=col, width=5)
    y = a[1] - r + 2 * r * ((t * 1.4) % 1)
    d.line([(a[0] - r, y), (a[0] + r, y)], fill=(90, 255, 180, 150), width=3)
    if t > 11.2:
        label = "UNITREE G1  ·  IDENTIFIED"
        fnt = font(32, "comic")
        tw = fnt.getbbox(label)[2]
        x = clamp(a[0] - tw / 2, 20, W - tw - 40)
        y = min(a[1] + r + 18, H - 300)
        d.rectangle((x - 16, y, x + tw + 16, y + 52), fill=(8, 20, 16, 235), outline=col, width=4)
        d.text((x, y + 7), label, font=fnt, fill=col)


def panels_split(img, f):
    """One moment seen three ways, as slanted comic panels."""
    base = Image.fromarray(img)
    page = Image.new("RGB", (W, H), (248, 244, 232))
    lamp = anchor(f, "lamp") or (W / 2, H / 2)
    robot = anchor(f, "robot") or (W / 2, H / 2)
    mid = ((lamp[0] + robot[0]) / 2, (lamp[1] + robot[1]) / 2 + 120)

    def view(c, zoom):
        w, h = W / zoom, H / zoom
        x = clamp(c[0] - w / 2, 0, W - w)
        y = clamp(c[1] - h / 2, 0, H - h)
        return base.crop((int(x), int(y), int(x + w), int(y + h))).resize((W, H), Image.BICUBIC)

    shapes = [([(18, 18), (760, 18), (610, H - 18), (18, H - 18)], view(lamp, 2.2), -600),
              ([(784, 18), (1390, 18), (1240, H - 18), (634, H - 18)], view(mid, 1.15), 0),
              ([(1414, 18), (W - 18, 18), (W - 18, H - 18), (1264, H - 18)], view(robot, 1.9), 420)]
    d = ImageDraw.Draw(page)
    for poly, art, shift in shapes:
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).polygon(poly, fill=255)
        moved = Image.new("RGB", (W, H))
        moved.paste(art, (shift, 0))
        page.paste(moved, (0, 0), mask)
        d.line(poly + [poly[0]], fill=(10, 8, 18), width=10)
    return np.array(page)


def render(i):
    t = i / FPS
    src_i = i - i % 2 if any(a <= t < b for a, b in ON_TWOS) else i      # "on twos" while dancing
    f = frames[src_i]
    path = OUT / "frames" / ("f%05d.png" % src_i)
    img = np.array(Image.open(path).convert("RGB"))
    since = min([i - c for c in CUTS if 0 <= i - c < 8] or [99])
    impact = max([clamp(1 - (t - b[0]) / 0.3) for b in BURSTS if 0 <= t - b[0] < 0.3] or [0])
    fringe = 2 + (max(0, 6 - since)) + int(9 * impact)
    if impact > 0.3:                                                       # the frame jolts on a hit
        r = np.random.default_rng(i)
        dx, dy = (r.integers(-14, 15, 2) * impact).astype(int)
        big = cv2.resize(img, (W + 40, H + 24))
        img = big[12 + dy:12 + dy + H, 20 + dx:20 + dx + W].copy()
    if not DARK:
        img = cv2.LUT(cv2.medianBlur(img, 3), BRIGHTEN)                    # median: no boosted grain
    img = effects.apply(img, frames, src_i, project)
    if any(a <= t < b for a, b in TRIPLE):
        img = panels_split(img, f)
    img = comic(img, fringe)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for a, b in SPEED:
        if a <= t < b:
            speed_lines(d, anchor(f, "robot" if a < 20 else "lamp") or (W / 2, H / 2), i // 2, clamp((b - t) / 0.4))
    reticle(layer, f, t)
    card_side = 0
    for name, alpha in f["panels"].items():
        if name not in CARD_SIDE:
            continue
        side = CARD_SIDE[name]
        card_side = side
        x = W / 2 + side * (W / 2 - 380) + side * (1 - alpha) ** 2 * 800
        stamp(layer, card(name), (x, 300), 1.0, -side * 2.5, clamp(alpha * 2))
    for where_t, word, where, colour in BURSTS:
        age = t - where_t
        if 0 <= age < 1.15:
            p = anchor(f, where) or (W / 2, H / 3)
            x = clamp(p[0] + (240 if p[0] < W / 2 else -240), 260, W - 260)
            y = clamp(p[1] - 190, 150, H - 330)
            if card_side and any(s["t"] <= t < s["t"] + s["dur"] + 0.2 for s in cues["speech"]):
                x, y = W / 2 + card_side * 520, 660                        # under the card, clear of the bubble
            elif card_side and (x - W / 2) * card_side > 0 and y < 620:
                x = W / 2 - card_side * 130
            burst(layer, word, (x, y), colour, age)
    for s in cues["speech"]:
        if s["t"] <= t < s["t"] + s["dur"] + 0.2:
            bubble(layer, f, s, t, card_side)
    titles(layer, t)
    for wt, colour in WIPES:                                                 # a slanted band sweeps between chapters
        u = (t - wt + 0.22) / 0.44
        if 0 <= u <= 1:
            x = -1500 + u * (W + 2000)
            for off, col, width in ((0, COL[colour], 620), (-130, (10, 8, 18), 90), (650, (255, 255, 255), 70)):
                d.polygon([(x + off + 320, -10), (x + off + 320 + width, -10), (x + off + width, H + 10), (x + off, H + 10)], fill=col + (255,))
    out = Image.fromarray(img).convert("RGBA")
    out.alpha_composite(layer)
    out = out.convert("RGB")
    if since == 0:
        out = Image.blend(out, Image.new("RGB", out.size, (255, 255, 255)), 0.28)
    fade = min(1.0, t / 0.8, (150 - t) / 0.8)
    if fade < 1:
        out = Image.blend(Image.new("RGB", out.size), out, clamp(fade))
    return out


def raw(i):
    return render(i).tobytes()


def main():
    cv2.setNumThreads(1)
    if "--stills" in sys.argv:
        (OUT / "check").mkdir(exist_ok=True)
        for old in (OUT / "check").glob("*.png"):
            old.unlink()
        for s in sys.argv[sys.argv.index("--stills") + 1:]:
            i = int(float(s) * FPS)
            render(i).save(OUT / "check" / ("f%05d.png" % i))
        return
    target = pathlib.Path.home() / ("Desktop/RoboLamp_launch_dark.mp4" if DARK else "Desktop/RoboLamp_launch.mp4")
    n = len(frames)
    smooth = [] if DARK else ["-vf", "hqdn3d=1.5:1.5:7:7", "-maxrate", "16M", "-bufsize", "32M"]
    enc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
                            "-r", str(FPS), "-i", "-", "-i", str(OUT / "soundtrack.wav"), *smooth, "-c:v", "libx264", "-preset", "medium",
                            "-crf", "19", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart",
                            "-shortest", str(target)], stdin=subprocess.PIPE)
    with mp.Pool(8, initializer=cv2.setNumThreads, initargs=(1,)) as pool:
        for k, data in enumerate(pool.imap(raw, range(n), chunksize=4)):
            enc.stdin.write(data)
            if k % 500 == 0:
                print("frame", k, flush=True)
    enc.stdin.close()
    if enc.wait():
        sys.exit("ffmpeg failed")
    print("written", target)


if __name__ == "__main__":
    main()
