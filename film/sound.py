"""The soundtrack, all made here: score, dance track, movie sound effects, and the two voices (Kokoro, via revoice.py;
the robot's given a metallic edge). Effects follow the picture: cuts, steps, servo motion, events.
    ../.venv/bin/python sound.py   ->  out/soundtrack.wav
"""
import json, pathlib, wave
import numpy as np

OUT = pathlib.Path(__file__).resolve().parent / "out"
SR, DUR, FPS = 48000, 150.0, 25
N = int(SR * DUR)
rng = np.random.default_rng(3)
frames = [json.loads(l) for l in open(OUT / "frames.jsonl")]
cues = json.load(open(OUT / "cues.json"))
meta = json.load(open(OUT / "meta.json"))
music, sfx, voice = (np.zeros((N, 2)) for _ in range(3))


def put(bus, t, x, gain=1.0, pan=0.0):
    i = int(t * SR)
    if i >= N or i < 0:
        return
    x = x[:N - i]
    if x.ndim == 1:
        x = np.stack([x * np.sqrt((1 - pan) / 2), x * np.sqrt((1 + pan) / 2)], 1) * 1.41
    bus[i:i + len(x)] += x * gain


def tt(d):
    return np.arange(int(d * SR)) / SR


def env(x, a=0.005, r=0.05):
    n, na, nr = len(x), max(1, int(a * SR)), max(1, int(r * SR))
    e = np.ones(n)
    e[:na] = np.linspace(0, 1, na)[:n]
    e[-nr:] *= np.linspace(1, 0, nr)[-n:]
    return x * e


def lowpass(x, hz):
    f = np.fft.rfft(x)
    freq = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(f / (1 + (freq / hz) ** 4), len(x))


def noise(d):
    return rng.standard_normal(int(d * SR))


def sweep(d, f0, f1):
    f = np.geomspace(f0, f1, int(d * SR))
    return np.sin(2 * np.pi * np.cumsum(f) / SR)


def note(m):
    return 440 * 2 ** ((m - 69) / 12)


# ---------------------------------------------------------------- instruments and effects
def pad(midis, d):
    t = tt(d)
    x = sum(np.sin(2 * np.pi * note(m) * (1 + dt) * t) + 0.35 * np.sin(4 * np.pi * note(m) * (1 - dt) * t)
            for m in midis for dt in (-0.003, 0.003))
    return env(x / (len(midis) * 2), 0.6, 0.8)


def pluck(m, d=0.35):
    t = tt(d)
    f = note(m)
    return env((np.sin(2 * np.pi * f * t) + 0.4 * np.sin(4 * np.pi * f * t) * np.exp(-9 * t)) * np.exp(-9 * t), 0.003, 0.05)


def kick():
    t = tt(0.3)
    return np.sin(2 * np.pi * (48 * t + 90 * (1 - np.exp(-30 * t)) / 30)) * np.exp(-11 * t)


def snare():
    t = tt(0.22)
    return (noise(0.22) - lowpass(noise(0.22), 1200)) * np.exp(-20 * t) * 0.5


def hat():
    x = noise(0.06)
    return (x - lowpass(x, 7000)) * np.exp(-70 * tt(0.06)) * 0.5


def whoosh(d=0.45, up=True):
    x = noise(d)
    k = np.linspace(0, 1, len(x))
    lo, hi = lowpass(x, 600), lowpass(x, 4500)
    mix = lo * (1 - k) + hi * k if up else hi * (1 - k) + lo * k
    return mix * np.sin(np.pi * k) ** 2


def boom(d=1.6):
    t = tt(d)
    return (np.sin(2 * np.pi * np.cumsum(38 + 60 * np.exp(-8 * t)) / SR) * np.exp(-2.6 * t)
            + lowpass(noise(d), 180) * 2.5 * np.exp(-6 * t))


def chime(ms, gap=0.12, d=0.7):
    out = np.zeros(int((d + gap * len(ms)) * SR))
    for i, m in enumerate(ms):
        t = tt(d)
        x = (np.sin(2 * np.pi * note(m) * t) + 0.25 * np.sin(2 * np.pi * note(m) * 2.76 * t)) * np.exp(-6 * t)
        a = int(i * gap * SR)
        out[a:a + len(x)] += env(x, 0.002, 0.05)
    return out


def click():
    t = tt(0.05)
    return (np.sin(2 * np.pi * 2300 * t) + noise(0.05) * 0.5) * np.exp(-130 * t)


def stomp():
    t = tt(0.22)
    return lowpass(noise(0.22), 260) * 3 * np.exp(-22 * t) + np.sin(2 * np.pi * 70 * t) * np.exp(-25 * t) \
        + np.sin(2 * np.pi * 1450 * t) * np.exp(-70 * t) * 0.12


def pop():
    return env(sweep(0.09, 300, 900) * np.exp(-25 * tt(0.09)), 0.002, 0.02)


def scan(d=1.2):
    t = tt(d)
    return env(sweep(d, 500, 2600) * (np.sin(2 * np.pi * 24 * t) > 0) * 0.6, 0.02, 0.2)


def alarm(d=4.8):
    t = tt(d)
    f = np.where((t * 2.8) % 1 < 0.5, 880, 660)
    return env(np.tanh(3 * np.sin(2 * np.pi * np.cumsum(f) / SR)) * 0.5, 0.02, 0.3)


# ---------------------------------------------------------------- score
def score():
    chords = [(57, 60, 64, 71), (53, 57, 60, 64), (48, 55, 64, 71), (55, 59, 62, 69)]
    beat = 60 / 96
    bar = beat * 4
    t, i = 0.0, 0
    while t < DUR - 0.1:
        ch = chords[i % 4]
        dancing = 30.6 <= t < 42.0
        if not dancing:
            level = 0.5 if t < 6 else 0.34
            put(music, t, pad(ch, min(bar + 0.6, DUR - t)), level)
            if t >= 6 and not (103 < t < 111):
                put(music, t, env(np.sin(2 * np.pi * note(ch[0] - 12) * tt(bar)), 0.02, 0.3), 0.16)
                for k in range(8):
                    put(music, t + k * beat / 2, pluck(ch[(k * 3) % 4] + 12), 0.11, 0.5 * (-1) ** k)
                    if 11 <= t < 137:
                        put(music, t + k * beat / 2, hat(), 0.06, 0.3)
                if 11 <= t < 137:
                    for k in (0, 2):
                        put(music, t + k * beat, kick(), 0.3)
        t += bar
        i += 1
    # the dance track, locked to the robot's steps (128 bpm from 30.6)
    b = 60 / 128
    for k in range(int((42.5 - 30.6) / b)):
        at = 30.6 + k * b
        ch = chords[(k // 4) % 4]
        put(music, at, kick(), 0.85)
        put(music, at + b / 2, hat(), 0.28, 0.4)
        put(music, at + b / 2, env(np.tanh(2 * np.sin(2 * np.pi * note(ch[0] - 12) * tt(b * 0.45))), 0.005, 0.05), 0.2)
        if k % 2:
            put(music, at, snare(), 0.45)
        for j in range(4):
            put(music, at + j * b / 4, pluck(ch[(k + j) % 4] + 12 + (12 if j == 2 else 0), 0.2), 0.17, 0.6 * (-1) ** j)
    for k in range(int((135.3 - 130.6) / 0.5)):
        put(music, 130.6 + k * 0.5, kick(), 0.6)
        put(music, 130.85 + k * 0.5, hat(), 0.25, -0.4)


# ---------------------------------------------------------------- effects
def effects():
    for i, f in enumerate(frames):
        if f["cut"] and i:
            put(sfx, i / FPS - 0.2, whoosh(0.4, i % 2 == 0), 0.16, 0.6 * (-1) ** i)
    for m in cues["titles"]:
        if m["style"] in ("chapter", "hero", "end"):
            put(sfx, m["t"] - 0.45, whoosh(0.55), 0.3)
            put(sfx, m["t"], boom(), 0.5 if m["style"] != "chapter" else 0.3)
        elif m["style"] == "mode":
            put(sfx, m["t"], click(), 0.5)
            put(sfx, m["t"], chime([84 + int(m["t"] * 10) % 7], d=0.4), 0.12)
    # footsteps: an ankle coming down to the floor
    names = meta["g1_bodies"]
    for side, pan in (("left_ankle_roll_link", -0.2), ("right_ankle_roll_link", 0.2)):
        j = names.index(side)
        z = np.array([f["g1"][j][2] for f in frames])
        floor = z.min()
        for i in range(1, len(z)):
            if z[i] < floor + 0.008 <= z[i - 1]:
                put(sfx, i / FPS, stomp(), 0.42, pan)
    # the lamp's motors: louder the faster the head moves
    head = np.array([f["lamp"][5][:3] for f in frames])
    quat = np.array([f["lamp"][5][3:] for f in frames])
    speed = np.r_[0, np.linalg.norm(np.diff(head, axis=0), axis=1) + 0.04 * np.linalg.norm(np.diff(quat, axis=0), axis=1)]
    amp = np.interp(np.arange(N) / SR, np.arange(len(frames)) / FPS, np.clip((speed - 0.0015) * 90, 0, 1))
    t = np.arange(N) / SR
    pitch = 260 + 420 * amp
    phase = 2 * np.pi * np.cumsum(pitch) / SR
    motor = (np.sin(phase) + 0.4 * np.sin(2.02 * phase) + 0.2 * np.sin(3 * phase)) * amp * (1 + 0.3 * np.sin(2 * np.pi * 47 * t))
    put(sfx, 0, motor, 0.045)
    put(sfx, 1.5, chime([72, 79, 84], 0.09, 1.2), 0.25)
    put(sfx, 3.0, click(), 0.8)
    put(sfx, 3.0, sweep(1.2, 200, 1400) * np.linspace(0, 1, int(1.2 * SR)) ** 2 * np.linspace(1, 0, int(1.2 * SR)) ** 0.3, 0.12)
    put(sfx, 10.4, scan(1.6), 0.16)
    put(sfx, 12.0, chime([76, 83, 88]), 0.25)
    put(sfx, 28.9, sweep(1.7, 120, 2400) * np.linspace(0, 1, int(1.7 * SR)) ** 3, 0.22)
    put(sfx, 30.6, boom(2.0), 0.7)
    put(sfx, 42.4, whoosh(0.8, False), 0.4)
    put(sfx, 53.2, chime([79, 86], 0.1), 0.22)
    put(sfx, 62.6, chime([91, 96], 0.14), 0.28)
    put(sfx, 68.4, pop(), 0.6)
    put(sfx, 78.3, chime([72, 76, 79, 84], 0.09), 0.3)
    put(sfx, 87.2, chime([72, 76, 79, 84], 0.09), 0.2)
    put(sfx, 96.4, chime([81, 88, 81, 88], 0.16), 0.3)
    put(sfx, 105.5, alarm(5.0), 0.13)
    put(sfx, 105.5, boom(), 0.6)
    put(sfx, 112.3, chime([76, 72], 0.45, 1.3), 0.5)
    put(sfx, 117.9, click(), 0.9)
    put(sfx, 117.9, boom(0.9), 0.25)
    for t0 in (122.0, 123.1):
        put(sfx, t0, chime([88, 93], 0.08, 0.4), 0.2)
    put(sfx, 135.4, chime([79, 84, 91], 0.07), 0.3)
    put(sfx, 140.6, chime([79, 74, 72], 0.2, 1.0), 0.2)
    put(sfx, 143.8, sweep(1.4, 900, 90) * np.linspace(1, 0, int(1.4 * SR)), 0.2)
    put(sfx, 144.4, boom(3.0), 0.7)
    put(sfx, 144.5, chime([60, 67, 72, 76, 84], 0.11, 2.5), 0.3)
    for t0, *_ in BURSTS:
        put(sfx, t0, pop(), 0.35)


# the comic sound words drawn by post.py: (time, word, where, colour)
BURSTS = [(3.0, "CLICK!", "lamp", "yellow"), (10.6, "SCAN!", "robot", "cyan"), (30.6, "BOOM!", "lamp", "pink"),
          (34.6, "WOW!", "robot", "yellow"), (38.0, "DROP!", "lamp", "cyan"), (53.2, "HI!", "lamp", "yellow"),
          (62.7, "PING!", "keys", "cyan"), (78.3, "YES!", "robot", "pink"), (96.4, "DING!", "lamp", "yellow"),
          (105.6, "BEEP! BEEP!", "lamp", "red"), (112.4, "DING-DONG!", "door", "yellow"), (117.9, "FWOOM!", "floor", "pink"),
          (122.0, "PING!", "lamp", "cyan"), (130.6, "PARTY!", "lamp", "pink"), (135.4, "BRAVO!", "robot", "yellow"),
          (140.8, "BYE!", "robot", "cyan")]


# ---------------------------------------------------------------- voices
def voices():
    for s in cues["speech"]:
        with wave.open(str(OUT / "audio" / s["file"])) as w:
            sr = w.getframerate()
            x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float) / 32768
        x = np.interp(np.arange(int(len(x) * SR / sr)) / SR, np.arange(len(x)) / sr, x)
        x = x / (np.abs(x).max() + 1e-6) * 0.85
        if s["who"] == "G1":
            t = np.arange(len(x)) / SR
            d = int(0.011 * SR)
            y = x * (0.8 + 0.2 * np.sin(2 * np.pi * 72 * t))
            y[d:] += 0.35 * x[:-d]
            put(voice, s["t"], y / 1.2, 0.9, 0.22)
        else:
            y = np.r_[x, np.zeros(int(0.3 * SR))]
            for delay, g in ((0.055, 0.14), (0.11, 0.07)):
                d = int(delay * SR)
                y[d:d + len(x)] += g * x
            put(voice, s["t"], y, 1.0, -0.12)


score()
effects()
voices()
# the music makes room for speech
level = np.convolve(np.abs(voice).max(1)[::480], np.ones(30) / 30, "same")
duck = 1 - 0.62 * np.clip(np.interp(np.arange(N), np.arange(len(level)) * 480, level) * 14, 0, 1)
mix = music * duck[:, None] * 0.62 + sfx * (0.55 + 0.45 * duck[:, None]) * 0.8 + voice * 1.05
mix = np.tanh(mix * 1.1)
mix *= np.minimum(1, (DUR - np.arange(N) / SR) / 1.2)[:, None]
mix /= max(1.0, np.abs(mix).max() / 0.97)
with wave.open(str(OUT / "soundtrack.wav"), "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((mix * 32767).astype(np.int16).tobytes())
print("soundtrack", len(mix) / SR, "s, peak", round(float(np.abs(mix).max()), 3), "rms", round(float(np.sqrt((mix ** 2).mean())), 3))
