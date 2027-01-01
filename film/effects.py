"""Special effects around RoboLamp: one look for each light scene, and beat-locked effects while it dances.
Everything is drawn as light and added on top of the picture, anchored to the lamp head as the camera sees it."""
import math
import numpy as np
import cv2

W, H = 1920, 1080
SCENES = ("reading", "focus", "relax", "movie", "night", "energize")
DANCE = ((30.6, 42.5, 60 / 128), (130.6, 135.3, 0.5))
NEON = [(255, 45, 160), (40, 220, 255), (255, 214, 20), (130, 255, 120), (170, 100, 255)]


def _p(x, y):
    return int(round(x)), int(round(y))


def _rays(c, centre, t, colour, n=14, length=900, width=0.07, gain=0.5, spin=0.25):
    x, y = centre
    for k in range(n):
        a = 2 * math.pi * k / n + t * spin
        g = gain * (0.6 + 0.4 * math.sin(3 * t + k * 2.1))
        pts = np.array([_p(x, y), _p(x + length * math.cos(a - width), y + length * math.sin(a - width)),
                        _p(x + length * math.cos(a + width), y + length * math.sin(a + width))])
        cv2.fillConvexPoly(c, pts, [v * g * 0.45 for v in colour], cv2.LINE_AA)


def _rings(c, centre, phase, colour, n=3, reach=620, thick=10):
    for k in range(n):
        u = (phase + k / n) % 1
        cv2.circle(c, _p(*centre), int(70 + reach * u), [v * (1 - u) ** 1.5 for v in colour], max(1, int(thick * (1 - u)) + 1), cv2.LINE_AA)


def _sparkle(c, x, y, r, colour):
    cv2.line(c, _p(x - r, y), _p(x + r, y), colour, 2, cv2.LINE_AA)
    cv2.line(c, _p(x, y - r), _p(x, y + r), colour, 2, cv2.LINE_AA)
    cv2.circle(c, _p(x, y), max(1, int(r * 0.22)), colour, -1, cv2.LINE_AA)


def _orbit_sparkles(c, centre, t, colour, n=26, radius=230, seed=1):
    r = np.random.default_rng(seed)
    for k in range(n):
        a, rr, s = r.uniform(0, 6.3), r.uniform(0.5, 1.7) * radius, r.uniform(0.4, 1.6)
        a += t * s
        twinkle = max(0.0, math.sin(t * 6 * s + k))
        _sparkle(c, centre[0] + rr * math.cos(a), centre[1] + rr * 0.6 * math.sin(a), 4 + 13 * twinkle, [v * twinkle for v in colour])


def _note(c, x, y, s, colour):
    cv2.ellipse(c, _p(x, y), _p(11 * s, 8 * s), -20, 0, 360, colour, -1, cv2.LINE_AA)
    cv2.line(c, _p(x + 10 * s, y), _p(x + 10 * s, y - 42 * s), colour, max(2, int(4 * s)), cv2.LINE_AA)
    cv2.line(c, _p(x + 10 * s, y - 42 * s), _p(x + 25 * s, y - 30 * s), colour, max(2, int(5 * s)), cv2.LINE_AA)


def _bolt(c, a, b, rng, colour):
    pts = [np.array(a, float)]
    for k in range(1, 9):
        u = k / 9
        pts.append(np.array(a) * (1 - u) + np.array(b) * u + rng.uniform(-38, 38, 2))
    pts.append(np.array(b, float))
    cv2.polylines(c, [np.array(pts, np.int32)], False, colour, 5, cv2.LINE_AA)


def _scene(c, name, age, centre, t, frame):
    """The six light modes, 1.5 s each."""
    x, y = centre
    punch = max(0.0, 1 - age / 0.35)
    if name == "reading":
        _rays(c, centre, t, (255, 190, 100), n=10, gain=0.6, spin=0.12)
        letters = np.zeros(c.shape, np.uint8)                     # letters lifting off the page
        for k in range(16):
            u = (age * 0.6 + k * 0.137) % 1
            cv2.putText(letters, "abcdefghij"[k % 10], _p(x - 420 + (k * 211) % 840, y + 330 - 430 * u), cv2.FONT_HERSHEY_TRIPLEX,
                        1.1, [int(v * (1 - u)) for v in (255, 220, 160)], 2, cv2.LINE_AA)
        c += letters
    elif name == "focus":
        for k, r in enumerate((150, 240, 340)):
            start = (t * (90 + 50 * k) * (-1) ** k) % 360
            for q in range(3):
                cv2.ellipse(c, _p(x, y), (r, r), start + q * 120, 0, 70, (110, 220, 255), 6, cv2.LINE_AA)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            cv2.line(c, _p(x + dx * 370, y + dy * 370), _p(x + dx * 440, y + dy * 440), (110, 220, 255), 6, cv2.LINE_AA)
    elif name == "relax":
        r = np.random.default_rng(8)
        for k in range(22):
            px, py, s = r.uniform(0, W), r.uniform(0, H), r.uniform(20, 70)
            col = ((255, 140, 90), (255, 110, 170), (190, 130, 255))[k % 3]
            cv2.circle(c, _p(px + 30 * math.sin(t + k), py - 55 * age), int(s), [v * 0.32 for v in col], -1, cv2.LINE_AA)
        _rings(c, centre, t * 0.35, (255, 150, 100), n=3, thick=14)
    elif name == "movie":
        for k in range(2):                                        # projector beams sweeping the room
            a = math.pi * (0.15 + 0.7 * k) + 0.12 * math.sin(t * 2 + k)
            pts = np.array([_p(x, y), _p(x + 1500 * math.cos(a - 0.14), y + 1500 * math.sin(a - 0.14)),
                            _p(x + 1500 * math.cos(a + 0.14), y + 1500 * math.sin(a + 0.14))])
            cv2.fillConvexPoly(c, pts, (30, 50, 110), cv2.LINE_AA)
        for k in range(24):
            px = (k * 92 + age * 420) % (W + 90) - 45
            for py in (132, H - 156):
                cv2.rectangle(c, _p(px, py), _p(px + 40, py + 24), (170, 190, 230), -1)
    elif name == "night":
        r = np.random.default_rng(4)
        for k in range(70):
            tw = 0.5 + 0.5 * math.sin(t * 5 + k)
            _sparkle(c, r.uniform(0, W), r.uniform(0, H * 0.6), 3 + 8 * tw, [v * tw for v in (190, 210, 255)])
        moon = np.zeros_like(c)
        cv2.circle(moon, _p(x - 330, y - 200), 66, (170, 190, 255), -1, cv2.LINE_AA)
        cv2.circle(moon, _p(x - 298, y - 222), 60, (0, 0, 0), -1, cv2.LINE_AA)
        c += moon
    else:
        _rays(c, centre, t, (255, 230, 120), n=22, gain=0.85, spin=1.4, width=0.045)
        rng = np.random.default_rng(frame // 2)
        for k in range(5):
            a = rng.uniform(0, 6.3)
            _bolt(c, (x + 90 * math.cos(a), y + 90 * math.sin(a)), (x + 430 * math.cos(a), y + 430 * math.sin(a)), rng, (255, 250, 190))
    if punch:                                                     # a shockwave when the scene switches
        cv2.circle(c, _p(x, y), int(60 + 900 * (1 - punch)), (255 * punch,) * 3, max(2, int(22 * punch)), cv2.LINE_AA)


def _dance(c, frames, i, t, t0, beat, centre, project):
    f = frames[i]
    k = (t - t0) / beat
    pulse = math.exp(-5 * (k % 1))
    colour = NEON[int(k) % len(NEON)]
    other = NEON[(int(k) + 2) % len(NEON)]
    x, y = centre
    # neon ribbons showing where the head has just been
    for off, col in ((0.0, colour), (0.035, other)):
        pts = []
        for j in range(i, max(-1, i - 26), -1):
            h = frames[j]["lamp"][5]
            q = project(f, (h[0], h[1], h[2] + off))
            pts.append(q)
        for n, (a, b) in enumerate(zip(pts, pts[1:])):
            if a and b:
                fade = 1 - n / 26
                cv2.line(c, _p(*a), _p(*b), [v * fade for v in col], max(2, int(16 * fade)), cv2.LINE_AA)
    _rings(c, centre, (k % 1) / 2 + 0.0, colour, n=2, reach=780, thick=16)
    _rays(c, centre, t, other, n=12, gain=0.3 + 0.55 * pulse, spin=0.9)
    for n in range(9):                                            # notes rising out of the lamp
        u = (k / 4 + n / 9) % 1
        col = NEON[n % len(NEON)]
        _note(c, x + (n - 4) * 90 * (0.4 + u) + 30 * math.sin(t * 4 + n), y + 40 - 430 * u, 0.8 + 0.7 * u, [v * (1 - u) for v in col])
    for n in range(4):                                            # lasers from the top corners
        src = (0 if n < 2 else W, -20)
        a = (math.pi * 0.25 if n < 2 else math.pi * 0.75) + 0.28 * math.sin(t * 2.3 + n * 1.9)
        col = NEON[(n + int(k / 2)) % len(NEON)]
        cv2.line(c, src, _p(src[0] + 2300 * math.cos(a), src[1] + 2300 * math.sin(a)), [v * (0.35 + 0.4 * pulse) for v in col], 5, cv2.LINE_AA)
    bars = 40                                                     # equaliser along the floor
    for n in range(bars):
        h = 20 + 120 * abs(math.sin(n * 0.7 + t * 9) * math.sin(n * 0.23 - t * 3)) * (0.4 + pulse)
        cv2.rectangle(c, _p(n * W / bars + 8, H - h), _p((n + 1) * W / bars - 8, H), [v * 0.4 for v in NEON[(n // 8) % len(NEON)]], -1)
    _orbit_sparkles(c, centre, t, (255, 255, 255), n=22)


def _confetti(c, t, t0):
    r = np.random.default_rng(12)
    for k in range(150):
        px, start, speed = r.uniform(0, W), r.uniform(-H, 0), r.uniform(260, 620)
        y = (start + (t - t0) * speed) % (H + 80) - 40
        a = t * r.uniform(2, 9) + k
        dx, dy = 13 * math.cos(a), 13 * math.sin(a) * 0.45
        cv2.line(c, _p(px + 24 * math.sin(a * 0.4) - dx, y - dy), _p(px + 24 * math.sin(a * 0.4) + dx, y + dy), NEON[k % 5], 7, cv2.LINE_AA)


def apply(img, frames, i, project):
    """img: the rendered frame (uint8 RGB). -> the same frame with this moment's effects, or untouched."""
    t = i / 25
    f = frames[i]
    centre = project(f, f["lamp"][5][:3])
    if centre is None or not (-400 < centre[0] < W + 400 and -400 < centre[1] < H + 400):
        centre = (W / 2, H / 2)
    c = np.zeros((H, W, 3), np.float32)
    used = False
    if 43.2 <= t < 52.2:
        n = int((t - 43.2) / 1.5)
        _scene(c, SCENES[min(n, 5)], (t - 43.2) % 1.5, centre, t, i)
        used = True
    for t0, t1, beat in DANCE:
        if t0 <= t < t1:
            _dance(c, frames, i, t, t0, beat, centre, project)
            if t >= 34.0:
                _confetti(c, t, max(t0, 34.0))
            used = True
    if 1.5 <= t < 5.5:                                            # waking up
        _orbit_sparkles(c, centre, t, (130, 210, 255), n=34, radius=190, seed=5)
        if t >= 3.0:
            _rings(c, centre, min(0.999, (t - 3.0) / 2.5), (255, 200, 140), n=1, reach=900, thick=18)
        used = True
    if 62.6 <= t < 66.0:                                          # finding the keys
        keys = project(f, (f["beam"][0] + f["beam"][3] * 0.3, f["beam"][1] + f["beam"][4] * 0.3, 0.76))
        if keys:
            _rings(c, keys, t * 1.2, (90, 255, 200), n=3, reach=170, thick=8)
            _orbit_sparkles(c, keys, t, (255, 230, 140), n=14, radius=80, seed=9)
            used = True
    if not used:
        return img
    # bloom: the drawn light plus a soft wide glow of itself
    small = cv2.resize(c, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
    halo = cv2.resize(cv2.GaussianBlur(small, (0, 0), 7), (W, H), interpolation=cv2.INTER_LINEAR)
    light = np.clip((c * 0.8 + halo * 1.5) / 255, 0, 1)
    base = img.astype(np.float32) / 255
    return ((1 - (1 - base) * (1 - light)) * 255).astype(np.uint8)
