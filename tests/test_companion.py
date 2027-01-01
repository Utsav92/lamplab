"""Behaviour checks on the simulator, no browser:  .venv/bin/python tests/test_companion.py"""
import pathlib, sys, time
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "sim"), str(ROOT / "app")]
import server
from lamp import body, light

sim = server.Sim(); m = sim.mind; m.voice_on = False
sim.command({"mode": "life"})
hits = [0, 0]


def run(seconds):
    for _ in range(int(seconds * 25)):
        sim.tick(); env = sim.envs["look"]; hits[0] += env.data.ncon > 0; hits[1] += 1


def said(since):
    time.sleep(0.15)
    return " | ".join(f["text"] for f in m.feed if f["id"] > since and f["kind"] in ("speech", "alert", "action"))


def mark():
    time.sleep(0.15)
    return max([f["id"] for f in m.feed], default=0)


fails = []


def check(name, ok, extra=""):
    print("PASS" if ok else "FAIL", name, extra)
    if not ok:
        fails.append(name)


def aim(point):
    env = sim.envs["look"]; pos, axis = env.beam(); d = np.array(point) - pos
    return float(np.degrees(np.arccos(np.clip(axis @ d / np.linalg.norm(d), -1, 1))))


def fresh():
    m.stop(); m.done = {}; m.sit = 0; m.frames.clear(); m.minutes = 11 * 60; m.watch("person")


fresh(); run(4)
check("watches the person", aim(m._person_point()) < 6, "%.1f deg" % aim(m._person_point()))
k = mark(); m.command({"present": False}); run(1.5); mid = aim(m._person_point()); run(3)
check("watches them leave", mid < 25 and m.walk == 0, "%.1f deg while walking" % mid)
m.speed = 60; run(3); m.speed = 1
check("lights out when away", m.ring.scene == "off", said(k))
k = mark(); m.command({"present": True}); run(5)
check("welcomes back", "Welcome back" in said(k))
for name in ("book", "keyboard", "mug", "phone", "keys", "plant", "window", "door"):
    fresh(); m.act({"name": "point", "target": name}); run(3.5)
    check("points at " + name, aim(server.sys.modules["lamp.mind"].SPOTS[name]) < 8, "%.1f deg" % aim(server.sys.modules["lamp.mind"].SPOTS[name]))
for style in ("groove", "bounce", "jazz", "waltz", "hype"):
    fresh(); start = sim.envs["look"].data.qpos.copy(); seen = []
    m.act({"name": "dance", "style": style})
    for _ in range(150):
        run(.04); seen.append(np.degrees(sim.envs["look"].data.qpos[sim.envs["look"].qadr]))
    check("dances " + style, np.ptp(np.array(seen), 0).max() > 20, "range %s" % np.ptp(np.array(seen), 0).round())
k = mark(); fresh(); m.command({"text": "remind me in 3 seconds to stretch"}); run(5)
check("reminder fires once", said(k).count("Reminder: stretch") == 1)
k = mark(); fresh(); m.speed = 600; run(8); m.speed = 1
s = said(k)
check("wellbeing nudges", all(w in s for w in ("sip of water", "Rest your eyes", "Stretch with me")), s[:90])
fresh(); k = mark(); m.event({"kind": "air", "co2": 1600}); m.speed = 60; run(7); m.speed = 1
check("stuffy air", "stuffy" in said(k))
m.event({"kind": "air", "co2": 600, "pm25": 60}); k = mark(); m.speed = 600; run(8); m.speed = 1
check("dusty air after an hour", "dusty" in said(k))
m.event({"kind": "air", "pm25": 8}); k = mark(); m.event({"kind": "smoke"}); run(2)
check("smoke at once", "smoke" in said(k).lower())
for kind, word in (("doorbell", "door"), ("washer_done", "washing"), ("water_leak", "leak"), ("baby_crying", "baby")):
    fresh(); k = mark(); m.event({"kind": kind}); run(1)
    check("alert " + kind, word in said(k).lower())
fresh(); run(2); m.event({"kind": "doorbell"}); run(.1); m.frames.clear(); run(3.5)
check("turns to the door", aim(server.sys.modules["lamp.mind"].SPOTS["door"]) < 10)
k = mark(); m.command({"alert": {"on": "parcel", "say": "A parcel arrived."}}); m.event({"kind": "parcel"}); run(1)
check("custom alert", "parcel arrived" in said(k))
k = mark(); m.event({"kind": "agent", "source": "Claude Code", "title": "tests pass", "status": "done"}); run(1)
check("task news", "Claude Code finished: tests pass" in said(k))
for kind in ("head_pat", "wave", "sudden"):
    fresh(); run(2); k = mark(); m.event({"kind": kind}); run(.5)
    check(kind, m.playing is not None)
fresh(); m.event({"kind": "music", "on": True, "beat": .5, "loud": .8}); run(.5)
check("sways to music", m.playing == "sway", "playing=%s person=%s music=%s" % (m.playing, m.present, m.music))
m.event({"kind": "music", "on": False, "beat": .5}); run(.3)
fresh(); run(2); k = mark(); m.act({"name": "move", "move": "nod"}); run(3); m.repeat(6); run(.2)
check("repeats the moment", m.playing == "repeat")
fresh(); run(2); m.act({"name": "guard", "on": True}); m.command({"present": False}); run(5); k = mark(); m.command({"present": True}); run(1)
check("guard mode", "keeping watch" in said(k) and m.visitors); m.guard = False
fresh(); m.set_character("quiz"); run(3); k = mark()
for t in ("start", "mars", "five", "yellow", "32"):
    m.command({"text": t}); run(1.5)
check("quiz game", "Final score 4 of 4" in said(k), said(k)[-60:])
fresh(); m.set_character("escape"); run(3); k = mark()
for t in ("start", "a piano", "hint", "keyboard", "mug", "twenty"):
    m.command({"text": t}); run(1.5)
check("escape room", "escaped" in said(k))
fresh(); m.set_character("lamp"); k = mark(); m.act({"name": "show"}); run(36)
check("performs the show", "bolted to the desk" in said(k))
fresh(); m.act({"name": "fortune"}); run(.3)
check("plug-in skill", m.playing == "tilt", "playing=%s skills=%s" % (m.playing, list(m.skills)))
for d, kv in (("living_room_light", {"on": True}), ("front_door", {"open": True})):
    before = dict(m.devices[d]); m.home_set(d, kv)
    check("home " + d, (m.devices[d] != before) == (d != "front_door"))
fresh(); m.command({"teach": "clear"}); m.command({"try_pose": [20, 50, 40, -20, 10]}); run(2); m.command({"teach": "capture"}); m.command({"teach": "play"}); run(.5)
check("teach a gesture", m.playing == "taught")
m.command({"privacy": True}); check("privacy switch", m.frame(b"x").get("privacy") is True)
from lamp import tutor
check("tutor finds the wrong step", "3x + 5 = 20 to 3x = 20 + 5" in tutor.check_linear("Solve: 3x + 5 = 20\nStep 1: 3x = 20 + 5\nStep 2: 3x = 25\nStep 3: x = 25 / 3"))
check("tutor accepts right work", "Nicely done" in tutor.check_linear("3x + 5 = 20\n3x = 15\nx = 5"))
check("tutor leaves other work alone", tutor.check_linear("The cat sat.\nThe dogs sits.") is None)
print("\ncontact ticks %d of %d (%.1f%%)" % (hits[0], hits[1], 100 * hits[0] / hits[1]))
print("FAILED:" if fails else "all passed", fails or "")
sys.exit(bool(fails))
