"""The film's timeline: drives the real lamp behaviour (app/lamp) and physics, animates the Unitree G1 and the camera,
and writes one record per frame for Unreal, plus the dialogue and cues for the soundtrack and graphics.

    ../.venv/bin/python choreo.py
"""
import json, math, pathlib, sys
import numpy as np
import mujoco

FILM = pathlib.Path(__file__).resolve().parent
ROOT = FILM.parent
sys.path[:0] = [str(ROOT / "sim"), str(ROOT / "app"), str(FILM)]
import server                    # noqa: E402
from lamp import mind as M       # noqa: E402
import g1 as G                   # noqa: E402

OUT = FILM / "out"
FPS, SECONDS = 25, 150
N = FPS * SECONDS
MOUNT, MOUNT_YAW = np.array([0.55, 2.35, 0.75]), math.radians(-70)
HOME, DOOR = (1.70, 1.62), (3.15, 0.25)
FACE_LAMP = math.atan2(MOUNT[1] - HOME[1], MOUNT[0] - HOME[0])
Rm = np.array([[math.cos(MOUNT_YAW), -math.sin(MOUNT_YAW), 0], [math.sin(MOUNT_YAW), math.cos(MOUNT_YAW), 0], [0, 0, 1]])
LAMP_LINKS = ["base", "swivel", "lower_arm", "upper_arm", "neck", "head"]


def to_room(p):
    return MOUNT + Rm @ np.asarray(p, float)


def to_lamp(p, reach=0.62):
    """A point in the room as something the look policy can aim at: same direction, within its trained range."""
    q = Rm.T @ (np.asarray(p, float) - MOUNT)
    o = np.array([0.0, 0.0, 0.25])
    v = q - o
    d = np.linalg.norm(v)
    if d > reach:
        q = o + v / d * reach
    q[2] = min(0.55, max(0.02, q[2]))
    return q


class Lines:
    """Takes the place of the lamp's speech queue: collects what it wants to say."""
    def __init__(self):
        self.q = []

    def put(self, item):
        self.q.append(item)

    def empty(self):
        return True


class Film:
    def __init__(self):
        self.sim = server.Sim()
        m = self.mind = self.sim.mind
        self.lines = m.lines = Lines()
        m.brain.submit = lambda fn: fn()                   # think in step with the film
        m._people = lambda: None
        self.robot = G.G1(DOOR[0], DOOR[1], math.radians(140))
        m._person_point = lambda: to_lamp(self.robot.head())
        for name, where in (("door", (3.5, 0.25, 1.1)), ("window", (-0.9, 3.0, 1.6))):
            M.SPOTS[name] = tuple(to_lamp(where))
        m.enabled.update(wellbeing=False, welcome=True, startle=True)
        m.minutes = 10 * 60
        m.present, m.walk, m.asleep = False, 0.0, True
        m.ring.set_scene("off")
        self.sim.command({"mode": "life"})
        self.events, self.frames, self.speech, self.marks = [], [], [], []
        self.free_at = 0.0
        self.pending = []
        self.shot = None
        self.fx = dict(ambient=0.35, alarm=0.0, floor=0.0, stool=0.0, screen=0.0)
        self.panels = {}
        (OUT / "audio").mkdir(parents=True, exist_ok=True)

    # ---- script helpers
    def at(self, t, fn):
        self.events.append((round(t * FPS), len(self.events), fn))

    def say_robot(self, text, lang="en", voice="Daniel", gesture=True):
        self.pending.append(("robot", text, lang, voice, gesture))

    def _speak(self, who, text, lang, voice):
        v = self.mind.voice
        i, seconds = v.speak(text, lang, voice, 188 if who == "robot" else 190)
        n = len(self.speech)
        path = OUT / "audio" / ("%02d_%s.wav" % (n, who))
        path.write_bytes(v.get(i))
        return path.name, seconds

    def ask(self, text, lang="en", voice="Daniel", use=None, gesture=True):
        """The robot says something; the lamp answers. use=(reply, emotion, actions) replaces the model's answer."""
        def go():
            self.say_robot(text, lang, voice, gesture)

            def answer():
                m = self.mind
                if use:
                    reply, emotion, actions = use
                    for a in actions:
                        m.act(a)
                    m.say(reply, lang=lang, emotion=emotion)
                else:
                    before = len(self.lines.q)
                    m.hear(text)
                    print("  model:", text, "->", [x[0] for x in self.lines.q[before:]], flush=True)
            self.pending.append(("call", answer))
        return go

    def camera(self, t, p0, p1, a0, a1, f0, f1=None, seconds=None, aperture=2.8, roll=0.0, roll1=None):
        self.at(t, lambda: setattr(self, "shot", dict(t=t, p0=np.array(p0, float), p1=np.array(p1, float), a0=np.array(a0, float),
                                                       a1=np.array(a1, float), f0=f0, f1=f1 or f0, dur=seconds or 6, ap=aperture,
                                                       r0=roll, r1=roll if roll1 is None else roll1)))

    def panel(self, t, name, seconds):
        self.at(t, lambda: self.panels.__setitem__(name, [t, t + seconds]))

    def title(self, t, seconds, text, sub="", style="chapter"):
        self.marks.append(dict(t=t, dur=seconds, text=text, sub=sub, style=style))

    def set(self, t, **kv):
        self.at(t, lambda: self.fx.update(kv))

    def do(self, t, **action):
        self.at(t, lambda: self.mind.act(action))

    def event(self, t, **e):
        self.at(t, lambda: self.mind.event(e))

    def arm(self, t, pose, seconds=0.5):
        self.at(t, lambda: self.robot.to(pose, seconds))

    # ---- the run
    def _dialogue(self, t):
        """Start the next spoken line when the previous one has finished."""
        while self.pending and self.pending[0][0] == "call" and t >= self.free_at:
            self.pending.pop(0)[1]()
        if t < self.free_at:
            return
        if self.lines.q:
            text, lang = self.lines.q.pop(0)
            voice = self.mind.characters[self.mind.character].get("voice")
            name, secs = self._speak("lamp", text, lang, voice)
            self.speech.append(dict(t=t, dur=secs, who="Lamp", text=text, lang=lang, file=name))
            self.free_at = t + secs + 0.25
        elif self.pending and self.pending[0][0] == "robot":
            _, text, lang, voice, gesture = self.pending.pop(0)
            name, secs = self._speak("robot", text, lang, voice)
            self.speech.append(dict(t=t, dur=secs, who="G1", text=text, lang=lang, file=name))
            self.free_at = t + secs + 0.25
            if gesture and not self.robot.dance and not self.robot.path and self.robot.sit_goal == 0:
                self.robot.to("talk_a" if len(self.speech) % 2 else "talk_b", 0.4)
                self.at(t + secs, lambda: self.robot.to("rest", 0.6))
                self.events.sort(key=lambda e: (e[0], e[1]))

    def run(self):
        self.events.sort(key=lambda e: (e[0], e[1]))
        env = self.sim.envs["look"]
        for f in range(N):
            t = f / FPS
            cut = False
            while self.events and self.events[0][0] <= f:
                before = self.shot
                self.events.pop(0)[2]()
                cut = cut or self.shot is not before
            self._dialogue(t)
            self.robot.step()
            self.sim.tick()
            self.record(f, t, env, cut)
        if self.lines.q or self.pending:
            print("WARNING: unsaid lines", self.lines.q, self.pending)

    def record(self, f, t, env, cut):
        def pose(data, body):
            b = data.body(body)
            return b.xpos, b.xmat.reshape(3, 3)

        def pack(p, R):
            q = np.zeros(4)
            mujoco.mju_mat2Quat(q, np.asarray(R).ravel())
            return [round(float(v), 5) for v in (*p, *q)]

        lamp = []
        for n in LAMP_LINKS:
            p, R = pose(env.data, n)
            lamp.append(pack(to_room(p), Rm @ R))
        robot = [pack(*pose(self.robot.d, self.robot.m.body(i).name)) for i in range(1, self.robot.m.nbody)]
        rgb, level = self.mind.ring.pixels(self.mind.t)
        pos, axis = env.beam()
        s = self.shot
        u = G.ease((t - s["t"]) / s["dur"]) * 0.7 + min(1.0, (t - s["t"]) / s["dur"]) * 0.3
        cam, aim = s["p0"] + (s["p1"] - s["p0"]) * u, s["a0"] + (s["a1"] - s["a0"]) * u
        panels = {}
        for name, (a, b) in list(self.panels.items()):
            alpha = min((t - a) / 0.35, (b - t) / 0.35, 1.0)
            if alpha > 0:
                panels[name] = round(float(alpha), 3)
        self.frames.append(dict(
            cam=[round(float(v), 4) for v in (*cam, *aim, s["f0"] + (s["f1"] - s["f0"]) * u, s["ap"],
                                                s["r0"] + (s["r1"] - s["r0"]) * u)], cut=int(cut),
            lamp=lamp, g1=robot, rgb=rgb, level=round(float(level), 3),
            beam=[round(float(v), 4) for v in (*to_room(pos), *(Rm @ axis))],
            fx={k: round(float(v), 3) for k, v in self.fx.items()}, panels=panels,
            head=[round(float(v), 4) for v in self.robot.head()]))


def script(F):
    m, r = F.mind, F.robot
    wide = (0.15, -1.9, 1.55)

    # ---- 0 opening
    F.camera(0, (0.25, 1.05, 1.02), (0.02, 1.35, 1.1), (0.56, 2.32, 0.98), (0.56, 2.32, 1.0), 30, 34, 6, 1.8)
    F.set(0, ambient=0.06)
    F.title(0.6, 3.0, "RoboLamp.", "", "hero")
    F.title(3.7, 2.2, "A little life for your desk.", "", "tag")
    F.at(1.5, lambda: m.ring.set_color((60, 170, 255), 0.5))
    F.at(3.0, lambda: (m.act({"name": "wake"}), m.ring.set_color((255, 190, 120), 0.6)))
    F.set(4.5, ambient=0.55)

    # ---- 1 recognition: the robot walks in
    F.camera(6, (-0.55, -0.55, 1.55), (-0.2, -0.3, 1.45), (2.2, 1.0, 0.85), (1.6, 1.7, 0.95), 50, 46, 7)
    F.at(6.2, lambda: r.walk(HOME[0], HOME[1], FACE_LAMP, 0.5))
    F.at(8.2, lambda: (m.watch("door", 2.5)))
    F.at(10.6, lambda: m.arrive())
    F.camera(11, (0.5, 0.75, 1.42), (0.72, 0.9, 1.38), (1.62, 1.66, 1.12), (1.66, 1.64, 1.12), 34, 30, 6, 2.0)
    F.title(11.2, 5.6, "It knows who walked in.", "Vision, on device", "chapter")
    F.panel(12.0, "recognise", 5.5)

    F.at(12.0, F.ask("Hello! I'm a Unitree G one. Who are you?",
                     use=("I'm RoboLamp. It's lovely to meet you, G one.", "greeting", [])))
    # ---- 2 languages
    F.camera(17.5, (0.35, 0.05, 1.35), (0.6, 0.1, 1.3), (1.05, 2.05, 1.0), (1.1, 2.05, 1.0), 42, 40, 10)
    F.title(17.8, 4.5, "Just talk.", "Speaks your language", "chapter")
    F.at(17.8, F.ask("Hi RoboLamp! Can you greet me in Japanese?", use=("こんにちは！おかえりなさい。", "greeting", [])))
    F.at(21.5, F.ask("Ahora en español, por favor.", "es", "Jorge", use=("¡Hola! Me alegra mucho verte.", "happy", [])))

    # ---- 3 dance
    F.camera(27.5, wide, (-0.35, -1.35, 1.35), (0.9, 2.0, 0.9), (1.0, 1.9, 0.9), 52, 46, 7)
    F.title(28.0, 4.0, "Dance.", "Hears the beat, moves with it", "chapter")
    F.at(27.8, F.ask("RoboLamp, play something. Let's dance!", use=("Oh, yes! Watch this.", "excited", []), gesture=False))
    F.at(30.6, lambda: (m.play_music("hype"), setattr(r, "dance", (60 / 128, r.t))))
    F.set(30.6, ambient=0.18, dance=1.0)
    F.camera(34.5, (2.4, -0.1, 1.05), (0.1, -0.5, 1.25), (1.0, 2.05, 0.95), (1.1, 2.0, 0.95), 44, 40, 8)
    F.camera(39.0, (0.1, 1.15, 1.02), (0.3, 1.0, 1.12), (0.58, 2.33, 1.0), (0.6, 2.33, 1.0), 36, 33, 3.5, 1.8)
    F.at(42.5, lambda: (m.stop_music(), setattr(r, "dance", None), r.to("rest", 0.5)))
    F.set(42.5, ambient=0.3, dance=0.0)

    # ---- 4 light modes
    F.camera(42.5, (-0.45, 0.0, 1.75), (-0.1, 0.25, 1.65), (0.75, 2.2, 0.8), (0.75, 2.2, 0.8), 46, 42, 10)
    F.title(42.8, 4.0, "Light that fits the moment.", "Six scenes, one sentence", "chapter")
    F.do(43.0, name="point", target="keyboard", seconds=10)
    for i, (scene, amb) in enumerate((("reading", .3), ("focus", .42), ("relax", .2), ("movie", .07), ("night", .05), ("energize", .8))):
        t = 43.2 + i * 1.5
        F.do(t, name="light_scene", scene=scene)
        F.set(t, ambient=amb)
        F.title(t, 1.45, scene.upper(), "", "mode")

    F.at(43.0, F.ask("Show me your light modes.", use=("Reading, focus, relax, movie, night, and energize.", None, []), gesture=False))
    # ---- 5 feelings
    F.camera(52.3, (0.3, 0.35, 1.35), (0.55, 0.55, 1.32), (1.55, 1.72, 1.05), (1.55, 1.72, 1.03), 42, 38, 8, 2.2)
    F.title(52.6, 3.4, "It feels the room.", "Waves, moods, a kind word", "chapter")
    F.do(52.3, name="look_at_person")
    F.set(52.3, ambient=0.35)
    F.do(52.4, name="light_scene", scene="relax")
    for k, t in enumerate((52.6, 53.0, 53.4, 53.8)):
        F.arm(t, "wave_a" if k % 2 == 0 else "wave_b", 0.35)
    F.at(53.2, lambda: m.event({"kind": "wave"}))
    F.arm(54.4, "sad", 0.9)
    F.at(55.0, F.ask("I had a really long day.", use=("I'm here. Take a slow breath with me.", "caring", []), gesture=False))
    F.at(59.6, lambda: (m.act({"name": "move", "move": "nod"}), r.to("rest", 0.8)))

    # ---- 6 find and point
    F.camera(60.8, (1.55, 0.9, 1.75), (1.35, 1.05, 1.6), (0.65, 2.25, 0.82), (0.75, 2.25, 0.8), 44, 38, 6)
    F.title(61.0, 3.2, "Lost something?", "It points the light", "chapter")
    F.at(61.0, F.ask("RoboLamp, where are my keys?", use=("Right there. I've lit them for you.", None, [])))
    F.at(62.6, lambda: (m.watch("keys", 5), m.ring.set_scene("reading")))
    F.set(60.8, ambient=0.16)

    # ---- 7 desk tutor
    F.camera(68, (-0.05, 0.45, 1.45), (0.15, 0.65, 1.4), (0.55, 2.2, 1.12), (0.55, 2.2, 1.12), 46, 42, 11)
    F.title(68.2, 3.6, "A tutor at your desk.", "Hints, not answers", "chapter")
    F.set(68, ambient=0.25)
    F.panel(68.4, "worksheet", 11.0)
    F.arm(68.3, "point", 0.6)
    F.at(68.5, lambda: (m.watch("page", 10), m.ring.set_scene("reading")))
    F.at(68.6, F.ask("Can you check my homework?", use=("Look at your first step. When five crosses the equals sign, "
                                                         "what happens to its sign?", None, []), gesture=False))
    F.arm(75.0, "think", 0.7)
    F.arm(79.0, "rest", 0.7)

    F.at(75.8, F.ask("Oh! It becomes minus five.", use=("Exactly. So x is five. Great work!", "happy", []), gesture=False))
    # ---- 8 language tutor
    F.camera(80, (2.55, 0.95, 1.55), (2.35, 0.75, 1.45), (0.75, 2.2, 1.0), (0.8, 2.15, 1.0), 40, 37, 9)
    F.title(80.2, 3.4, "Practise out loud.", "Language tutor", "chapter")
    F.at(80.0, lambda: (setattr(m, "character", "language"), m.watch("person"), m.ring.set_color((150, 230, 255), 0.8)))
    F.panel(80.4, "language", 8.6)
    F.at(80.3, F.ask("Teach me 'good morning' in French.", use=("Say: bonjour. Your turn!", "happy", [])))
    F.at(84.8, F.ask("Bonjour !", "fr", "Thomas", use=("Très bien ! That was perfect.", "happy", [])))

    # ---- 9 reminders and wellbeing
    F.camera(89.5, wide, (0.0, -1.2, 1.4), (1.1, 1.8, 0.85), (1.2, 1.8, 0.85), 46, 42, 12)
    F.title(89.8, 3.6, "Looks after you.", "Reminders and stretch breaks", "chapter")
    F.at(89.6, lambda: (setattr(m, "character", "lamp"), m.ring.set_scene("focus")))
    F.set(89.6, ambient=0.4)
    F.at(89.8, F.ask("Remind me to charge in three seconds.", use=("Sure. I'll remind you.", "nod",
                                                                    [{"name": "remind", "seconds": 4, "text": "charge your battery"}])))
    F.set(92.5, stool=1.0)
    F.at(92.7, lambda: (setattr(r, "sit_goal", 1.0), r.to("sit", 1.0)))
    F.at(96.6, lambda: (m.say("You've been sitting a while. Stretch with me?"), m.play("stretch_invite"),
                        m.ring.breathe((255, 190, 90), m.t, 9, 0.2)))
    F.panel(96.6, "wellbeing", 6.0)
    F.at(99.4, lambda: setattr(r, "sit_goal", 0.0))
    F.arm(100.0, "stretch", 1.1)
    F.set(100.9, stool=0.0)
    F.at(101.2, lambda: m.play("stretching"))
    F.arm(102.8, "rest", 0.8)

    F.at(101.4, lambda: F.say_robot("Ah, that feels better.", gesture=False))
    # ---- 10 air safety
    F.camera(103.6, (0.0, 0.55, 1.3), (-0.2, 0.3, 1.4), (0.75, 2.25, 1.0), (0.85, 2.2, 1.0), 44, 48, 8)
    F.title(103.8, 3.2, "Senses the air.", "Dust, smoke, stuffiness", "chapter")
    F.panel(104.0, "air", 7.6)
    F.event(105.6, kind="smoke")
    F.set(105.6, alarm=1.0, ambient=0.08)
    F.arm(105.8, "cheer", 0.25)
    F.arm(106.6, "rest", 0.6)
    F.at(110.8, lambda: (m.event({"kind": "air", "pm25": 8}), m.ring.set_scene("reading")))
    F.set(110.8, alarm=0.0, ambient=0.35)

    F.at(108.3, lambda: F.say_robot("Checking it right now!", gesture=False))
    # ---- 11 home
    F.camera(112, (-1.3, -0.9, 1.7), (-0.9, -0.6, 1.6), (0.9, 1.9, 0.85), (0.6, 2.0, 0.9), 54, 50, 10)
    F.title(112.2, 3.2, "Runs your home.", "Doorbell, alerts, lights", "chapter")
    F.panel(112.4, "home", 9.0)
    F.event(112.5, kind="doorbell")
    F.at(113.9, lambda: F.say_robot("I'll get the door."))
    F.at(116.2, F.ask("Turn on the living room light.", use=("Done. Living room light is on.", "nod",
                                                              [{"name": "home", "device": "living_room_light", "on": True}])))
    F.set(117.9, floor=1.0, ambient=0.6)

    # ---- 12 your agents and company knowledge
    F.camera(121.5, (0.15, 0.9, 1.3), (0.3, 0.75, 1.32), (0.7, 2.3, 1.05), (0.85, 2.2, 1.05), 40, 43, 8, 2.0)
    F.title(121.8, 3.0, "Your agents, at your desk.", "Task news and company knowledge", "chapter")
    F.panel(122.0, "agents", 8.0)
    F.do(121.5, name="look_at_person")
    F.event(122.0, kind="agent", source="Claude Code", title="all tests pass", status="done")
    F.at(125.6, F.ask("How many leave days do I get?", use=("Twenty four paid days a year. Ask two weeks ahead.", "nod", [])))

    # ---- 13 co-host and replay
    F.camera(130.5, (1.6, -0.6, 1.0), (-0.1, -0.9, 1.3), (1.1, 1.95, 0.95), (1.05, 2.0, 0.95), 46, 42, 8)
    F.title(130.7, 2.8, "Born to perform.", "A co-host with character", "chapter")
    F.set(130.5, ambient=0.15, floor=0.0)
    F.at(130.6, lambda: (m.ring.start_show("party", m.t, 6), m.play("dance:groove"), setattr(r, "dance", (0.5, r.t))))
    F.at(131.0, lambda: m.say("Did somebody say... spotlight?"))
    F.at(135.3, lambda: (setattr(r, "dance", None), r.to("cheer", 0.4), m.play("happy_wiggle")))
    F.arm(136.6, "rest", 0.5)

    F.at(133.3, lambda: F.say_robot("You're a natural!", gesture=False))
    # ---- 14 goodbye
    F.camera(137.2, (-0.45, 0.35, 1.5), (-0.6, 0.15, 1.55), (1.2, 2.0, 0.9), (1.8, 1.3, 0.9), 46, 50, 8)
    F.set(137.2, ambient=0.35)
    F.at(137.2, lambda: m.ring.set_scene("relax"))
    F.at(137.3, F.ask("I'm heading out. Keep an eye on things.", use=("See you soon. I'll keep watch.", "goodbye", [])))
    F.at(140.4, lambda: (r.walk(DOOR[0], DOOR[1], math.radians(-40), 0.62), m.leave(), setattr(m, "walk", 1.0),
                         m.watch("person")))
    F.camera(143.6, (0.2, 1.0, 1.08), (0.0, 1.2, 1.12), (0.56, 2.33, 0.99), (0.56, 2.33, 0.97), 32, 34, 6.4, 1.8)
    F.at(143.8, lambda: (m.act({"name": "sleep"}), m.ring.set_color((60, 120, 255), 0.25)))
    F.set(143.8, ambient=0.05)
    F.title(144.4, 5.6, "RoboLamp.", "See. Hear. Speak. Move. Care.", "end")


def angles(F):
    """Extra cuts laid over the chapter shots: low heroes, tilted frames, top views, over the shoulder, close-ups."""
    c = F.camera
    lamp, face = (0.56, 2.33, 1.0), (1.66, 1.64, 1.2)
    c(2.6, (0.58, 1.95, 1.75), (0.5, 2.0, 1.62), (0.56, 2.33, 0.85), (0.56, 2.33, 0.9), 40, 36, 2, 2.0, -12, 4)
    c(4.2, (0.15, 1.6, 0.9), (0.25, 1.7, 0.95), (0.58, 2.33, 1.0), (0.58, 2.33, 1.03), 38, 34, 2, 1.8, 6)
    c(8.4, (1.0, 0.6, 0.16), (0.75, 0.75, 0.22), (2.3, 1.1, 0.85), (1.9, 1.45, 1.0), 62, 56, 2.6, 2.8, 9, 3)
    c(13.8, (0.2, 2.7, 1.2), (0.3, 2.68, 1.2), face, face, 40, 36, 2.4, 2.0, -5)
    c(15.6, (0.85, 1.15, 1.4), (0.95, 1.2, 1.38), (1.66, 1.64, 1.12), (1.66, 1.64, 1.12), 40, 36, 1.9, 2.4, 8)
    c(20.4, (2.35, 1.15, 1.5), (2.25, 1.25, 1.45), lamp, lamp, 34, 30, 3, 2.0, -4)
    c(23.3, (0.9, 1.5, 1.1), (0.85, 1.6, 1.08), lamp, lamp, 36, 30, 4.2, 1.8, 7)
    c(30.6, (1.0, 0.35, 0.25), (1.2, 0.3, 0.3), (1.25, 1.9, 0.9), (1.3, 1.85, 0.95), 66, 58, 1.9, 2.8, -14, 10)
    c(32.5, (1.1, 1.2, 3.0), (1.3, 1.3, 2.75), (1.1, 2.0, 0.7), (1.1, 2.0, 0.7), 58, 52, 2, 2.8, -20, 25)
    c(36.8, (2.5, 2.6, 1.55), (2.55, 2.35, 1.5), (0.9, 1.9, 0.95), (1.0, 1.85, 0.95), 54, 46, 2.2, 2.8, 13, -6)
    c(40.6, (1.15, 1.45, 1.2), (0.85, 1.4, 1.15), lamp, lamp, 44, 38, 1.9, 1.8, -10, 10)
    c(46.6, (0.45, 1.85, 2.35), (0.4, 2.0, 2.2), (0.3, 2.25, 0.75), (0.3, 2.25, 0.75), 48, 42, 3, 2.8, -6, 6)
    c(49.6, (-0.3, 1.45, 0.95), (-0.15, 1.55, 0.98), (0.5, 2.3, 0.98), (0.5, 2.3, 0.98), 42, 38, 2.7, 2.0, 8)
    c(55.0, (0.75, 2.0, 1.3), (0.85, 1.95, 1.28), (1.68, 1.63, 1.05), (1.68, 1.63, 1.02), 48, 42, 1.8, 3.5, -7)
    c(56.8, (0.85, 1.65, 1.05), (0.82, 1.75, 1.05), lamp, lamp, 34, 30, 4, 1.8, 4)
    c(63.6, (0.35, 1.9, 1.9), (0.3, 2.05, 1.65), (0.38, 2.45, 0.76), (0.4, 2.46, 0.76), 40, 32, 4, 2.8, 16, 4)
    c(71.0, (2.3, 1.0, 1.5), (2.2, 1.1, 1.45), (0.55, 2.25, 0.9), (0.55, 2.3, 0.92), 36, 32, 4, 2.0, -6)
    c(75.8, (1.15, 2.2, 1.3), (1.2, 2.15, 1.3), (1.7, 1.62, 1.2), (1.7, 1.62, 1.2), 38, 33, 3.6, 1.8, 8)
    c(84.8, (0.95, 1.75, 1.08), (0.9, 1.82, 1.08), lamp, lamp, 36, 31, 4.6, 1.8, -9)
    c(93.0, (0.4, 0.3, 0.6), (0.5, 0.4, 0.62), (1.42, 1.7, 0.82), (1.42, 1.7, 0.82), 66, 54, 3.4, 2.8, 8)
    c(78.3, (0.95, 1.55, 1.12), (0.9, 1.65, 1.1), lamp, lamp, 38, 32, 1.7, 1.8, 7)
    c(117.0, (-1.0, 0.1, 1.35), (-1.25, 0.3, 1.4), (-3.0, 1.65, 1.35), (-3.0, 1.65, 1.4), 58, 50, 4.5, 2.8, -6)
    c(98.4, (0.1, 1.45, 1.15), (0.2, 1.55, 1.12), lamp, lamp, 38, 32, 3, 1.8, -5)
    c(105.6, (0.95, 1.6, 0.92), (0.82, 1.82, 0.95), (0.55, 2.33, 1.02), (0.55, 2.33, 1.02), 52, 40, 1.6, 2.0, -18, -10)
    c(108.2, (-0.5, -0.2, 2.6), (-0.3, 0.0, 2.45), (1.2, 1.9, 0.8), (1.2, 1.9, 0.8), 60, 54, 3.6, 2.8, 16, 9)
    c(113.8, (3.1, 0.5, 1.3), (2.9, 0.55, 1.3), (1.2, 2.0, 1.0), (1.2, 2.0, 1.0), 56, 48, 3.2, 2.8, -8)
    c(125.6, (2.2, 1.2, 1.55), (2.1, 1.3, 1.5), lamp, lamp, 36, 33, 2.4, 2.0, 6)
    c(127.9, (0.95, 1.7, 1.1), (0.9, 1.8, 1.1), lamp, lamp, 34, 30, 2.6, 1.8, -4)
    c(133.2, (0.95, 0.3, 0.2), (1.1, 0.4, 0.3), (1.4, 1.8, 0.95), (1.4, 1.8, 1.0), 64, 54, 4, 2.8, 14, -8)
    c(140.4, (0.1, 2.75, 1.45), (0.2, 2.72, 1.45), (1.9, 1.4, 0.95), (2.9, 0.5, 0.95), 48, 44, 3.2, 2.0, -5)


def main():
    F = Film()
    # the robot is "at the desk" from the moment the lamp greets it
    script(F)
    angles(F)
    F.run()
    r = F.robot
    meta = dict(fps=FPS, frames=N, g1_bodies=[r.m.body(i).name for i in range(1, r.m.nbody)], lamp_links=LAMP_LINKS,
                spots={k: to_room(M.SPOTS[k]).round(3).tolist() for k in ("keys", "mug", "book", "keyboard", "page", "phone")},
                home=HOME, face=FACE_LAMP, mount=MOUNT.tolist(), mount_yaw=MOUNT_YAW)
    OUT.mkdir(exist_ok=True)
    json.dump(meta, open(OUT / "meta.json", "w"))
    with open(OUT / "frames.jsonl", "w") as f:
        for fr in F.frames:
            f.write(json.dumps(fr, separators=(",", ":")) + "\n")
    json.dump(dict(speech=F.speech, titles=F.marks), open(OUT / "cues.json", "w"), ensure_ascii=False, indent=1)
    for s in F.speech:
        print("%6.1f %4.1fs %-4s %s" % (s["t"], s["dur"], s["who"], s["text"]))
    print("frames", len(F.frames))


if __name__ == "__main__":
    main()
