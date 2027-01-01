"""The 32-LED ring: the official emotion colours, light scenes and light shows.

Colours in presets.json are 0..3 per channel (the real ring is capped for glare); here they are scaled up for a screen.
"""
import colorsys, json, math, pathlib, random

ROOT = pathlib.Path(__file__).resolve().parents[2]
PRESETS = json.load(open(ROOT / "vendor/behaviour/presets.json"))
N = 32
EMOTION = {k: tuple(min(255, c * 85) for c in v.get("color", [1, 2, 3])) for k, v in PRESETS["emotion"].items()}
EFFECT = {"sad": ("breathing", .4), "happy": ("candle", .2), "curious": ("candle", .3), "thinking": ("pulse", .3),
          "excited": ("candle", .5), "shy": ("breathing", .3), "shock": ("flash", 1.0), "listening": ("breathing", .3),
          "laugh": ("candle", .2), "confused": ("candle", .2), "greeting": ("breathing", .3), "scan": ("chase", .3),
          "music_chill": ("breathing", .3), "music_strong": ("rainbow", 1.0), "idle": ("breathing", .2)}
# name -> (colour, how bright on screen 0..1); brightness order follows the official scene table
SCENES = {"energize": ((220, 235, 255), 1.0), "reading": ((255, 236, 200), .9), "focus": ((240, 244, 255), .8),
          "relax": ((255, 170, 90), .55), "movie": ((90, 70, 200), .3), "night": ((255, 90, 30), .15),
          "off": ((0, 0, 0), 0.0)}
SHOWS = ("party", "rainbow", "ocean", "fire", "aurora", "police", "heartbeat", "sunrise")


def hexc(c):
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, v))) for v in c)


class Ring:
    def __init__(self):
        self.base, self.level = (255, 236, 200), 0.35
        self.scene = None
        self.cue = None      # (effect, colour, speed, until)
        self.show = None     # (name, until)
        self.dim = 1.0

    def set_scene(self, name):
        self.scene = name
        self.base, self.level = SCENES[name]
        self.show = self.cue = None

    def set_color(self, rgb, level=None):
        self.scene, self.show, self.cue = None, None, None
        self.base = tuple(rgb)
        if level is not None:
            self.level = level

    def emotion(self, name, t, seconds=5.0):
        color = EMOTION.get(name)
        if color is None:
            return
        fx, speed = EFFECT.get(name, ("breathing", .4))
        self.cue = (fx, color, speed, t + seconds)

    def flash(self, rgb, t, seconds=4.0):
        self.cue = ("flash", tuple(rgb), 1.0, t + seconds)

    def breathe(self, rgb, t, seconds=12.0, speed=.2):
        self.cue = ("breathing", tuple(rgb), speed, t + seconds)

    def start_show(self, name, t, seconds=20.0):
        self.show = (name, t + seconds)
        self.cue = None

    def pixels(self, t, beat_phase=0.0):
        """(32 colours, overall level 0..1) at time t."""
        if self.show and t > self.show[1]:
            self.show = None
        if self.cue and t > self.cue[3]:
            self.cue = None
        level = self.level * self.dim
        if self.show:
            return [hexc(self._show(self.show[0], i, t)) for i in range(N)], max(.8, level)
        if not self.cue:
            return [hexc(self.base)] * N, level
        fx, color, speed, _ = self.cue
        level = max(level, .55)
        if fx == "rainbow":
            return [hexc([v * 255 for v in colorsys.hsv_to_rgb((i / N + t * .25) % 1, 1, 1)]) for i in range(N)], level
        out = []
        for i in range(N):
            k = 1.0
            if fx == "breathing":
                k = .25 + .75 * (0.5 - 0.5 * math.cos(t * speed * 9))
            elif fx == "pulse":
                k = .3 + .7 * abs(math.sin(t * speed * 8))
            elif fx == "candle":
                k = .6 + .4 * math.sin(t * 11 * speed * 3 + i * 1.7) * math.sin(t * 7 + i * .9)
            elif fx == "chase":
                k = max(.08, 1 - ((i - t * 28) % N) / 10)
            elif fx == "flash":
                k = 1.0 if int(t * 4) % 2 == 0 else .1
            out.append(hexc([c * k for c in color]))
        return out, level

    def _show(self, name, i, t):
        hsv = lambda h, s=1, v=1: [x * 255 for x in colorsys.hsv_to_rgb(h % 1, s, max(0, min(1, v)))]
        if name == "party":
            r = random.Random(int(t * 4) * 37 + i // 4)
            return hsv(r.random())
        if name == "rainbow":
            return hsv(i / N + t * .2)
        if name == "ocean":
            return hsv(.55 + .08 * math.sin(t + i * .4), .9, .6 + .4 * math.sin(t * 1.3 + i * .6))
        if name == "fire":
            r = random.Random(int(t * 12) * 41 + i)
            return hsv(.02 + .09 * r.random(), 1, .55 + .45 * r.random())
        if name == "aurora":
            return hsv(.38 + .25 * math.sin(t * .4 + i * .2), .8, .4 + .6 * abs(math.sin(t * .7 + i * .35)))
        if name == "police":
            half = i < N // 2
            return ([255, 0, 0] if half else [0, 0, 255]) if (int(t * 3) % 2 == 0) == half else [10, 10, 10]
        if name == "heartbeat":
            p = t % 1.2
            k = max(math.exp(-((p - .1) / .07) ** 2), .7 * math.exp(-((p - .38) / .07) ** 2))
            return hsv(.97, .9, .1 + .9 * k)
        if name == "sunrise":
            k = min(1.0, (t % 20) / 16)
            return hsv(.01 + .12 * k, 1 - .7 * k, .15 + .85 * k)
        return self.base
