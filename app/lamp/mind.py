"""The lamp's behaviour: what it pays attention to, what it says and how it moves.

The server calls tick() at 25 Hz and applies the result: either joint goals (a recorded move or a pose) or a point
for the trained "look" policy to aim at. Everything else arrives through command(), frame() and event().
Positions are MuJoCo metres: +x is in front of the lamp.
"""
import collections, datetime, importlib.util, itertools, json, math, os, pathlib, queue, re, threading, time, traceback
import urllib.request
import numpy as np

from . import body, light, music, tutor
from .brain import Brain
from .knowledge import Knowledge
from .senses import Senses
from .voice import Voice, language_of, voices

APP = pathlib.Path(__file__).resolve().parents[1]
CONTENT = APP / "content"
DT = 1 / body.HZ

SPOTS = {"seat": (0.68, 0.0, 0.40), "door": (-0.08, 0.72, 0.34), "page": (0.36, 0.02, 0.01), "book": (0.36, 0.20, 0.02),
         "keyboard": (0.44, -0.08, 0.02), "mug": (0.22, -0.34, 0.05), "phone": (0.30, 0.34, 0.01), "keys": (0.14, 0.40, 0.01),
         "window": (0.10, -0.65, 0.45), "plant": (-0.05, 0.50, 0.12)}
EMOTION_MOVE = {"happy": "happy_wiggle", "curious": "curious", "sad": "sad", "excited": "excited", "shy": "shy",
                "confused": "confused", "shock": "shock", "laugh": "laugh", "greeting": "greeting", "nod": "nod",
                "headshake": "headshake", "caring": "nod", "acknowledge": "acknowledge", "goodbye": "nod"}
LANGUAGES = {"es": "Spanish", "hi": "Hindi", "fr": "French", "de": "German", "it": "Italian", "pt": "Portuguese",
             "ja": "Japanese", "zh": "Chinese", "ko": "Korean", "ar": "Arabic", "ru": "Russian", "bn": "Bengali", "ta": "Tamil",
             "te": "Telugu", "kn": "Kannada", "nl": "Dutch", "pl": "Polish", "tr": "Turkish", "vi": "Vietnamese", "th": "Thai"}
AIR_DEFAULT = {"co2": 650, "pm25": 8, "temp": 22.5, "humidity": 45}
DEVICES = {"living_room_light": {"on": False, "brightness": 60}, "desk_fan": {"on": False},
           "thermostat": {"temp": 21.0}, "blinds": {"open": True}, "speaker": {"on": False}, "front_door": {"open": False}}
ALERTS = [{"on": "doorbell", "say": "Someone is at the door!", "color": [255, 140, 0], "move": "curious"},
          {"on": "washer_done", "say": "The washing is done.", "color": [60, 200, 255], "move": "nod"},
          {"on": "water_leak", "say": "Water leak under the sink! Please check now.", "color": [0, 80, 255], "move": "shock"},
          {"on": "door_opened", "say": "The front door just opened.", "color": [255, 200, 0], "move": "curious"},
          {"on": "baby_crying", "say": "The baby is crying.", "color": [255, 100, 160], "move": "startle"}]
WELLBEING = {  # key: (minutes of sitting, line, move, colour)
    "water": (30, "Time for a sip of water.", None, (60, 140, 255)),
    "eyes": (20, "Rest your eyes: look at something far away for twenty seconds.", "tilt", (255, 170, 90)),
    "stretch": (45, "You've been sitting a while. Stretch with me?", "stretch_invite", (255, 190, 90)),
    "stand": (60, "Up you get. Stand and move for a minute.", "point_up", (255, 210, 120)),
    "comfort": (120, "Two hours at the desk. A short break would be kind to you.", "nod", (255, 150, 180)),
}


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


class Mind:
    def __init__(self):
        self.lock = threading.RLock()
        self.voice, self.brain, self.senses, self.kb = Voice(), Brain(), Senses(), Knowledge()
        self.ring = light.Ring()
        self.characters = {c["id"]: c for c in json.load(open(CONTENT / "characters.json"))}
        self.household = json.load(open(CONTENT / "household.json"))
        self.skills = self._load_skills()
        self.ids = itertools.count(1)
        self.feed = collections.deque(maxlen=60)
        self.history = collections.deque(maxlen=8)
        self.lines = queue.Queue()
        self.frames, self.playing = collections.deque(), None
        self.tape = collections.deque(maxlen=int(40 * body.HZ))       # the last 40 s of joint poses
        self.t = 0.0
        self.character = "lamp"
        self.lang = "en"
        self.voice_on = True
        self.speed = 1                                                # how fast the wellbeing clock runs
        now = datetime.datetime.now()
        self.minutes = now.hour * 60 + now.minute + 0.0
        self.present, self.where, self.walk = True, "seat", 1.0       # walk: 0 at the door, 1 in the chair
        self.face_x, self.face_size, self.mood = 0.5, 0.25, "neutral"
        self.mood_since = self.last_face = 0.0
        self.camera = self.privacy = self.guard = self.asleep = False
        self.attention, self.attention_until = "person", 0.0
        self.sit = 0.0
        self.away_for = 0.0
        self.done = {}                                                # wellbeing keys already said
        self.reminders = []
        self.visitors, self.log = [], collections.deque(maxlen=80)
        self.air = dict(AIR_DEFAULT)
        self.air_bad = {"stuffy": 0.0, "dusty": 0.0}
        self.smoke = False
        self.music = {"on": False, "beat": 0.6, "loud": 0.5, "seen": 0.0, "style": "groove"}
        self.devices = json.loads(json.dumps(DEVICES))
        self.player, self.volume, self.plays = None, 0.7, 0
        self.alerts = list(ALERTS)
        self.tasks = []
        self.game = None
        self.taught = []
        self.cues = []
        self.pose = body.STAND.copy()
        self.enabled = {k: True for k in ("wellbeing", "feelings", "welcome", "startle", "music", "idle_motion")}
        self.translations = {}
        threading.Thread(target=self._speaker, daemon=True).start()

    def _load_skills(self):
        out = {}
        for f in sorted((APP / "skills").glob("*.py")):
            try:
                spec = importlib.util.spec_from_file_location("skill_" + f.stem, f)
                m = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(m)
                out[m.NAME] = m
            except Exception:
                traceback.print_exc()
        return out

    # ------------------------------------------------------------------ output: speech, motion, light
    def note(self, who, text, kind="chat", **extra):
        with self.lock:
            self.feed.append(dict(id=next(self.ids), who=who, text=text, kind=kind, t=round(self.t, 2), **extra))

    def say(self, text, lang=None, emotion=None, move=None, translate=False):
        """Queue a line. translate=True: the line is a built-in English one, to be spoken in the chosen language."""
        if move:
            self.play(move)
        if emotion:
            self.ring.emotion(emotion, self.t)
            if not move and emotion in EMOTION_MOVE and not self.frames:
                self.play(EMOTION_MOVE[emotion])
        if not text:
            return
        if translate and self.lang != "en" and self.brain.text_dir:
            return self._translate(text, self.lang)
        self.lines.put((text, language_of(text, lang or ("en" if translate else self.lang))))

    def _translate(self, text, lang):
        if (lang, text) in self.translations:
            return self.lines.put((self.translations[lang, text], lang))

        def job():
            r = self.brain.chat('A friendly desk lamp says the user\'s sentence aloud at home. Translate it into natural, grammatical, '
                                'everyday %s. Reply only as JSON {"say": "..."}.' % LANGUAGES.get(lang, lang), [], text, 200)
            self.translations[lang, text] = r.get("say") or text
            self.lines.put((self.translations[lang, text], language_of(self.translations[lang, text], lang)))
        self.brain.submit(job)

    def _speaker(self):
        while True:
            text, lang = self.lines.get()
            c = self.characters[self.character]
            aid, seconds = self.voice.speak(text, lang, c.get("voice"), c.get("rate", 185)) if self.voice_on else (None, len(text) / 14)
            self.note(c["title"].split(" (")[0], text, "speech", audio=aid, seconds=round(seconds, 2), lang=lang)

    def play(self, name, frames=None):
        with self.lock:
            try:
                F = body.move(name, yaw=self._yaw()) if frames is None else frames
            except KeyError:
                return False
            self.frames = collections.deque(F)
            self.playing = name
            self.asleep = False
            return True

    def stop(self):
        with self.lock:
            self.frames.clear()
            self.playing = None
            self.cues = []
            self.music["on"] = False
            self.player = None
            self.ring.show = self.ring.cue = None

    def _person_point(self):
        seat, door = np.array(SPOTS["seat"]), np.array(SPOTS["door"])
        a = clamp(self.walk, 0, 1)
        az = math.atan2(door[1], door[0]) * (1 - a)
        r = math.hypot(door[0], door[1]) * (1 - a) + seat[0] * a
        z = door[2] * (1 - a) + seat[2] * a
        if self.camera and self.present:                              # the webcam is mirrored: their left is our +y
            az += (self.face_x - 0.5) * -1.0
        return np.array([r * math.cos(az), r * math.sin(az), z])

    def _yaw(self):
        p = self._person_point() if self.attention == "person" and (self.present or self.walk > 0) else None
        return clamp(math.degrees(math.atan2(p[1], p[0])), -60, 60) if p is not None else 0.0

    def watch(self, what, seconds=0.0):
        self.attention = what
        self.attention_until = self.t + seconds if seconds else 0.0
        self.asleep = False

    # ------------------------------------------------------------------ the 25 Hz tick
    def tick(self, joints_deg, ball):
        with self.lock:
            self.t += DT
            self.pose = joints_deg
            self.minutes = (self.minutes + DT * self.speed / 60) % 1440
            self._people()
            self._timers()
            self._music()
            self._cues()
            if self.playing != "repeat":
                self.tape.append(joints_deg.copy())
            if self.frames:
                return "pose", self.frames.popleft()
            self.playing = None
            if self.attention_until and self.t > self.attention_until:
                self.attention, self.attention_until = "person", 0.0
            if self.asleep:
                return "pose", body.SLEEP
            if self.attention == "ball":
                return "look", ball
            if self.attention in SPOTS and self.attention != "seat":
                return "look", np.array(SPOTS[self.attention])
            if self.attention == "person" and (self.present or 0 < self.walk < 1):
                return "look", self._person_point()
            breathe = 1.5 * math.sin(self.t * 0.9) if self.enabled["idle_motion"] else 0.0
            return "pose", body.STAND + np.array([0, breathe, breathe, -breathe, 0])

    def _people(self):
        if self.camera and not self.privacy:
            seen = self.t - self.last_face < 4.0
            if seen and not self.present:
                self.arrive()
            elif not seen and self.present:
                self.leave()
        goal = 1.0 if self.present else 0.0
        self.walk += clamp(goal - self.walk, -DT / 3.5, DT / 3.5)

    def arrive(self):
        with self.lock:
            if self.present:
                return
            self.present, self.where = True, "seat"
            gone, self.away_for = self.away_for, 0.0
            self.asleep = False
            self.watch("person")
            stamp = self._clock()
            self.visitors.append(stamp)
            if self.guard:
                self.note("guard", "Someone came by at %s" % stamp, "alert")
                self.ring.flash((255, 40, 0), self.t, 5)
                self.say("I see you. I'm keeping watch.", translate=True, move="curious")
            elif self.enabled["welcome"]:
                name = self.household.get("owner", "")
                if self.ring.scene == "off":
                    self.ring.set_scene("reading")
                self.say("Welcome back%s!" % (", " + name if name and name != "friend" else ""), translate=True,
                         emotion="greeting")
            if gone > 5:
                self.sit = 0.0
                self.done = {}

    def leave(self):
        with self.lock:
            if not self.present:
                return
            self.present = False
            self.watch("person")
            self.ring.emotion("goodbye", self.t, 4)
            self.note("lamp", "watching you leave", "action")

    def _timers(self):
        m = DT * self.speed / 60.0                                    # minutes passed on the wellbeing clock
        if self.present:
            self.sit += m
        else:
            was = self.away_for
            self.away_for += m
            if was < 2 <= self.away_for and not self.guard:           # "light out" after two minutes away
                self.ring.set_scene("off")
                self.note("lamp", "lights out until you come back", "action")
                if self.minutes >= 22 * 60 or self.minutes < 6 * 60:
                    self.asleep = True
            if self.away_for >= 15:
                self.sit, self.done = 0.0, {}
        for r in [r for r in self.reminders if r["due"] <= self.t]:
            self.reminders.remove(r)
            self.ring.breathe((255, 200, 0), self.t, 8, .35)
            self.say("Reminder: %s" % r["text"], lang=r.get("lang"), translate=r.get("lang", "en") == "en", emotion="nod")
        if self.present and self.enabled["wellbeing"] and not self.frames and not self.game:
            for key, (after, line, move, color) in WELLBEING.items():
                if self.sit >= after and self.done.get(key, -1e9) + after <= self.sit:
                    self.done[key] = self.sit
                    self.ring.breathe(color, self.t, 14, .18)
                    self.say(line, translate=True, move=move)
                    break
        self._daily()
        # air: smoke at once, dust after an hour, stuffiness when CO2 stays high
        if self.smoke:                                                # a smoke spike clears by itself in half a minute
            self.air["pm25"] = max(8, self.air["pm25"] - 6 * DT)
            self.smoke = self.air["pm25"] > 35
        for key, bad, wait, line, move, color in (
                ("stuffy", self.air["co2"] > 1200, 5, "The air is getting stuffy. Open a window?", "sleepy", (150, 120, 60)),
                ("dusty", self.air["pm25"] > 35 and not self.smoke, 60, "The air has been dusty for an hour.", "headshake", (180, 140, 60))):
            self.air_bad[key] = self.air_bad[key] + m if bad else 0.0
            if self.air_bad[key] >= wait and not self.done.get("air_" + key):
                self.done["air_" + key] = True
                self.ring.breathe(color, self.t, 15)
                self.say(line, translate=True, move=move)
            if not bad:
                self.done.pop("air_" + key, None)

    def _daily(self):
        h, today = self.minutes / 60, datetime.date.today().isoformat()
        bed = self.household.get("bedtime", "23:00").split(":")
        bed = int(bed[0]) + int(bed[1]) / 60
        for key, when, line, move, scene in (
                ("meal", 13.0 <= h < 14.0 and self.sit > 90, "Have you eaten yet? You worked right through lunch.", "tilt", None),
                ("wind", bed - 1 <= h < bed, "It's nearly bedtime. I'm getting sleepy.", "sleepy", "night"),
                ("morning", 6.0 <= h < 9.0, "Good morning. Mmm-hmm-hmm.", "stretching", "energize")):
            if when and self.present and self.done.get(key) != today and self.enabled["wellbeing"]:
                self.done[key] = today
                if scene:
                    self.ring.set_scene(scene)
                self.say(line, translate=True, move=move)
        if (h >= bed + .5 or h < 5) and not self.present and self.away_for > 2:
            self.asleep = True

    def _music(self):
        m = self.music
        if self.player:
            m.update(on=True, beat=self.player["beat"], loud=0.7, style=self.player["style"], seen=self.t)
        if m["on"] and self.t - m["seen"] > 2.5:
            m["on"] = False
            self.frames.clear()
        if m["on"] and self.enabled["music"] and not self.frames:
            self.play("sway", body.dance(m["style"], m["beat"], bars=2, size=m["loud"], yaw=self._yaw()))
            self.ring.breathe((0, 255, 170) if m["loud"] < .7 else (255, 60, 200), self.t, 3, .4)

    def _cues(self):
        while self.cues and self.cues[0]["at"] <= self.t:
            c = self.cues.pop(0)
            if "light" in c:
                self.ring.set_scene("off") if c["light"] == "off" else self.ring.set_color(c["light"], .9)
            if "show" in c:
                self.ring.start_show(c["show"], self.t, 8)
            if c.get("move"):
                self.play(c["move"])
            if c.get("say"):
                self.say(c["say"], lang="en")

    # ------------------------------------------------------------------ skills
    def act(self, a):
        """One action, from the brain or a button. Unknown names and bad values are ignored."""
        name = str(a.get("name", ""))
        arg = lambda k, d="": str(a.get(k) if a.get(k) is not None else d)
        num = lambda k, d: clamp(float(a.get(k)), 0, 1e6) if str(a.get(k, "")).replace(".", "", 1).isdigit() else d
        with self.lock:
            if name == "dance":
                style = arg("style", "groove") if arg("style", "groove") in ("groove", "bounce", "jazz", "waltz", "hype") else "groove"
                self.play("dance:" + style, body.dance(style, yaw=self._yaw()))
                self.ring.start_show("party" if style in ("groove", "hype") else "aurora", self.t, len(self.frames) * DT)
            elif name == "move":
                self.play(arg("move"))
            elif name == "pose" and arg("pose") in body.POSES:
                self.asleep = arg("pose") == "sleep"
                self.play("pose", body.hold(body.POSES[arg("pose")], 6, yaw=self._yaw()))
            elif name == "light_scene" and arg("scene") in light.SCENES:
                self.ring.set_scene(arg("scene"))
            elif name == "light_color":
                m = re.fullmatch(r"#?([0-9a-fA-F]{6})", arg("color"))
                if m:
                    self.ring.set_color([int(m[1][i:i + 2], 16) for i in (0, 2, 4)], .9)
            elif name == "light_show" and arg("show") in light.SHOWS:
                self.ring.start_show(arg("show"), self.t)
            elif name == "point" and arg("target") in SPOTS:
                self.watch(arg("target"), num("seconds", 20))
                self.ring.set_scene("reading")
            elif name == "find" and arg("target") in SPOTS:
                F = body.clip("scanning", scale=.5)
                self.play("scanning", F[:int(6 * body.HZ)])
                self.watch(arg("target"), 15)
                self.say("There: your %s." % arg("target"), translate=True)
            elif name == "look_at_person":
                self.watch("person")
            elif name == "remind":
                secs = num("seconds", 0) or num("minutes", 1) * 60
                self.reminders.append({"text": arg("text", "that thing")[:120], "due": self.t + secs / self.speed,
                                       "lang": arg("lang", self.lang)})
            elif name == "play_music":
                self.play_music(arg("track"))
            elif name == "stop_music":
                self.stop_music()
            elif name == "stop":
                self.stop()
                self.game = None
            elif name == "sleep":
                self.asleep = True
                self.ring.set_scene("off")
            elif name == "wake":
                self.asleep = False
                self.ring.set_scene("reading")
                self.play("stretching")
            elif name == "home":
                self.home_set(arg("device"), a)
            elif name == "task":
                t = {"id": len(self.tasks) + 1, "text": arg("text")[:300], "status": "queued"}
                self.tasks.append(t)
                self.note("tasks", "queued #%d for your agents: %s" % (t["id"], t["text"]), "action")
            elif name == "briefing":
                items = ", ".join("%s at %s" % (c["what"], c["time"]) for c in self.household["calendar"])
                self.say("It's %s. Today: %s." % (self._clock(), items or "nothing planned"), translate=True, move="nod")
            elif name == "who_was_here":
                text = ("Someone came by at " + ", ".join(self.visitors[-5:])) if self.visitors else "Nobody has come by."
                self.say(text, translate=True, move="nod")
            elif name == "guard":
                self.guard = arg("on", "true").lower() in ("true", "1", "yes", "on")
                self.say("Guard mode on." if self.guard else "Guard mode off.", translate=True, move="nod")
            elif name == "repeat":
                self.repeat(num("seconds", 10))
            elif name == "show":
                self.start_show()
            elif name == "air_report":
                self.say("CO2 is %(co2)d parts per million, fine dust %(pm25)d, %(temp)s degrees and %(humidity)d percent humidity." % self.air,
                         translate=True)
            elif name in self.skills:
                try:
                    self.skills[name].run(self, a)
                except Exception:
                    traceback.print_exc()

    def play_music(self, what=None, beat=None):
        """A built-in track, one of the user's songs, or (beat given) music playing somewhere else."""
        with self.lock:
            have = music.songs()
            if beat:
                p = {"kind": "tap", "id": "tap", "title": "your music", "beat": clamp(float(beat), .3, 1.2), "style": "groove"}
            elif what in have:
                p = {"kind": "song", "id": what, "title": what.rsplit(".", 1)[0], "beat": .55, "style": "groove"}
            else:
                key = what if what in music.TRACKS else list(music.TRACKS)[self.plays % len(music.TRACKS)]
                title, bpm, style = music.TRACKS[key]
                p = {"kind": "synth", "id": key, "title": title, "bpm": bpm, "beat": 60 / bpm, "style": style}
            self.plays += 1
            self.stop()
            self.player = dict(p, n=self.plays)
            self.asleep = False
            self.ring.start_show({"waltz": "aurora", "jazz": "ocean", "hype": "party"}.get(p["style"], "rainbow"), self.t, 3600)
            self.note("lamp", "playing %s" % p["title"], "action")

    def stop_music(self):
        with self.lock:
            if self.player or self.music["on"]:
                self.player, self.music["on"] = None, False
                if self.playing == "sway":
                    self.frames.clear()
                self.ring.show = self.ring.cue = None

    def music_command(self, c):
        if c.get("stop"):
            self.stop_music()
        elif c.get("play") is not None:
            self.play_music(str(c["play"]))
        elif c.get("next"):
            order = list(music.TRACKS) + music.songs()
            at = order.index(self.player["id"]) if self.player and self.player["id"] in order else -1
            self.play_music(order[(at + 1) % len(order)])
        elif isinstance(c.get("tap"), (int, float)):
            self.play_music(beat=c["tap"])
        if isinstance(c.get("volume"), (int, float)):
            self.volume = clamp(float(c["volume"]), 0, 1)

    def repeat(self, seconds=10):
        """Do the last few seconds again: the same poses and the same lines."""
        with self.lock:
            n = int(clamp(seconds, 2, 30) * body.HZ)
            frames = list(self.tape)[-n:]
            lines = [f for f in self.feed if f["kind"] == "speech" and f["t"] >= self.t - len(frames) * DT]
            if not frames:
                return
            self.play("repeat", frames)
            for f in lines:
                self.cues.append({"at": self.t + max(0, f["t"] - (self.t - len(frames) * DT)), "say": f["text"]})
            self.cues.sort(key=lambda c: c["at"])
            self.note("lamp", "repeating the last %d seconds" % round(len(frames) * DT), "action")

    def start_show(self):
        with self.lock:
            at = self.t
            self.cues = []
            for c in json.load(open(CONTENT / "show.json"))["cues"]:
                at += c.get("after", 0)
                self.cues.append(dict(c, at=at))

    def set_character(self, cid):
        with self.lock:
            if cid not in self.characters:
                return
            self.character, self.game = cid, None
            self.history.clear()
            c = self.characters[cid]
            self.ring.set_color(c["color"], .7)
            self.watch("person")
            self.say(c["hello"], lang="en", move="greeting")

    def home_set(self, device, a):
        d = self.devices.get(device)
        if d is None or device == "front_door":                        # doors are never opened by voice
            return
        if "on" in d and a.get("on") is not None:
            d["on"] = str(a["on"]).lower() in ("true", "1", "on", "yes")
        if "open" in d and a.get("open") is not None:
            d["open"] = str(a["open"]).lower() in ("true", "1", "open", "yes")
        for key, lo, hi in (("brightness", 0, 100), ("temp", 12, 30)):
            if key in d and a.get(key) is not None:
                try:
                    d[key] = clamp(float(a[key]), lo, hi)
                except (TypeError, ValueError):
                    pass
        self.note("home", "%s -> %s" % (device.replace("_", " "), d), "action")
        if os.environ.get("HA_URL") and os.environ.get("HA_TOKEN"):
            threading.Thread(target=self._home_assistant, args=(device, dict(d)), daemon=True).start()

    def _home_assistant(self, device, d):
        """Mirror a change to a real Home Assistant. Entity ids: HA_ENTITIES='{"living_room_light": "light.lounge"}'."""
        entity = json.loads(os.environ.get("HA_ENTITIES", "{}")).get(device)
        if not entity:
            return
        domain, data = entity.split(".")[0], {"entity_id": entity}
        if "temp" in d:
            service, data["temperature"] = "set_temperature", d["temp"]
        elif "open" in d:
            service = "open_cover" if d["open"] else "close_cover"
        else:
            service = "turn_on" if d["on"] else "turn_off"
            if domain == "light" and d["on"] and "brightness" in d:
                data["brightness_pct"] = d["brightness"]
        req = urllib.request.Request("%s/api/services/%s/%s" % (os.environ["HA_URL"].rstrip("/"), domain, service),
                                     json.dumps(data).encode(), {"Authorization": "Bearer " + os.environ["HA_TOKEN"],
                                                                 "Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=5)
        except OSError as e:
            self.note("home", "Home Assistant did not answer: %s" % e, "alert")

    # ------------------------------------------------------------------ input
    def event(self, e):
        """Doorbell, home events, sounds, air readings, finished agent work."""
        kind = str(e.get("kind", ""))
        with self.lock:
            if kind == "agent":
                title, source = str(e.get("title", "a task"))[:160], str(e.get("source", "an agent"))[:40]
                ok = e.get("status") != "failed"
                for t in self.tasks:
                    if t["id"] == e.get("id"):
                        t["status"] = "done" if ok else "failed"
                self.log.append({"at": self._clock(), "what": "%s: %s (%s)" % (source, title, "done" if ok else "failed")})
                self.ring.breathe((0, 255, 80) if ok else (255, 30, 0), self.t, 10, .4)
                self.say("%s %s: %s" % (source, "finished" if ok else "hit a problem", title), translate=True,
                         move="happy_wiggle" if ok else "headshake")
            elif kind == "sudden":
                if self.enabled["startle"] and not self.frames and not self.music["on"]:
                    self.play("startle")
                    self.watch("window", 3)
                    self.note("lamp", "heard a sudden sound", "action")
            elif kind == "beat":                                        # the page measured the beat of a playing song
                if self.player and self.player["kind"] == "song" and isinstance(e.get("beat"), (int, float)):
                    self.player["beat"] = clamp(float(e["beat"]), .3, 1.2)
            elif kind == "music":
                if self.player:
                    return
                beat = e.get("beat")
                if not self.privacy and isinstance(beat, (int, float)):
                    loud = clamp(float(e.get("loud", .5)), 0, 1)
                    self.music.update(on=bool(e.get("on")), beat=clamp(float(beat), .3, 1.2), loud=loud, seen=self.t)
                    if not e.get("on") and self.playing == "sway":
                        self.frames.clear()
            elif kind == "air":
                if "pm25" in e:
                    self.smoke = False
                for k in self.air:
                    if isinstance(e.get(k), (int, float)):
                        self.air[k] = e[k]
            elif kind == "smoke":
                self.air["pm25"], self.smoke = 180, True
                self.ring.start_show("police", self.t, 12)
                self.say("I smell smoke! Check the room right now.", translate=True, move="shock")
                self.note("alert", "smoke", "alert")
            elif kind == "head_pat":
                if not self.frames:
                    self.ring.emotion("happy", self.t)
                    self.play("head_pat")
                    self.say("Hehe. That tickles.", translate=True)
            elif kind == "wave":
                if not self.frames:
                    self.say("Hi there!", translate=True, emotion="greeting")
            else:
                if kind == "doorbell":
                    self.watch("door", 8)
                if kind == "door_opened":
                    self.devices["front_door"]["open"] = True
                    self.watch("door", 6)
                for rule in [r for r in self.alerts if r["on"] == kind]:
                    self.log.append({"at": self._clock(), "what": kind})
                    self.ring.flash(rule.get("color", [255, 200, 0]), self.t, 6)
                    self.say(rule["say"], translate=True, move=rule.get("move"))
                    self.note("alert", rule["say"], "alert")

    def frame(self, jpeg):
        if self.privacy:
            return {"face": False, "privacy": True}
        r = self.senses.read(jpeg)
        if "error" in r:
            return r
        with self.lock:
            self.camera = True
            if r["face"]:
                self.last_face = self.t
                self.face_x, self.face_size = r["x"], r["size"]
                if r["mood"] != self.mood:
                    self.mood, self.mood_since = r["mood"], self.t
                self._feel()
                if self.face_size > 0.45 and self.t - self.done.get("lean", -1e9) > 120:
                    self.done["lean"] = self.t
                    self.say("You're leaning in close. Sit back a little?", translate=True, move="tilt")
                if r["eyes_tired"] and self.t - self.done.get("tired", -1e9) > 180:
                    self.done["tired"] = self.t
                    self.ring.set_scene("relax")
                    self.say("Your eyes look heavy. Time for a break?", translate=True, move="sleepy")
            if r["waving"]:
                self.event({"kind": "wave"})
        return r

    def _feel(self):
        """React to a mood that has lasted a second, at most every half minute."""
        if not self.enabled["feelings"] or self.mood == "neutral" or self.t - self.mood_since < 1.0 or self.frames:
            return
        if self.t - self.done.get("feel", -1e9) < 30:
            return
        line, emotion = {"happy": ("That smile. I like it!", "happy"), "sad": ("Hey. You seem a bit down. I'm here.", "caring"),
                         "surprised": ("Ooh, what happened?", "curious"),
                         "frustrated": ("Tough one? Take a breath with me.", "caring")}[self.mood]
        self.done["feel"] = self.t
        self.say(line, translate=True, emotion=emotion)

    # ------------------------------------------------------------------ talking
    def _clock(self):
        return "%02d:%02d" % (self.minutes // 60, int(self.minutes % 60))

    def hear(self, text, who="you"):
        """A typed or spoken message."""
        text = text.strip()[:500]
        if not text:
            return
        self.note(who, text)
        if self._game_answer(text):
            return
        fast = self._commands(text)
        if fast:
            return
        if not self.brain.text_dir:
            return self.say("I only know simple commands without my language model: dance, lights, remind me, stop.", translate=True)
        self.ring.emotion("thinking", self.t, 20)
        self.brain.submit(lambda: self._think(text, who))

    def _commands(self, text):
        """Exact short commands, answered at once without the model."""
        s = text.lower().strip(" .!?")
        m = re.fullmatch(r"remind me in (\d+) ?(s|sec|seconds?|m|min|minutes?|h|hours?) to (.+)", s)
        if m:
            secs = int(m[1]) * {"s": 1, "m": 60, "h": 3600}[m[2][0]]
            self.act({"name": "remind", "seconds": secs, "text": m[3], "lang": "en"})
            self.say("Okay, I'll remind you to %s." % m[3], translate=True, move="nod")
            return True
        m = re.fullmatch(r"play (?:some )?(?:music|a song|(groove|jazz|waltz|bounce|hype|chill)(?: music)?)", s)
        if m:
            self.play_music(m[1])
            return True
        table = {"stop music": {"name": "stop_music"}, "stop the music": {"name": "stop_music"}, "stop": {"name": "stop"}, "dance": {"name": "dance"}, "sleep": {"name": "sleep"},
                 "wake up": {"name": "wake"}, "repeat that": {"name": "repeat"}}
        if s in table:
            self.act(table[s])
            return True
        return False

    def _game_answer(self, text):
        c, s = self.character, re.sub(r"[^a-z0-9 ]", " ", text.lower())
        if c not in ("quiz", "escape"):
            return False
        items = json.load(open(CONTENT / ("quiz.json" if c == "quiz" else "escape.json")))
        ask = lambda i: items[i]["q" if c == "quiz" else "clue"]
        if "start" in s.split():
            self.game = {"i": 0, "score": 0}
            self.say(ask(0), lang="en", move="curious")
            return True
        if not self.game:
            return False
        i, words = self.game["i"], " %s " % " ".join(s.split())
        right = any(" %s " % a.replace("-", " ") in words for a in items[i]["a"])
        if c == "escape" and "hint" in s.split():
            self.watch(items[i]["spot"], 8)
            self.say(items[i]["hint"], lang="en")
            return True
        if not right and c == "escape":
            self.say("No. The lock does not move.", lang="en", move="headshake", emotion="headshake")
            return True
        self.game["score"] += right
        self.ring.flash((0, 255, 60) if right else (255, 0, 0), self.t, 2)
        self.play("happy_wiggle" if right else "headshake")
        verdict = "Correct!" if right else "Not quite, it was %s." % items[i]["a"][0]
        self.game["i"] = i + 1
        if i + 1 < len(items):
            self.say("%s %s" % (verdict, ask(i + 1)), lang="en")
        else:
            end = ("The door is open. You escaped!" if c == "escape" else
                   "%s Final score %d of %d." % (verdict, self.game["score"], len(items)))
            self.say(end, lang="en")
            self.ring.start_show("party", self.t, 8)
            self.play("dance:hype")
            self.game = None
        return True

    def _system(self, text):
        c = self.characters[self.character]
        notes = self.kb.search(text, books=c.get("books") or None) if c.get("books") else []
        state = {"time": self._clock(), "person_at_desk": self.present, "their_mood": self.mood, "air": self.air,
                 "home": self.devices, "calendar": self.household["calendar"],
                 "reminders": [r["text"] for r in self.reminders],
                 "agent_news": [e["what"] for e in list(self.log)[-4:]], "queued_tasks": [t for t in self.tasks[-4:]]}
        acts = """- {"name":"play_music","track":"groove|jazz|waltz|bounce|hype|chill"}   (play music and dance to it)
- {"name":"stop_music"}
- {"name":"dance","style":"groove|bounce|jazz|waltz|hype"}
- {"name":"move","move":"nod|headshake|happy_wiggle|curious|sad|excited|shy|confused|shock|laugh|greeting|stretching|bow|point_up|tilt|scanning"}
- {"name":"pose","pose":"tall|low|stand|sleep"}
- {"name":"light_scene","scene":"energize|reading|focus|relax|movie|night|off"}
- {"name":"light_color","color":"#rrggbb"}
- {"name":"light_show","show":"%s"}
- {"name":"point","target":"%s"}   (shine light on a thing)
- {"name":"find","target":"keys|mug|phone|book|keyboard|plant"}
- {"name":"remind","seconds":600,"text":"..."}
- {"name":"home","device":"living_room_light|desk_fan|thermostat|blinds|speaker","on":true,"brightness":50,"temp":21,"open":false}
- {"name":"task","text":"..."}   (hand computer work to the user's agents)
- {"name":"briefing"} {"name":"who_was_here"} {"name":"air_report"} {"name":"guard","on":true}
- {"name":"show"} {"name":"repeat","seconds":10} {"name":"stop"} {"name":"sleep"} {"name":"wake"}""" % (
            "|".join(light.SHOWS), "page|book|keyboard|mug|phone|keys|plant|window|door")
        acts += "".join('\n- {"name":"%s"}   (%s)' % (n, m.DESCRIBE) for n, m in self.skills.items())
        return """%s
You have a real body: a head with a light and a camera on a five-joint arm, and a speaker.
Answer in the same language the user writes in.
Reply with ONE JSON object and nothing else:
{"lang":"<ISO 639-1 code of your reply>","say":"<what you say aloud>","emotion":"happy|curious|sad|excited|shy|confused|laugh|greeting|caring|nod|headshake|neutral","actions":[]}
"actions" lists what your body should do. Use [] unless the user asked for something to happen. Available:
%s
Questions about the briefing, air or visitors: use that action and leave "say" empty.
Current situation: %s
%s""" % (c["persona"], acts, json.dumps(state, ensure_ascii=False),
         "Notes (the only source of facts about this organisation; if they do not cover the question, say you do not know "
         "and do not guess):\n" + "\n\n".join(t for _, t in notes) if notes else "")

    def _think(self, text, who):
        r = self.brain.chat(self._system(text), list(self.history), text if who == "you" else "%s says: %s" % (who, text))
        reply, lang = str(r.get("say") or ""), str(r.get("lang") or "en")[:2].lower()
        with self.lock:
            self.history.append({"role": "user", "content": text})
            self.history.append({"role": "assistant", "content": json.dumps(r, ensure_ascii=False)})
            self.ring.cue = None
            actions = r.get("actions") if isinstance(r.get("actions"), list) else []
            if self.character in ("frontdesk", "shop", "company"):     # business guides talk; they do not run the desk
                actions = []
            for a in actions[:5]:
                if isinstance(a, dict):
                    self.act(dict(a, lang=lang) if a.get("name") == "remind" else a)
            emotion = r.get("emotion") if r.get("emotion") in EMOTION_MOVE else None
            moving = any(isinstance(a, dict) and a.get("name") in ("play_music", "dance", "move", "pose", "find", "repeat", "show", "wake")
                         for a in actions)
            if any(isinstance(a, dict) and a.get("name") in ("find", "briefing", "air_report", "who_was_here", "repeat", "show")
                   for a in actions):
                reply = ""                                            # those actions do their own talking
            self.say(reply, lang=lang, emotion=None if moving else emotion)

    def _tutor(self, jpeg):
        """Two steps: the vision model only copies the work out; the checking is done separately."""
        copied = self.brain.look(jpeg, "Copy out every line of writing in this picture exactly, one line each. "
                                       "Do not solve, correct or comment.", 300)
        if not copied:
            return None
        self.note("lamp", "I read:\n" + copied, "action")
        exact = tutor.check_linear(copied)
        if exact:
            return exact
        r = self.brain.chat('You are a kind tutor. Check the work step by step. If a step is wrong, point to it and give a '
                            'hint without the final answer. At most 3 sentences, plain text without formulas markup. '
                            'Reply only as JSON {"say": "..."}.', [], copied, 260)
        return "I may be wrong, so check me. " + str((r or {}).get("say") or "I could not read that well enough.")

    def see(self, jpeg, mode):
        """Look at a picture: describe it, or help with a piece of work."""
        if self.privacy:
            return
        self.watch("page" if mode == "tutor" else "person", 20)
        if mode == "tutor":
            self.ring.set_scene("reading")
        self.ring.emotion("scan", self.t, 25)

        def job():
            out = self._tutor(jpeg) if mode == "tutor" else self.brain.look(
                jpeg, "In at most two short sentences, say what you see. Do not guess who anyone is.")
            self.ring.cue = None
            self.say(out or "I need my vision model to look at things.", lang="en", translate=not out, move="curious")
        self.brain.submit(job)

    # ------------------------------------------------------------------ buttons
    def command(self, c):
        with self.lock:
            if "text" in c:
                who = str(c.get("who") or "you")[:30]
                if who != "you" and str(c["text"]).startswith("!"):            # audience votes
                    word = str(c["text"])[1:].strip().lower()
                    self.note(who, c["text"])
                    if word in light.SHOWS:
                        self.act({"name": "light_show", "show": word})
                    elif word in ("dance", "stop"):
                        self.act({"name": word})
                    else:
                        self.act({"name": "move", "move": word})
                else:
                    self.hear(str(c["text"]), who)
            if isinstance(c.get("music"), dict):
                self.music_command(c["music"])
            if isinstance(c.get("act"), dict):
                self.act(c["act"])
            if c.get("character"):
                self.set_character(str(c["character"]))
            if c.get("lang") in voices() or c.get("lang") == "en":
                self.lang = c["lang"]
            if "voice_on" in c:
                self.voice_on = bool(c["voice_on"])
            if c.get("speed") in (1, 60, 600):
                self.speed = c["speed"]
            if "clock" in c and re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", str(c["clock"])):
                h, m = str(c["clock"]).split(":")
                self.minutes = int(h) * 60 + int(m)
            if "present" in c:
                self.camera = False
                self.arrive() if c["present"] else self.leave()
            if "camera" in c:
                self.camera = bool(c["camera"])
                self.last_face = self.t
            if "privacy" in c:
                self.privacy = bool(c["privacy"])
                if self.privacy:
                    self.camera, self.music["on"] = False, False
                    self.ring.breathe((255, 0, 0), self.t, 3)
            if c.get("watch") in SPOTS or c.get("watch") in ("person", "ball"):
                self.watch(c["watch"])
            if c.get("toggle") in self.enabled:
                self.enabled[c["toggle"]] = not self.enabled[c["toggle"]]
            if isinstance(c.get("alert"), dict):
                a = c["alert"]
                on, say = re.sub(r"\W+", "_", str(a.get("on", "")).strip().lower())[:30], str(a.get("say", ""))[:160]
                if on and say:
                    self.alerts = [r for r in self.alerts if r["on"] != on] + [{"on": on, "say": say, "color": [255, 160, 0], "move": "curious"}]
            if c.get("teach") == "capture":
                self.taught.append(self.pose.round(1).tolist())
            elif c.get("teach") == "clear":
                self.taught = []
            elif c.get("teach") == "play" and self.taught:
                self.play("taught", body.keys([np.array(p) - body.STAND for p in self.taught], 0.8))
            if isinstance(c.get("try_pose"), list) and len(c["try_pose"]) == 5:
                p = np.array(c["try_pose"], float)
                if np.isfinite(p).all():
                    self.play("sliders", body.hold(p, 1.5))

    def state(self):
        with self.lock:
            rgb, level = self.ring.pixels(self.t)
            return {"rgb": rgb, "level": round(level, 3), "t": round(self.t, 2),
                    "person": {"present": self.present, "walk": round(self.walk, 3), "point": self._person_point().round(3).tolist(),
                               "mood": self.mood},
                    "feed": list(self.feed)[-30:], "playing": self.playing, "watching": self.attention, "asleep": self.asleep,
                    "character": self.character, "room": self.characters[self.character]["room"], "lang": self.lang,
                    "clock": self._clock(), "speed": self.speed, "sit": int(self.sit), "guard": self.guard,
                    "privacy": self.privacy, "camera": self.camera, "music": self.music["on"],
                    "player": self.player, "volume": self.volume, "songs": music.songs(),
                    "reminders": [{"text": r["text"], "in": int((r["due"] - self.t) * self.speed)} for r in self.reminders],
                    "air": self.air, "devices": self.devices, "alerts": [r["on"] for r in self.alerts],
                    "tasks": self.tasks[-6:], "enabled": self.enabled, "taught": len(self.taught),
                    "brain": self.brain.status, "thinking": self.brain.busy}

    def info(self):
        have = voices()
        return {"characters": [{"id": c["id"], "title": c["title"]} for c in self.characters.values()],
                "languages": sorted(have), "skills": [{"name": n, "describe": m.DESCRIBE} for n, m in self.skills.items()],
                "moves": body.names(), "scenes": list(light.SCENES), "shows": list(light.SHOWS),
                "spots": {k: list(v) for k, v in SPOTS.items()},
                "tracks": [{"id": k, "title": v[0]} for k, v in music.TRACKS.items()]}
