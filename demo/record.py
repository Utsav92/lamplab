"""Render a demo video: the trained look policy following a moving ball.  Needs the app running (./run.sh).

    .venv/bin/python demo/record.py [out.mp4]
"""
import glob, json, math, pathlib, subprocess, sys, tempfile
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app")); sys.path.insert(0, str(ROOT / "sim"))
from server import Sim  # noqa: E402

OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path.home() / "Desktop/LampLab_demo.mp4")
FPS, SECONDS, SHOVE_AT = 25, 30, 24.0


def ball(t):
    """Target path in MuJoCo metres: a slow start, then wider and quicker."""
    s = max(0.0, t - 2.0)                 # hold still while the lamp first finds it
    s = s + 0.012 * s * s                 # speed up gently
    az = 1.25 * math.sin(2 * math.pi * s / 13)
    r = 0.43 + 0.11 * math.sin(2 * math.pi * s / 8.5)
    z = 0.21 + 0.18 * math.sin(2 * math.pi * s / 6.5 - 0.9)
    return [r * math.cos(az), r * math.sin(az), max(0.03, z)]


sim = Sim()
frames, errors = [], []
for i in range(FPS * SECONDS):
    cmd = {"target": ball(i / FPS)}
    if i == int(SHOVE_AT * FPS):
        cmd["push"] = True
    sim.command(cmd)
    sim.tick()
    st = sim.state(); st["i"] = i
    frames.append(st); errors.append(st["aim_deg"])

exe = glob.glob(str(pathlib.Path.home() / "Library/Caches/ms-playwright/chromium-1260/*/*.app/Contents/MacOS/*"))[0]
CSS = """header, aside { display: none !important; } #camLabel { right: 16px !important; }
#hud { position: fixed; left: 28px; top: 24px; font: 600 24px -apple-system, sans-serif; color: #fff; }
#hud small { display: block; font-weight: 400; font-size: 14px; color: #a9afba; margin-top: 4px; }
#hud b { display: block; font-size: 40px; margin-top: 18px; color: #ffb25e; font-variant-numeric: tabular-nums; }
#cap { position: fixed; left: 28px; bottom: 24px; font: 500 16px -apple-system, sans-serif; background: #000a; padding: 8px 14px; border-radius: 8px; }"""

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
    browser = p.chromium.launch(executable_path=exe, args=["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist"])
    page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5)
    problems = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    current = {"i": 0}
    page.route("**/state", lambda route: route.fulfill(json=frames[current["i"]]))
    page.goto("http://127.0.0.1:8799/")
    page.wait_for_function("window.lamplab")
    page.evaluate("window.lamplab.setTab('play')")
    page.add_style_tag(content=CSS)
    page.evaluate("""document.body.insertAdjacentHTML('beforeend',
        '<div id="hud">LampLab<small>Reinforcement-learned gaze (PPO) in MuJoCo simulation</small><b id="err"></b><small>aim error</small></div><div id="cap"></div>')""")
    for i in range(len(frames)):
        current["i"] = i
        t = i / FPS
        a = 0.62 + 0.28 * math.sin(2 * math.pi * t / 34)          # the viewing camera drifts slowly round
        caption = ("The ball starts still" if t < 2 else "The ball moves and the lamp keeps looking at it" if t < 12
                   else "Faster, high and low" if t < SHOVE_AT else "Shoved off target, it recovers")
        page.wait_for_function("i => window.lamplab.sim && window.lamplab.sim.i === i", arg=i)
        page.evaluate("""([a, cap, err]) => new Promise(done => {
            const L = window.lamplab;
            L.controls.target.set(110, 150, 0);
            L.camera.position.set(110 + 1220 * Math.cos(a), 640, 1220 * Math.sin(a));
            document.getElementById('cap').textContent = cap;
            document.getElementById('err').textContent = err;
            requestAnimationFrame(() => requestAnimationFrame(done));
        })""", [a, caption, "%.1f°" % errors[i]])
        page.screenshot(path="%s/%05d.jpg" % (tmp, i), type="jpeg", quality=93)
    browser.close()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", tmp + "/%05d.jpg", "-c:v", "libx264",
                    "-crf", "19", "-preset", "slow", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(OUT)], check=True)

tail = sorted(errors[FPS * 2:])
print("saved", OUT, "| median aim error %.2f deg, 95th pct %.2f, worst %.2f" % (tail[len(tail) // 2], tail[int(len(tail) * .95)], tail[-1]), "| page errors:", problems[:3])
