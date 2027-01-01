"""Makes everything Unreal needs: meshes (lamp, Unitree G1, set pieces), textures (holograms, screens, city) and
scene.json (where it all goes and how it is lit).   ../.venv/bin/python scene.py     (after choreo.py)
"""
import json, math, pathlib, random, sys
import numpy as np
import mujoco, trimesh
from PIL import Image, ImageDraw, ImageFont, ImageFilter

FILM = pathlib.Path(__file__).resolve().parent
ROOT = FILM.parent
OUT = FILM / "out"
MESH, TEX = OUT / "mesh", OUT / "tex"
MESH.mkdir(parents=True, exist_ok=True)
TEX.mkdir(parents=True, exist_ok=True)
meta = json.load(open(OUT / "meta.json"))
frames = [json.loads(l) for l in open(OUT / "frames.jsonl")]
sizes = json.load(open(MESH / "sizes.json"))
random.seed(7)

objects, lights, textures = [], [], {}
CUBE, CYL, SPHERE, PLANE = ("/Engine/BasicShapes/%s.%s" % (n, n) for n in ("Cube", "Cylinder", "Sphere", "Plane"))


def mesh_path(name):
    return "/Game/Film/Meshes/%s/%s.%s" % (name, name, name)


def export(name, mesh, smooth=True):
    """film metres (z up, right-handed) -> glTF (y up); Unreal's importer then mirrors y, which the director expects."""
    if smooth:
        mesh = trimesh.graph.smooth_shade(mesh, angle=math.radians(35))
    mesh = mesh.copy()
    v = mesh.vertices
    normals = mesh.vertex_normals.copy()
    mesh.vertices = np.stack([v[:, 0], v[:, 2], -v[:, 1]], 1)
    mesh.vertex_normals = np.stack([normals[:, 0], normals[:, 2], -normals[:, 1]], 1)
    mesh.visual = trimesh.visual.TextureVisuals(uv=np.zeros((len(mesh.vertices), 2)))
    mesh.export(MESH / (name + ".glb"), include_normals=True)
    return mesh_path(name)


# ------------------------------------------------------------------ materials
def texpath(name):
    return "/Game/Film/Textures/%s.%s" % (name, name)


def solid(color, rough=0.5, metal=0.0, emissive=(0, 0, 0), strength=0.0):
    return {"master": "M_Surface", "vector": {"Tint": color, "Emissive": emissive},
            "scalar": {"Rough": rough, "Metal": metal, "UseTex": 0, "EmissiveStrength": strength}}


def surface(tex, tile, axes=((1, 0, 0), (0, 1, 0)), tint=(1, 1, 1), rough=1.0, metal=0.0):
    return {"master": "M_Surface", "vector": {"Tint": tint, "AxisA": axes[0], "AxisB": axes[1]},
            "scalar": {"Tile": tile, "UseTex": 1, "Rough": rough, "Metal": metal},
            "texture": {"BaseTex": texpath(tex + "_diff"), "NormTex": texpath(tex + "_nor"), "ArmTex": texpath(tex + "_arm")}}


def glow(color, strength):
    return {"master": "M_Glow", "vector": {"Color": color}, "scalar": {"Strength": strength}}


def screen(tex, strength):
    return {"master": "M_Screen", "texture": {"Tex": texpath(tex)}, "scalar": {"Strength": strength}}


def holo(tex, strength=2.2):
    return {"master": "M_Holo", "texture": {"Tex": texpath(tex)}, "vector": {"Color": (1, 1, 1)},
            "scalar": {"Strength": strength, "Opacity": 1.0}}


def add(mesh, loc=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0), mat=None, tag=None, shadow=True):
    o = dict(mesh=mesh, loc=[float(v) for v in loc], scale=[float(v) for v in scale], rot=[float(v) for v in rot], shadow=shadow)
    if mat:
        o["mat"] = mat
    if tag:
        o["tag"] = tag
    objects.append(o)
    return o


def box(x, y, z, w, d, h, mat, **kw):
    add(CUBE, (x, y, z), (w, d, h), mat=mat, **kw)


_rounded = {}


def rbox(x, y, z, w, d, h, r, mat, yaw=0, **kw):
    key = (round(w, 3), round(d, 3), round(h, 3), round(r, 3))
    if key not in _rounded:
        ball = trimesh.creation.icosphere(subdivisions=2, radius=r).vertices
        pts = np.concatenate([ball + np.array([sx * (w / 2 - r), sy * (d / 2 - r), sz * (h / 2 - r)])
                              for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])
        _rounded[key] = export("rbox%d" % len(_rounded), trimesh.convex.convex_hull(pts))
    add(_rounded[key], (x, y, z), rot=(0, yaw, 0), mat=mat, **kw)


def cyl(x, y, z, r, h, mat, **kw):
    add(CYL, (x, y, z), (2 * r, 2 * r, h), mat=mat, **kw)


def light(kind, loc, color, intensity, radius, tag="", rot=(0, 0, 0), shadow=False, fog=0.25, **kw):
    lights.append(dict(type=kind, loc=loc, color=color, intensity=intensity, radius=radius, tag=tag, rot=rot,
                       shadow=shadow, fog=fog, **kw))


def aim(a, b):
    """[pitch, yaw, roll] in film coordinates that points from a to b."""
    d = np.array(b, float) - np.array(a, float)
    return (math.degrees(math.atan2(d[2], math.hypot(d[0], d[1]))), math.degrees(math.atan2(d[1], d[0])), 0)


# ------------------------------------------------------------------ textures
def font(size, weight="Regular"):
    f = ImageFont.truetype("/System/Library/Fonts/SFNS.ttf", size)
    try:
        f.set_variation_by_name(weight)
    except (OSError, ValueError):
        pass
    return f


def save_tex(name, im):
    im.save(TEX / (name + ".png"))
    textures[name] = str(TEX / (name + ".png"))


def panel(name, title, rows, accent=(80, 220, 255), big=None):
    W, H = 1024, 640
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((6, 6, W - 6, H - 6), 46, fill=(6, 16, 30, 214), outline=accent + (255,), width=4)
    d.rounded_rectangle((46, 52, 58, 112), 6, fill=accent + (255,))
    d.text((82, 50), title, font=font(52, "Semibold"), fill=(255, 255, 255, 255))
    y = 156
    if big:
        d.text((48, y), big[0], font=font(120, "Bold"), fill=accent + (255,))
        y += 160
    for row in rows:
        text, color, size = row if isinstance(row, tuple) else (row, (222, 236, 250), 42)
        d.text((50, y), text, font=font(size), fill=color + (255,))
        y += int(size * 1.55)
    save_tex(name, im)


def make_textures():
    panel("P_recognise", "Recognised", [("Unitree G1", (130, 255, 190), 92), ("Humanoid robot", (222, 236, 250), 48),
                                        ("A new face at the desk", (150, 180, 210), 38), ("Say hello", (222, 236, 250), 38)], (90, 255, 180))
    red, green = (255, 120, 110), (130, 255, 180)
    panel("P_worksheet", "Desk tutor", [("Solve:   3x + 5 = 20", (255, 255, 255), 58), ("Step 1:   3x = 20 + 5", red, 58),
                                        ("Step 2:   3x = 25", (222, 236, 250), 58), ("Step 3:   x = 25 / 3", (222, 236, 250), 58),
                                        ("Check the sign in step 1", (255, 200, 90), 42)], (255, 200, 90))
    panel("P_language", "Language tutor", [("good morning", (150, 180, 210), 44), ("bonjour", (255, 255, 255), 110),
                                           ("bon · JOOR", (222, 236, 250), 48), ("Pronunciation practice", green, 40)], (150, 230, 255))
    panel("P_wellbeing", "Wellbeing", [("Sitting for 45 min", (222, 236, 250), 48), ("Stretch break", (255, 190, 90), 84),
                                       ("Next: sip of water in 12 min", (150, 180, 210), 38),
                                       ("Rest your eyes · Comfort break · Wind down", (150, 180, 210), 34)], (255, 190, 90))
    panel("P_air", "Room air", [("Fine dust  180 µg/m³", red, 54), ("CO₂  650 ppm", (222, 236, 250), 46),
                                ("22.5 °C  ·  45 % humidity", (222, 236, 250), 46), ("Also: stuffy air · dusty air", (150, 180, 210), 36)],
          (255, 80, 70), big=("SMOKE",))
    panel("P_home", "Home", [("Doorbell: someone is at the door", (255, 190, 90), 42), ("Living room light ......... on", green, 44),
                             ("Thermostat .................. 21 °C", (222, 236, 250), 44), ("Blinds ......................... open", (222, 236, 250), 44),
                             ("Washer · door · water leak · baby", (150, 180, 210), 34), ("Home Assistant ready", (150, 180, 210), 34)])
    panel("P_agents", "Your agents", [("✓  Claude Code: all tests pass", green, 46), ("●  Codex: building…", (222, 236, 250), 42),
                                      ("Company knowledge", (255, 255, 255), 46), ("Leave policy: 24 days a year,", (222, 236, 250), 40),
                                      ("request two weeks ahead", (222, 236, 250), 40)], (170, 150, 255))
    # monitor screens: code and a waveform
    for name, hue in (("screen_code", 0), ("screen_dash", 1)):
        im = Image.new("RGB", (1280, 720), (8, 11, 20))
        d = ImageDraw.Draw(im)
        if hue == 0:
            cols = [(110, 200, 255), (190, 140, 255), (130, 230, 170), (220, 220, 230), (255, 180, 110)]
            for i in range(30):
                x = 60 + random.choice([0, 40, 40, 80, 120])
                d.text((18, 24 + i * 23), "%2d" % (i + 1), font=font(17), fill=(70, 80, 105))
                for _ in range(random.randint(1, 5)):
                    w = random.randint(30, 170)
                    d.rounded_rectangle((x, 28 + i * 23, x + w, 40 + i * 23), 5, fill=random.choice(cols))
                    x += w + 14
        else:
            d.text((50, 40), "lamp · live", font=font(46, "Semibold"), fill=(230, 240, 255))
            for k, col in enumerate([(80, 220, 255), (255, 90, 190), (130, 255, 180)]):
                pts = [(50 + i * 12, 220 + k * 160 + 55 * math.sin(i * 0.13 + k) * math.sin(i * 0.037 + k * 2)) for i in range(98)]
                d.line(pts, fill=col, width=5)
        save_tex(name, im)
    # building windows and the sky behind them
    for k in range(3):
        im = Image.new("RGB", (512, 1024), (5, 7, 14))
        d = ImageDraw.Draw(im)
        tone = [(255, 190, 110), (120, 200, 255), (230, 120, 255)][k]
        for y in range(10, 1020, 30):
            row = random.random()
            for x in range(12, 500, 34):
                if random.random() < (0.55 if row > 0.3 else 0.08):
                    s = random.uniform(0.25, 1.0)
                    d.rectangle((x, y, x + 20, y + 16), fill=tuple(int(c * s) for c in tone))
        save_tex("city%d" % k, im)
    im = Image.new("RGB", (2048, 1024))
    d = ImageDraw.Draw(im)
    for y in range(1024):
        t = y / 1023
        d.line((0, y, 2048, y), fill=(int(6 + 70 * t ** 3), int(8 + 22 * t ** 2), int(24 + 80 * t ** 2)))
    for _ in range(900):
        x, y, s = random.randrange(2048), random.randrange(600), random.randint(60, 220)
        d.point((x, y), fill=(s, s, s))
    d.ellipse((1180, 150, 1330, 300), fill=(225, 235, 255))
    save_tex("sky", im.filter(ImageFilter.GaussianBlur(0.6)))


# ------------------------------------------------------------------ the two robots
def robot_meshes():
    colours = {}

    def bodies(model, data, prefix, only=None):
        groups = {}
        for g in range(model.ngeom):
            if model.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH or model.geom_contype[g] or model.geom_conaffinity[g]:
                continue
            body = model.body(model.geom_bodyid[g]).name
            i = model.geom_dataid[g]
            v = model.mesh_vert[model.mesh_vertadr[i]:model.mesh_vertadr[i] + model.mesh_vertnum[i]]
            f = model.mesh_face[model.mesh_faceadr[i]:model.mesh_faceadr[i] + model.mesh_facenum[i]]
            R = np.zeros(9)
            mujoco.mju_quat2Mat(R, model.geom_quat[g])
            v = v @ R.reshape(3, 3).T + model.geom_pos[g]
            mat = model.geom_matid[g]
            rgba = model.mat_rgba[mat] if mat >= 0 else model.geom_rgba[g]
            groups.setdefault((body, tuple(np.round(rgba[:3], 2))), []).append(trimesh.Trimesh(v, f, process=True))
        for n, ((body, rgb), parts) in enumerate(sorted(groups.items())):
            name = "%s_%03d" % (prefix, n)
            path = export(name, trimesh.util.concatenate(parts))
            lum, sat = float(np.mean(rgb)), max(rgb) - min(rgb)
            if prefix == "g1":
                mat = solid((0.55, 0.57, 0.62), 0.28, 0.95) if lum > 0.45 else solid((0.018, 0.019, 0.022), 0.22, 0.35)
            elif lum > 0.75 and sat < 0.15:
                mat = solid((0.78, 0.77, 0.74), 0.36)                       # the printed shells: soft white
            elif sat < 0.08 and lum > 0.3:
                mat = solid(tuple(float(c) for c in rgb), 0.3, 0.9)         # bare metal
            else:
                mat = solid(tuple(float(c) ** 1.6 for c in rgb), 0.4, 0.2 if sat < 0.1 else 0.0)
            add(path, mat=mat, tag="%s:%s" % ("g1" if prefix == "g1" else "lamp", body))

    lm = mujoco.MjModel.from_xml_path(str(ROOT / "build/sim/lamp.xml"))
    bodies(lm, None, "lamp")
    sys.path.insert(0, str(FILM))
    import g1
    bodies(mujoco.MjModel.from_xml_path(str(g1.XML)), None, "g1")


# ------------------------------------------------------------------ the living hall
def hall():
    X, Z = ((1, 0, 0), (0, 0, 1)), ((0, 1, 0), (0, 0, 1))          # texture axes for walls facing y and x
    wall = surface("grey_plaster", 1.6, X, (0.16, 0.175, 0.21))
    feature = surface("concrete_wall_006", 2.0, X, (0.17, 0.18, 0.22))
    side = surface("grey_plaster", 1.6, Z, (0.16, 0.175, 0.21))
    box(0, 0, -0.05, 7.2, 6.2, 0.1, surface("herringbone_parquet", 1.5, tint=(0.42, 0.36, 0.34), rough=0.55))
    box(0, 0, 3.25, 7.2, 6.2, 0.1, solid((0.03, 0.033, 0.04), 0.9))
    box(0, -3.05, 1.6, 7.2, 0.1, 3.2, wall)
    # back wall around the window x -2.4..1.3, z 1.02..2.75
    box(-2.95, 3.05, 1.6, 1.1, 0.1, 3.2, feature)
    box(2.4, 3.05, 1.6, 2.2, 0.1, 3.2, feature)
    box(-0.55, 3.05, 0.51, 3.7, 0.1, 1.02, feature)
    box(-0.55, 3.05, 2.975, 3.7, 0.1, 0.45, feature)
    frame = solid((0.015, 0.016, 0.02), 0.3, 0.8)
    for x in (-2.4, -1.17, 0.07, 1.3):
        box(x, 3.0, 1.885, 0.045, 0.08, 1.73, frame)
    for z in (1.02, 2.75):
        box(-0.55, 3.0, z, 3.75, 0.1, 0.05, frame)
    # side walls; the right one has the doorway y -0.25..0.75
    box(-3.55, 0, 1.6, 0.1, 6.2, 3.2, side)
    box(3.55, -1.65, 1.6, 0.1, 2.8, 3.2, side)
    box(3.55, 1.9, 1.6, 0.1, 2.3, 3.2, side)
    box(3.55, 0.25, 2.75, 0.1, 1.0, 0.9, side)
    for y in (-0.27, 0.77):
        box(3.49, y, 1.15, 0.05, 0.05, 2.3, glow((0.05, 0.6, 1.0), 3))
    box(3.49, 0.25, 2.31, 0.05, 1.09, 0.05, glow((0.05, 0.6, 1.0), 3))
    box(4.4, 0.25, 1.6, 0.1, 2.4, 3.2, solid((0.02, 0.025, 0.045), 0.7))
    box(4.0, 0.25, -0.05, 1.0, 1.4, 0.1, solid((0.05, 0.05, 0.06), 0.4))
    # sci-fi light lines
    for i, (x, y, z, w, d, h) in enumerate([(0, 2.98, 3.14, 6.9, 0.02, 0.025), (-3.48, 0, 3.14, 0.02, 5.9, 0.025),
                                            (3.48, 0, 3.14, 0.02, 5.9, 0.025), (0, 2.985, 0.05, 6.9, 0.02, 0.02),
                                            (-3.485, 1.3, 1.6, 0.02, 0.025, 2.9), (2.55, 2.98, 1.6, 0.025, 0.02, 2.9)]):
        add(CUBE, (x, y, z), (w, d, h), mat=glow((0.03, 0.55, 1.0), 3), tag="neon", shadow=False)

    # ---- the city outside
    add(PLANE, (-0.5, 9.8, 2.6), (19, 8, 1), rot=(0, 0, 90), mat=screen("sky", 0.9), shadow=False)
    for i in range(46):
        x = -7.5 + i * 0.33 + random.uniform(-0.15, 0.15)
        y = random.uniform(5.2, 8.8)
        w, h = random.uniform(0.3, 0.75), random.uniform(1.2, 3.4)
        z = h / 2 - 0.3
        add(CUBE, (x, y, z), (w, 0.35, h), mat=solid((0.01, 0.012, 0.02), 0.6), shadow=False)
        add(PLANE, (x, y - 0.18, z), (w * 0.92, h * 0.97, 1), rot=(0, 0, 90), mat=screen("city%d" % (i % 3), random.uniform(1.2, 2.6)), shadow=False)
    for i in range(12):
        add(CUBE, (0, 6, 1), (0.16, 0.05, 0.022), mat=glow((1.0, 0.25, 0.1) if i % 3 == 0 else (0.2, 0.7, 1.0), 14), tag="traffic", shadow=False)

    # ---- the computer desk
    wood = surface("smoked_walnut_veneer", 0.9, tint=(0.75, 0.66, 0.6), rough=0.5)
    steel = solid((0.04, 0.042, 0.048), 0.3, 0.95)
    rbox(0.15, 2.28, 0.722, 2.2, 1.0, 0.056, 0.014, wood)
    for x in (-0.86, 1.16):
        for y in (1.86, 2.70):
            box(x, y, 0.35, 0.05, 0.05, 0.69, steel)
        box(x, 2.28, 0.02, 0.05, 0.9, 0.04, steel)
    add(CUBE, (0.15, 1.795, 0.695), (2.0, 0.008, 0.006), mat=glow((0.03, 0.55, 1.0), 4), tag="neon", shadow=False)
    dark = solid((0.008, 0.009, 0.012), 0.25, 0.4)
    for x, y, yaw, tex in ((-0.02, 2.67, 0, "screen_code"), (-0.66, 2.54, 25, "screen_dash")):
        rbox(x, y, 1.09, 0.62, 0.025, 0.36, 0.008, dark, yaw=yaw)
        a = math.radians(yaw)
        add(PLANE, (x + 0.015 * math.sin(a), y - 0.015 * math.cos(a), 1.09), (0.595, 0.335, 1), rot=(0, yaw, 90),
            mat=screen(tex, 0.85), shadow=False)
        cyl(x, y + 0.02, 0.84, 0.016, 0.18, steel)
        rbox(x, y + 0.02, 0.755, 0.2, 0.14, 0.012, 0.004, steel, yaw=yaw)
    spots = meta["spots"]
    k = spots["keyboard"]
    rbox(-0.12, 2.02, 0.762, 0.44, 0.15, 0.022, 0.008, dark)
    for i in range(12):
        for j in range(4):
            rbox(-0.307 + i * 0.034, 1.973 + j * 0.032, 0.777, 0.026, 0.024, 0.01, 0.004, solid((0.03, 0.032, 0.04), 0.5))
    add(CUBE, (-0.12, 1.944, 0.764), (0.42, 0.006, 0.006), mat=glow((0.6, 0.1, 1.0), 4), tag="neon", shadow=False)
    rbox(0.2, 2.02, 0.768, 0.065, 0.11, 0.032, 0.015, dark)
    x, y, _ = spots["book"]
    rbox(x, y, 0.765, 0.15, 0.2, 0.028, 0.004, solid((0.16, 0.02, 0.025), 0.55), yaw=20)
    rbox(x, y, 0.783, 0.14, 0.19, 0.008, 0.002, solid((0.75, 0.7, 0.6), 0.8), yaw=20)
    x, y, _ = spots["mug"]
    cyl(x, y, 0.80, 0.042, 0.1, solid((0.7, 0.68, 0.64), 0.18))
    cyl(x, y, 0.851, 0.036, 0.002, solid((0.05, 0.02, 0.008), 0.1))
    x, y, _ = spots["phone"]
    rbox(x, y, 0.756, 0.075, 0.155, 0.01, 0.004, dark, yaw=35)
    x, y, _ = spots["keys"]
    brass = solid((0.75, 0.52, 0.16), 0.25, 1.0)
    ring = trimesh.creation.torus(major_radius=0.022, minor_radius=0.004)
    add(export("keyring", ring), (x, y, 0.755), mat=brass)
    for a in (0.3, -0.5):
        rbox(x + 0.045 * math.cos(a), y + 0.045 * math.sin(a), 0.754, 0.055, 0.012, 0.006, 0.002, brass, yaw=math.degrees(a))
    x, y, _ = spots["page"]
    rbox(x, y, 0.752, 0.15, 0.2, 0.003, 0.001, solid((0.82, 0.81, 0.76), 0.85), yaw=-25)

    # ---- living room
    fabric = surface("fabric_pattern_07", 0.7, tint=(0.11, 0.12, 0.17), rough=1.0)
    box(-1.75, 0.35, 0.006, 2.0, 2.4, 0.012, fabric)
    model = lambda name, loc, yaw, s=1.0: add(mesh_path("PH_" + name), loc, (s, s, s), (0, yaw, 0))
    model("sofa_02", (-3.02, 0.4, 0), 90, 1.15)
    model("modern_coffee_table_01", (-1.75, 0.4, 0), 0)
    model("mid_century_lounge_chair", (-2.3, 2.0, 0), 35, 0.85)
    model("modern_wooden_cabinet", (-2.3, 2.72, 0), 0, 0.8)
    model("ceramic_vase_01", (-2.95, 2.72, 0.545), 0)
    model("potted_plant_04", (-1.75, 2.72, 0.545), 0)
    model("gaming_console", (-2.35, 2.72, 0.545), 0)
    model("potted_plant_01", (3.0, 2.55, 0), 0, 1.25)
    model("potted_plant_02", (-3.0, -1.3, 0), 0, 1.1)
    model("steel_frame_shelves_01", (3.2, 1.85, 0), -90, 0.1)
    for i, z in enumerate((0.62, 1.12, 1.62)):
        model("book_encyclopedia_set_01", (3.2, 1.85 + (i - 1) * 0.12, z), -90, 0.8)
    model("potted_plant_04", (-1.7, 0.75, 0.39), 0)
    model("book_encyclopedia_set_01", (-1.75, 0.15, 0.39), 100, 0.6)
    model("side_table_01", (-3.05, 1.65, 0), 90)
    # floor lamp: the "living room light" the lamp can switch on
    cyl(-3.0, 1.65, 0.555, 0.11, 0.02, steel)
    cyl(-3.0, 1.65, 1.1, 0.012, 1.1, steel)
    add(SPHERE, (-3.0, 1.65, 1.7), (0.26, 0.26, 0.2), mat=glow((1.0, 0.55, 0.2), 1.2), shadow=False)
    # a picture of light on the side wall
    for i in range(5):
        add(CUBE, (-3.49, -0.35 + i * 0.3, 1.75 + 0.12 * math.sin(i * 1.7)), (0.01, 0.03, 0.55 + 0.25 * math.sin(i * 2.3)),
            mat=glow((1.0, 0.1, 0.55), 2), tag="neon", shadow=False)

    # ---- the pod seat that appears for the stretch break
    hx, hy = meta["home"]
    f = meta["face"]
    sx, sy = hx - 0.2 * math.cos(f), hy - 0.2 * math.sin(f)
    cyl(sx, sy, 0.42, 0.19, 0.07, solid((0.02, 0.022, 0.03), 0.3, 0.5), tag="stool")
    cyl(sx, sy, 0.381, 0.2, 0.012, glow((0.03, 0.6, 1.0), 6), tag="stool")
    cyl(sx, sy, 0.19, 0.035, 0.37, steel, tag="stool")
    cyl(sx, sy, 0.01, 0.17, 0.02, steel, tag="stool")

    # floor ring shown around the robot when it is recognised
    halo = trimesh.creation.torus(major_radius=0.4, minor_radius=0.006)
    add(export("halo", halo), (hx, hy, 0.02), mat=glow((0.05, 1.0, 0.5), 6), tag="panel:recognise", shadow=False)
    add(export("halo2", trimesh.creation.torus(major_radius=0.3, minor_radius=0.003)), (hx, hy, 1.33),
        mat=glow((0.05, 1.0, 0.5), 4), tag="panel:recognise", shadow=False)

    # dust in the air
    for _ in range(220):
        add(SPHERE, (random.uniform(-2, 2.6), random.uniform(-0.6, 2.6), random.uniform(0.5, 2.5)), (0.0028,) * 3,
            mat=glow((0.35, 0.6, 1.0), 1.4), shadow=False)


def holograms():
    """Each panel is hung where the camera of its chapter sees it, facing that camera."""
    spans = {}
    for i, f in enumerate(frames):
        for name in f["panels"]:
            spans.setdefault(name, []).append(i)
    # name: (across the frame -1..1, up the frame -1..1, distance from camera as a fraction, width as a fraction)
    place = {"recognise": (-0.52, 0.22, 1.0, 0.36), "worksheet": (-0.02, 0.36, 1.0, 0.40), "language": (-0.5, 0.22, 1.0, 0.34),
             "wellbeing": (-0.52, 0.2, 0.9, 0.34), "air": (-0.52, 0.24, 1.0, 0.34), "home": (0.52, 0.26, 0.9, 0.33),
             "agents": (-0.52, 0.2, 1.0, 0.34)}
    for name, idx in spans.items():
        cam = frames[idx[len(idx) // 2]]["cam"]
        eye, at, fov = np.array(cam[:3]), np.array(cam[3:6]), math.radians(cam[6])
        fwd = at - eye
        dist = np.linalg.norm(fwd)
        fwd /= dist
        right = np.cross(fwd, [0, 0, 1]); right /= np.linalg.norm(right)
        up = np.cross(right, fwd)
        sx, sy, k, wf = place[name]
        d = dist * k
        half = d * math.tan(fov / 2)
        p = eye + fwd * d + right * sx * half + up * sy * half * 9 / 16 * 1.4
        w = 2 * half * wf
        back = eye - p
        yaw = math.degrees(math.atan2(back[1], back[0])) + 90
        pitch = math.degrees(math.atan2(back[2], math.hypot(back[0], back[1])))
        add(PLANE, p, (w, w * 0.625, 1), rot=(0, yaw, 90 - pitch), mat=holo("P_" + name, 1.15), tag="panel:" + name, shadow=False)


def lighting():
    light("rect", [-0.3, 0.9, 3.05], [1.0, 0.82, 0.66], 22, 7, "room", rot=(-90, 0, 0), shadow=True, width=1.6, height=1.2)
    light("rect", [0.3, -2.6, 2.0], [0.55, 0.68, 1.0], 6, 7, "room", rot=aim((0.3, -2.6, 2.0), (0.5, 2, 0.9)), width=2, height=1)
    light("rect", [-0.55, 3.35, 1.9], [0.28, 0.45, 1.0], 14, 7, "", rot=aim((-0.55, 3.35, 1.9), (0.3, 1.0, 0.4)), shadow=True,
          fog=0.8, width=3.4, height=1.5)
    light("rect", [-0.05, 2.6, 1.1], [0.45, 0.65, 1.0], 0.7, 2.5, "", rot=(-10, -90, 0), width=0.6, height=0.32)
    # the robot's rim light and a soft key on the lamp
    light("spot", [2.6, 2.75, 2.4], [0.3, 0.75, 1.0], 26, 5, "", rot=aim((2.6, 2.75, 2.4), (1.7, 1.6, 0.9)), shadow=True, outer=34)
    light("spot", [1.9, -0.2, 2.5], [1.0, 0.9, 0.8], 24, 6, "room", rot=aim((1.9, -0.2, 2.5), (1.4, 1.8, 0.8)), shadow=True, outer=30)
    light("spot", [-0.6, 0.9, 2.3], [1.0, 0.88, 0.75], 5, 4, "", rot=aim((-0.6, 0.9, 2.3), (0.55, 2.35, 0.9)), shadow=True, outer=20)
    # neon spill
    light("point", [-3.0, 1.3, 1.6], [1.0, 0.12, 0.6], 2.5, 3.5, "")
    light("point", [2.9, 2.6, 1.8], [0.08, 0.5, 1.0], 2.5, 3.5, "")
    light("point", [0.15, 2.05, 0.3], [0.1, 0.45, 1.0], 0.8, 1.6, "")
    light("point", [4.0, 0.25, 2.2], [0.2, 0.5, 1.0], 8, 4, "", fog=1.5)
    light("point", [-3.0, 1.65, 1.62], [1.0, 0.6, 0.28], 26, 6, "floor", shadow=True)
    # the lamp's own light (colour and strength follow the simulated LED ring)
    light("spot", [0.6, 2.3, 1.0], [1, 0.8, 0.6], 9, 4, "ring", shadow=True, fog=2.2, outer=46)
    light("point", [0.6, 2.3, 1.0], [1, 0.8, 0.6], 0.7, 2.5, "ringfill", fog=0.6)
    light("point", [-1.0, 1.4, 2.3], [1.0, 0.03, 0.01], 16, 6, "alarm", fog=1.5)
    light("point", [2.2, 1.2, 2.3], [1.0, 0.03, 0.01], 16, 6, "alarm", fog=1.5)
    for i in range(4):
        light("spot", [-1.2 + i * 0.95, 0.9, 3.0], [1, 0, 1], 45, 6, "disco%d" % i, fog=2.5, outer=16)


def main():
    make_textures()
    robot_meshes()
    hall()
    lighting()
    leds = [dict(mesh=SPHERE, loc=[0, 0, -5], scale=[0.0062] * 3, rot=[0, 0, 0], mat=glow((1, 1, 1), 1), shadow=False)
            for _ in range(32)]
    scene = dict(objects=objects, lights=lights, leds=leds, g1_bodies=meta["g1_bodies"], lamp_links=meta["lamp_links"],
                 post=dict(exposure=0.0, bloom=0.7))
    json.dump(scene, open(OUT / "scene.json", "w"))
    # what the Unreal import step has to bring in
    tex = dict(textures)
    for d in (FILM / "assets/textures").iterdir():
        for kind in ("diff", "nor", "arm"):
            tex["%s_%s" % (d.name, kind)] = str(d / (kind + ".jpg"))
    json.dump(dict(textures=tex, meshes={p.stem: str(p) for p in MESH.glob("*.glb")}), open(OUT / "import.json", "w"))
    print(len(objects), "objects", len(lights), "lights", len(tex), "textures", len(list(MESH.glob("*.glb"))), "meshes")


main()
