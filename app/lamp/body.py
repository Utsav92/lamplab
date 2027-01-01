"""Motion: the official recordings, dances and poses, as joint goals in degrees from home.

The upstream recordings are in calibrated servo units and upstream plays them as offsets from the pose the lamp is
standing in (os/crates/body/src/clips.rs), scaled down. The same is done here.
"""
import csv, math, pathlib
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
REC = ROOT / "vendor/behaviour/recordings"
HZ = 25.0
# [base yaw, shoulder, elbow, wrist pitch, head roll]
STAND = np.array([0.0, 45.0, 42.0, 0.0, 0.0])
TALL = np.array([0.0, 62.0, 62.0, -8.0, 0.0])
LOW = np.array([0.0, 26.0, 22.0, 6.0, 0.0])
SLEEP = np.array([0.0, 14.0, 10.0, 34.0, 8.0])
POSES = {"stand": STAND, "tall": TALL, "low": LOW, "sleep": SLEEP}
SCALE = 0.6


def _load():
    clips = {}
    for f in sorted(REC.glob("*.csv")):
        rows = np.array([[float(v) for v in r] for r in list(csv.reader(open(f)))[1:]])
        t, q = rows[:, 0], rows[:, 1:6]
        grid = np.arange(0, t[-1] + 1e-9, 1 / HZ)
        clips[f.stem] = np.stack([np.interp(grid, t, q[:, i]) for i in range(5)], 1) - q[0]
    return clips


CLIPS = _load()


def clip(name, base=STAND, yaw=0.0, scale=SCALE):
    """Frames (N x 5, degrees) of a recorded move laid over a pose, easing in and out."""
    off = CLIPS[name] * scale
    n = len(off)
    ease = np.clip(np.minimum(np.arange(n), n - 1 - np.arange(n)) / (0.5 * HZ), 0, 1)[:, None]
    out = base + off * ease
    out[:, 0] += yaw
    return out


def hold(pose, seconds, yaw=0.0):
    p = np.array(pose, float).copy(); p[0] += yaw
    return np.tile(p, (max(1, int(seconds * HZ)), 1))


def keys(poses, seconds_each, base=STAND, yaw=0.0):
    """Smooth moves through key offsets [yaw, shoulder, elbow, wrist, roll]."""
    pts = [np.zeros(5)] + [np.array(p, float) for p in poses] + [np.zeros(5)]
    n = max(2, int(seconds_each * HZ))
    s = (1 - np.cos(np.linspace(0, math.pi, n))) / 2
    out = np.concatenate([a + (b - a) * s[:, None] for a, b in zip(pts, pts[1:])])
    out = out + base
    out[:, 0] += yaw
    return out


def dance(style="groove", beat=0.6, bars=8, size=0.7, yaw=0.0):
    """Sway side to side on each beat with a bob (upstream little-dance), plus per-style flourishes."""
    step = beat * 2 if beat < 0.45 else beat
    sway, bob = 12 + 14 * size, 6 + 8 * size
    poses = []
    for i in range(int(bars * 2)):
        side = 1 if i % 2 else -1
        if style == "bounce":
            poses.append([side * sway * 0.4, bob, bob, -bob, 0] if i % 2 else [side * sway * 0.4, -bob, -bob, bob, 0])
        elif style == "jazz":
            poses.append([side * sway, bob * 0.5 * (i % 4 < 2), -bob * 0.5, side * 6, side * 24])
        elif style == "waltz":
            poses.append([sway * math.sin(i * math.pi / 3), bob * (i % 3 == 0), 0, -4 * (i % 3), 12 * math.sin(i * math.pi / 3)])
        else:  # groove / hype
            k = 1.3 if style == "hype" else 1.0
            poses.append([side * sway * k, bob * (i % 2), -bob * (i % 2), -bob * 0.6, side * 10 * k])
    return keys(poses, step, yaw=yaw)


GESTURES = {
    "head_pat": lambda **k: clip("happy_wiggle", scale=0.5, **k),
    "point_up": lambda **k: keys([[0, 10, 14, -30, 0]], 1.0, **k),
    "tilt": lambda **k: keys([[0, -4, -4, 10, 22], [0, -4, -4, 10, 22]], 0.6, **k),
    "stretch_invite": lambda **k: keys([[0, 18, 20, -20, 0], [0, 18, 20, -20, 14], [0, -8, -6, 10, 0]], 1.1, **k),
    "bow": lambda **k: keys([[0, -20, -14, 26, 0], [0, -20, -14, 26, 0]], 0.8, **k),
    "startle": lambda **k: keys([[0, 14, 16, -18, 0], [0, 14, 16, -18, 0]], 0.3, **k),
}


def move(name, yaw=0.0):
    """Any named move: a recording, a gesture or 'dance:<style>'."""
    if name.startswith("dance"):
        return dance(name.partition(":")[2] or "groove", yaw=yaw)
    if name in GESTURES:
        return GESTURES[name](yaw=yaw)
    if name in CLIPS:
        return clip(name, yaw=yaw)
    raise KeyError(name)


def names():
    return sorted(CLIPS) + sorted(GESTURES) + ["dance:" + s for s in ("groove", "bounce", "jazz", "waltz", "hype")]
