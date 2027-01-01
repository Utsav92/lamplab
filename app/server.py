"""LampLab local app: serves the 3D page and runs the MuJoCo lamp (with the trained policies) behind it.

    .venv/bin/python app/server.py            then open http://127.0.0.1:8799
"""
import argparse, hmac, io, json, math, mimetypes, os, pathlib, secrets, socket, sys, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import numpy as np
import mujoco

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
from lamp_env import LampEnv, JOINTS, CONTROL_DT, MAX_STEP  # noqa: E402
from policy import Policy                                   # noqa: E402
sys.path.insert(0, str(ROOT / "app"))
from lamp.mind import Mind                                  # noqa: E402
from lamp import music                                      # noqa: E402

WEB = ROOT / "app/web"
FILES = {"/build/lamp_parts.glb": ROOT / "build/lamp_parts.glb", "/build/parts.json": ROOT / "build/parts.json",
         "/build/bom.csv": ROOT / "build/bom.csv"}
LINKS = ["base", "swivel", "lower_arm", "upper_arm", "neck", "head"]
# GLB (Y up) -> MuJoCo (Z up)
R = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], float)


class Sim:
    def __init__(self):
        self.lock = threading.Lock()
        self.envs, self.policies = {}, {}
        for task in ("look", "reach"):
            env = LampEnv(task, randomize=False, episode_steps=10**9)
            env.reset(seed=0)
            self.envs[task] = env
            try:
                self.policies[task] = Policy(task)
            except FileNotFoundError:
                print("no trained policy for", task, "(run sim/train.py %s)" % task)
        self.rng = np.random.default_rng(3)
        self.task, self.mode, self.orbit, self.t = "look", "ai", False, 0.0
        env = self.envs["look"]
        mujoco.mj_resetData(env.model, env.data); mujoco.mj_forward(env.model, env.data)
        self.rest_inv = {n: np.linalg.inv(self.body(env, n)) for n in LINKS}
        self.home()
        env.set_target((0.45, -0.2, 0.06))
        self.mind, self.ball = Mind(), env.target.copy()

    @staticmethod
    def body(env, name):
        b = env.data.body(name)
        T = np.eye(4); T[:3, :3] = b.xmat.reshape(3, 3); T[:3, 3] = b.xpos
        return T

    def home(self):
        env = self.envs[self.task]
        target = env.target.copy()
        mujoco.mj_resetData(env.model, env.data); mujoco.mj_forward(env.model, env.data)
        env.cmd = env.data.qpos[env.qadr].copy(); env.data.ctrl[env.aid] = env.cmd
        env.prev = np.zeros(5); env.set_target(target)

    def command(self, c):
        with self.lock:
            env = self.envs[self.task]
            if c.get("task") in self.envs and c["task"] != self.task:
                new = self.envs[c["task"]]
                new.data.qpos[:] = env.data.qpos; new.data.qvel[:] = env.data.qvel
                new.cmd = env.cmd.copy(); new.data.ctrl[:] = env.data.ctrl; new.set_target(env.target)
                mujoco.mj_forward(new.model, new.data)
                self.task, env = c["task"], new
            if c.get("mode") == "life" and "look" in self.policies and self.mode != "life":
                if self.task != "look":
                    new = self.envs["look"]
                    new.data.qpos[:] = env.data.qpos; new.data.qvel[:] = env.data.qvel
                    new.cmd = env.cmd.copy(); new.data.ctrl[:] = env.data.ctrl
                    mujoco.mj_forward(new.model, new.data)
                    self.task, env = "look", new
                self.ball, self.mode, self.orbit = env.target.copy(), "life", False
            elif c.get("mode") in ("ai", "manual"):
                if self.mode == "life":
                    env.set_target(self.ball)
                self.mode = c["mode"]
            if "orbit" in c:
                self.orbit = bool(c["orbit"])
            if "target" in c:                       # [x, y, z] in MuJoCo metres
                p = np.array(c["target"], float)
                if p.shape == (3,) and np.isfinite(p).all():
                    env.set_target(np.clip(p, [-0.9, -0.9, 0.02], [0.9, 0.9, 0.7]))
                    self.orbit = False
            if "goal" in c:                         # manual joint goals in degrees from home
                g = np.radians(np.array(c["goal"], float))
                if g.shape == (5,) and np.isfinite(g).all():
                    self.goal = np.clip(g, env.lo, env.hi); self.mode = "manual"
            if c.get("random"):
                env.set_target(env.sample_target(self.rng)); self.orbit = False
            if c.get("home"):
                self.home(); self.goal = self.envs[self.task].cmd.copy()
            if c.get("push"):                       # a shove, to see the policy recover
                env.data.qvel[env.vadr] += self.rng.uniform(-6, 6, 5)

    goal = None

    def tick(self):
        with self.lock:
            env = self.envs[self.task]
            if self.orbit:
                self.t += CONTROL_DT
                a = 1.6 * math.sin(self.t * 0.35)
                r = 0.45 + 0.1 * math.sin(self.t * 0.8)
                z = 0.2 + 0.15 * math.sin(self.t * 0.6)
                env.set_target((r * math.cos(a), r * math.sin(a), z))
            if self.mode == "life":
                self.live(env)
            elif self.mode == "ai" and self.task in self.policies:
                act = self.policies[self.task](env.obs())
                env.apply(act)
                env.prev = act
                self.goal = env.cmd.copy()
            else:
                goal = env.cmd if self.goal is None else self.goal
                env.cmd = env.cmd + np.clip(goal - env.cmd, -MAX_STEP * 0.5, MAX_STEP * 0.5)
                env.data.ctrl[env.aid] = env.cmd
                for _ in range(10):
                    mujoco.mj_step(env.model, env.data)
                env.prev = np.zeros(5)

    def live(self, env):
        """The companion decides: joint goals (a move or a pose) or a point for the trained policy to look at."""
        kind, value = self.mind.tick(np.degrees(env.data.qpos[env.qadr]), self.ball)
        if kind == "look":
            env.set_target(value)
            act = self.policies["look"](env.obs())
            env.apply(act)
            env.prev = act
        else:
            goal = np.clip(np.radians(value), env.lo, env.hi)
            env.cmd = env.cmd + np.clip(goal - env.cmd, -MAX_STEP, MAX_STEP)
            env.data.ctrl[env.aid] = env.cmd
            for _ in range(10):
                mujoco.mj_step(env.model, env.data)
            env.prev = np.zeros(5)
        self.goal = env.cmd.copy()

    def state(self):
        with self.lock:
            env = self.envs[self.task]
            links = {}
            for n in LINKS:
                D = R.T @ self.body(env, n) @ self.rest_inv[n] @ R      # rest-pose GLB point -> posed GLB point
                D[:3, 3] *= 1000.0
                links[n] = [round(float(x), 5) for x in D.T.ravel()]    # column major for three.js
            pos, axis = env.beam()
            ang, dist = env.metrics()
            q = env.data.qpos[env.qadr]
            to_glb = lambda v: [float(v[0]), float(v[2]), float(-v[1])]
            return {"life": self.mind.state() if self.mode == "life" else None, "links": links, "task": self.task, "mode": self.mode, "orbit": self.orbit, "policies": sorted(self.policies),
                    "target": to_glb(env.target * 1000), "beam": to_glb(pos * 1000), "axis": to_glb(axis),
                    "aim_deg": math.degrees(ang), "dist_mm": dist * 1000,
                    "joints": np.degrees(q).round(1).tolist(), "limits": np.degrees(env.hi).round().tolist(),
                    "load_nm": env.data.actuator_force[env.aid].round(2).tolist(), "names": JOINTS}

    def run(self):
        nxt = time.perf_counter()
        while True:
            self.tick()
            nxt += CONTROL_DT
            d = nxt - time.perf_counter()
            if d > 0:
                time.sleep(d)
            else:
                nxt = time.perf_counter()


class Handler(BaseHTTPRequestHandler):
    sim: Sim = None
    hosts = ()
    pair_url = None

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") not in self.hosts:
            return self.send(403, b"forbidden", "text/plain")
        path = self.path.split("?")[0]
        mind = self.sim.mind
        if path.startswith("/voice/") and path[7:].isdigit():
            wav = mind.voice.get(int(path[7:]))
            return self.send(200, wav, "audio/wav") if wav else self.send(404, b"gone", "text/plain")
        if path == "/info":
            return self.reply(dict(mind.info(), hearing=mind.brain.speech_dir is not None))
        if path.startswith("/song/"):
            data, ctype = music.read(urllib.parse.unquote(path[6:]))
            return self.send(200, data, ctype) if data else self.send(404, b"not found", "text/plain")
        if path == "/pair":
            return self.reply(pairing(self.pair_url))
        if path == "/tasks":
            return self.reply(mind.tasks)
        if path == "/state":
            return self.send(200, json.dumps(self.sim.state()).encode(), "application/json")
        f = FILES.get(path) or (WEB / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
        if not f.is_file() or not (f in FILES.values() or WEB in f.parents):
            return self.send(404, b"not found", "text/plain")
        ctype = "text/javascript" if f.suffix == ".js" else mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        self.send(200, f.read_bytes(), ctype)

    def reply(self, obj):
        self.send(200, json.dumps(obj).encode(), "application/json")

    def do_POST(self):
        # Only content types a cross-site page cannot send without a preflight, and only to our own host name
        path, _, query = self.path.partition("?")
        want = {"/cmd": "application/json", "/event": "application/json", "/frame": "image/jpeg", "/look": "image/jpeg",
                "/hear": "audio/wav", "/song": "application/octet-stream"}.get(path)
        if not want or self.headers.get("Host") not in self.hosts or self.headers.get("Content-Type") != want:
            return self.send(403, b"forbidden", "text/plain")
        limit = 8192 if want == "application/json" else 40_000_000 if path == "/song" else 4_000_000
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 < size <= limit:
            return self.send(413, b"too large", "text/plain")
        data, mind = self.rfile.read(size), self.sim.mind
        try:
            if path == "/song":
                return self.reply({"name": music.save(urllib.parse.unquote(self.headers.get("X-Name", "")), data)})
            if path == "/frame":
                return self.reply(mind.frame(data))
            if path == "/look":
                mind.see(data, "tutor" if query == "tutor" else "describe")
            elif path == "/hear":
                mind.brain.submit(lambda: mind.hear(mind.brain.transcribe(data)))
            else:
                c = json.loads(data)
                if not isinstance(c, dict):
                    raise ValueError("expected an object")
                if path == "/event":
                    mind.event(c)
                else:
                    self.sim.command(c)
                    mind.command(c)
        except (ValueError, TypeError, KeyError) as e:
            return self.send(400, str(e).encode(), "text/plain")
        self.reply({})


def pairing(url):
    if not url:
        return {"url": None}
    import segno
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="svg", scale=4, border=2)
    return {"url": url, "svg": buf.getvalue().decode()}


class PhoneHandler(Handler):
    """The iPhone remote, reachable from the local network. It serves one page and takes commands that carry the
    pairing code; no files, camera frames or voice recordings are reachable through it."""
    token = ""

    def allowed(self):
        return hmac.compare_digest(self.headers.get("X-Token", "").encode(), self.token.encode())

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":                                   # the page holds nothing private; the code is after the '#'
            return self.send(200, (WEB / "phone.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/remote" and self.allowed():
            s = self.sim.mind.state()
            out = {k: s[k] for k in ("player", "volume", "songs", "clock", "character", "playing")}
            out["feed"] = [{"who": f["who"], "text": f["text"], "kind": f["kind"]} for f in s["feed"][-8:]]
            out["tracks"] = self.sim.mind.info()["tracks"]
            return self.reply(out)
        self.send(403, b"forbidden", "text/plain")

    def do_POST(self):
        want = {"/cmd": "application/json", "/song": "application/octet-stream"}.get(self.path)
        if not want or not self.allowed() or self.headers.get("Content-Type") != want:
            return self.send(403, b"forbidden", "text/plain")
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 < size <= (8192 if self.path == "/cmd" else 40_000_000):
            return self.send(413, b"too large", "text/plain")
        data, mind = self.rfile.read(size), self.sim.mind
        try:
            if self.path == "/song":
                name = music.save(urllib.parse.unquote(self.headers.get("X-Name", "")), data)
                mind.play_music(name)
                return self.reply({"name": name})
            c = json.loads(data)
            c = {k: c[k] for k in ("text", "music", "act") if k in c}      # the remote's commands only
            if "text" in c:
                c["text"] = str(c["text"])[:300]
            if isinstance(c.get("act"), dict) and c["act"].get("name") not in ("dance", "light_show", "light_scene", "stop", "move"):
                raise ValueError("not a remote action")
            self.sim.command({"mode": "life"})
            mind.command(c)
        except (ValueError, TypeError, KeyError, AttributeError) as e:
            return self.send(400, str(e).encode(), "text/plain")
        self.reply({})


def lan_address():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))                   # picks the outgoing interface; nothing is sent
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def start_phone(port):
    f = ROOT / "build/.phone_code"
    if not f.exists():
        f.write_text(secrets.token_urlsafe(16))
        os.chmod(f, 0o600)
    PhoneHandler.token, ip = f.read_text().strip(), lan_address()
    if not ip:
        print("no network: iPhone remote not started")
        return None
    threading.Thread(target=ThreadingHTTPServer((ip, port), PhoneHandler).serve_forever, daemon=True).start()
    return "http://%s:%d/#%s" % (ip, port, PhoneHandler.token)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=8799)
    ap.add_argument("--phone", action="store_true", help="also serve the iPhone remote on the local network")
    ap.add_argument("--phone-port", type=int, default=8800)
    a = ap.parse_args()
    Handler.sim = Sim()
    Handler.hosts = ("127.0.0.1:%d" % a.port, "localhost:%d" % a.port)
    threading.Thread(target=Handler.sim.run, daemon=True).start()
    if a.phone:
        Handler.pair_url = start_phone(a.phone_port)
    print("LampLab on http://127.0.0.1:%d" % a.port, flush=True)
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
