"""Build the complete Lamp CAD from the official assembly STEP plus the electronics it leaves out.

Outputs in ../build:  LampLab_complete.step  lamp_parts.glb  parts.json  bom.csv  meshes/<part>.npz
Geometry from the official file is used as-is; only the neck and head are turned about the wrist pitch
axis so the rest pose matches the official simulator's joint data (lamp.model.json).
"""
import csv, json, math, pathlib, sys
import numpy as np
import trimesh
from build123d import Box, Cylinder, Pos, Rot, Align
from OCP.BRep import BRep_Tool
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Compound, TopoDS_Builder
from OCP.gp import gp_Trsf, gp_Vec, gp_Ax1, gp_Pnt, gp_Dir
from OCP.STEPCAFControl import STEPCAFControl_Writer
from OCP.TDocStd import TDocStd_Document
from OCP.TCollection import TCollection_ExtendedString
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorType
from OCP.TDataStd import TDataStd_Name
from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cad"))
sys.path.insert(0, str(ROOT / "sim"))
import stepread                       # noqa: E402
from parts import P, STEPS, MODELLED  # noqa: E402
from kinematics import rest_frames    # noqa: E402

OUT = ROOT / "build"
(OUT / "meshes").mkdir(parents=True, exist_ok=True)
ORIGIN = (3021.0, 552.0, 36.0)        # where the lamp sits inside the official file

# Working frame for building: the official file's axes (Z up) moved to the origin.
# GLB / viewer frame: (x, z, -y).
def to_glb(v):
    return np.stack([v[:, 0], v[:, 2], -v[:, 1]], axis=1)

pivot = rest_frames()[0]["pitch"][:3, 3] * 1000.0     # wrist pitch joint, GLB frame
PIVOT = (float(pivot[0]), float(-pivot[2]), float(pivot[1]))
# angle that brings the LED ring centre of the CAD pose onto the simulator's rest pose
RING_CAD = (37.0, 343.0)
RING_SIM = (73.8, 275.0)
ang = lambda q: math.atan2(q[1] - pivot[1], q[0] - pivot[0])
HEAD_TURN = ang(RING_CAD) - ang(RING_SIM)             # radians, nose down
HEAD_LINKS = {"neck", "head"}


def classify(i, path):
    """Leaf index / name in the official file -> part id (indices are stable for the pinned upstream commit)."""
    s = " / ".join(path)
    if "Bus Servo Adapter" in s: return "servo_board"
    if "orange pi4" in s: return "sbc"
    if "PAM8610" in s: return "amp"
    if "RJ45 PanelMount" in s: return "rj45"
    table = {0: "swivel", 1: "lower_arm", 2: "upper_arm", 27: "servo_cap", 28: "usb_c", 29: "usb_c",
             30: "button_user", 31: "button_user", 32: "base_cap", 105: "dc_jack", 106: "thrust_bearing",
             107: "servo1", 108: "servo1", 222: "base_shell", 223: "neck", 224: "led_ring", 225: "led_ring",
             226: "servo5", 227: "servo5", 228: "shade", 229: "head_cover", 230: "bearing_elbow",
             231: "bearing_elbow", 232: "bearing_shoulder", 233: "bearing_shoulder", 234: "neck_bracket"}
    if i in table: return table[i]
    if 3 <= i <= 10: return "servo4"
    if 11 <= i <= 18: return "servo3"
    if 19 <= i <= 26: return "servo2"
    raise SystemExit("unclassified leaf %d: %s" % (i, s))


DEFAULT_COLOR = {"printed": (0.86, 0.87, 0.89), "actuator": (0.07, 0.07, 0.08), "bearing": (0.62, 0.65, 0.68),
                 "electronics": (0.12, 0.13, 0.15), "hardware": (0.5, 0.5, 0.5)}
NAMED_COLOR = {"sbc": (0.10, 0.22, 0.50), "amp": (0.55, 0.08, 0.08), "servo_board": (0.04, 0.04, 0.05)}


def tessellate(shape, tol):
    BRepMesh_IncrementalMesh(shape, tol, False, 0.5, True)
    verts, faces, n = [], [], 0
    ex = TopExp_Explorer(shape, TopAbs_FACE)
    while ex.More():
        face = TopoDS.Face_s(ex.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        ex.Next()
        if tri is None:
            continue
        t = loc.Transformation()
        pts = [tri.Node(k).Transformed(t) for k in range(1, tri.NbNodes() + 1)]
        verts += [(q.X(), q.Y(), q.Z()) for q in pts]
        flip = face.Orientation() == TopAbs_REVERSED
        for k in range(1, tri.NbTriangles() + 1):
            a, b, c = tri.Triangle(k).Get()
            faces.append((n + a - 1, n + c - 1, n + b - 1) if flip else (n + a - 1, n + b - 1, n + c - 1))
        n += tri.NbNodes()
    return np.array(verts, float), np.array(faces, int)


def moved(shape, trsf):
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()

to_origin = gp_Trsf(); to_origin.SetTranslation(gp_Vec(-ORIGIN[0], -ORIGIN[1], -ORIGIN[2]))
# rotation about the working frame's Y axis: nose (+X) down for positive angle
head_rot = gp_Trsf(); head_rot.SetRotation(gp_Ax1(gp_Pnt(*PIVOT), gp_Dir(0, 1, 0)), HEAD_TURN)

# ------------------------------------------------------------------ official parts
shapes = {pid: [] for pid in P}     # pid -> [(shape in working frame, rgb)]
doc, st, ct, leaves = stepread.leaves(ROOT / "vendor/cad/step/lamp.stp")
assert len(leaves) == 235, "upstream CAD changed: the index table in classify() needs checking"
for i, (path, lab, sh) in enumerate(leaves):
    pid = classify(i, path)
    rgb = stepread.color_of(ct, lab, sh)
    if rgb is None or (P[pid]["category"] == "printed"):
        rgb = NAMED_COLOR.get(pid, DEFAULT_COLOR[P[pid]["category"]])
    if pid == "button_user" and i == 31:
        rgb = (0.93, 0.55, 0.2)
    sh = moved(sh, to_origin)
    shapes[pid].append((sh, rgb))

# ------------------------------------------------------------------ modelled electronics
PCB, BLK, MET, GRN, RED, BLU = (0.02, 0.25, 0.14), (0.05, 0.05, 0.06), (0.7, 0.72, 0.75), (0.05, 0.4, 0.2), (0.6, 0.05, 0.05), (0.05, 0.12, 0.45)

def add(pid, solid, rgb):
    shapes[pid].append((solid.wrapped, rgb))

# head (built in the CAD pose: ring is vertical, facing +X, at x=37 z=343-36 in the working frame)
RX, RZ = 37.0, 343.0
add("camera", Pos(RX + 6, 0, RZ) * Box(1.6, 70, 14), BLK)
add("camera", Pos(RX + 10, 0, RZ) * Box(7, 12, 12), BLK)
add("camera", Pos(RX + 15, 0, RZ) * Rot(0, 90, 0) * Cylinder(4.5, 5), BLK)
add("camera", Pos(RX + 17.8, 0, RZ) * Rot(0, 90, 0) * Cylinder(2.5, 1), (0.1, 0.2, 0.45))
add("camera", Pos(RX + 8, -26, RZ) * Box(4, 9, 6), (0.9, 0.88, 0.8))

# touch pads: cast rays from the shade axis to find the inside wall, then lay a small board on it
def mesh_of(pid, tol=0.4):
    vs, fs, n = [], [], 0
    for sh, _ in shapes[pid]:
        v, f = tessellate(sh, tol)
        vs.append(v); fs.append(f + n); n += len(v)
    return trimesh.Trimesh(np.vstack(vs), np.vstack(fs), process=False)

shade_mesh = mesh_of("shade")
probe_x = RX + 9.0
for i, deg in enumerate((-48, -16, 16, 48)):
    a = math.radians(deg)
    direction = np.array([0.0, math.sin(a), math.cos(a)])
    origin = np.array([probe_x, 0.0, RZ])
    hits, _, _ = shade_mesh.ray.intersects_location([origin], [direction])
    r = min(np.linalg.norm(h - origin) for h in hits) if len(hits) else 60.0
    c = origin + direction * (r - 1.4)
    add("touch%d" % (i + 1), Pos(*c) * Rot(-deg, 0, 0) * Box(15, 11, 1.4), RED)
    add("touch%d" % (i + 1), Pos(*(c - direction * 1.4)) * Rot(-deg, 0, 0) * Box(5, 5, 1.4), BLK)

# base electronics: find free room inside the round shell, clear of everything already there
def bbox(shape):
    box = Bnd_Box(); BRepBndLib.Add_s(shape, box)
    a, b = box.CornerMin(), box.CornerMax()
    return np.array([a.X(), a.Y(), a.Z()]), np.array([b.X(), b.Y(), b.Z()])

occupied = []
for pid in ("sbc", "servo_board", "amp", "dc_jack", "usb_c", "rj45", "button_user", "servo1"):
    for sh, _ in shapes[pid]:
        lo, hi = bbox(sh)
        if np.all(hi - lo < 130):             # one stray 530 mm body in the SBC model is ignored
            occupied.append((lo, hi))
R_IN, Z_LO, Z_HI = 82.0, 14.0, 54.0
GX, GY = np.meshgrid(np.arange(-80, 81, 2.0), np.arange(-80, 81, 2.0), indexing="ij")

def free_spot(size, prefer):
    """Lowest-cost centre (x, y, z) for a box of `size` near the `prefer` point, or raise."""
    half = np.array(size, float) / 2
    lows = np.array([o[0] for o in occupied]) - 1.0
    highs = np.array([o[1] for o in occupied]) + 1.0
    inside = (np.abs(GX) + half[0]) ** 2 + (np.abs(GY) + half[1]) ** 2 <= R_IN ** 2
    best = None
    for z0 in np.arange(Z_LO, Z_HI - size[2] + 0.1, 2.0):
        free = inside.copy()
        near = (lows[:, 2] < z0 + size[2]) & (highs[:, 2] > z0)
        for lo, hi in zip(lows[near], highs[near]):
            free &= ~((GX - half[0] < hi[0]) & (GX + half[0] > lo[0]) & (GY - half[1] < hi[1]) & (GY + half[1] > lo[1]))
        if not free.any():
            continue
        cost = np.where(free, (GX - prefer[0]) ** 2 + (GY - prefer[1]) ** 2 + 4 * (z0 - prefer[2]) ** 2, np.inf)
        k = np.unravel_index(np.argmin(cost), cost.shape)
        if best is None or cost[k] < best[0]:
            best = (cost[k], np.array([GX[k], GY[k], z0 + half[2]]))
    if best is None:
        raise SystemExit("no room in the base for a %s part" % (size,))
    occupied.append((best[1] - half, best[1] + half))
    return best[1]

def speaker(pid, prefer):
    c = free_spot((30, 30, 16), prefer)
    add(pid, Pos(*c) * Cylinder(14, 12), MET)
    add(pid, Pos(c[0], c[1], c[2] + 7) * Cylinder(14, 2), BLK)
    add(pid, Pos(c[0], c[1], c[2] - 7) * Cylinder(8, 3), BLK)

speaker("speaker_l", (-25, -62, 18))
speaker("speaker_r", (-25, 62, 18))
c = free_spot((30, 26, 6), (35, -20, 16)); add("buck", Pos(*c) * Box(30, 26, 1.6), BLU); add("buck", Pos(c[0] - 6, c[1], c[2] + 2.5) * Box(9, 9, 4), (0.3, 0.3, 0.32)); add("buck", Pos(c[0] + 8, c[1], c[2] + 2) * Cylinder(4, 4), MET)
c = free_spot((45, 18, 9), (10, 62, 30)); add("usb_audio", Pos(*c) * Box(34, 18, 9), BLK); add("usb_audio", Pos(c[0] + 19, c[1], c[2]) * Box(10, 12, 4.5), MET)
c = free_spot((36, 16, 7), (-45, -30, 36)); add("mic_voice", Pos(*c) * Box(36, 16, 1.6), GRN); add("mic_voice", Pos(c[0] - 11, c[1], c[2] + 2) * Cylinder(4, 3), MET); add("mic_voice", Pos(c[0] + 11, c[1], c[2] + 2) * Cylinder(4, 3), MET)
c = free_spot((30, 30, 8), (-45, 30, 40)); add("fan", Pos(*c) * (Box(30, 30, 7) - Cylinder(13.5, 8)), BLK); add("fan", Pos(*c) * Cylinder(6, 6), BLK)
for k in range(7):
    add("fan", Pos(*c) * Rot(0, 0, k * 360 / 7) * Pos(8.5, 0, 0) * Rot(28, 0, 0) * Box(9, 4, 0.8), BLK)
c = free_spot((21, 33, 5), (40, 35, 16)); add("touch_ctrl", Pos(*c) * Box(21, 33, 1.6), PCB); add("touch_ctrl", Pos(c[0], c[1], c[2] + 1.5) * Box(5, 5, 1.2), BLK)
c = free_spot((8, 8, 9), (70, 22, 40)); add("button_reset", Pos(*c) * Box(7, 7, 5), BLK); add("button_reset", Pos(c[0], c[1], c[2] + 4) * Cylinder(2, 3), MET)
c = free_spot((9, 13, 9), (68, -26, 40)); add("mute_switch", Pos(*c) * Box(7, 13, 6), MET); add("mute_switch", Pos(c[0], c[1] - 2, c[2] + 4.5) * Box(3, 4, 4), BLK)

# ------------------------------------------------------------------ pose correction
for pid, items in shapes.items():
    if P[pid]["link"] in HEAD_LINKS:
        shapes[pid] = [(moved(s, head_rot), c) for s, c in items]

# ------------------------------------------------------------------ meshes, GLB, JSON
scene = trimesh.Scene()
meta, total_faces = [], 0
for pid, part in P.items():
    assert shapes[pid], "no geometry for " + pid
    by_color = {}
    for sh, rgb in shapes[pid]:
        v, f = tessellate(sh, 0.12)
        if len(f) == 0:
            continue
        m = trimesh.Trimesh(v, f, process=False)
        lo, hi = m.bounds
        if np.any(hi - lo > 400):             # the stray body: keep only what is near the lamp
            m.update_faces(np.all(np.linalg.norm(m.vertices[m.faces][:, :, :2], axis=2) < 110, axis=1))
            m.remove_unreferenced_vertices()
        by_color.setdefault(tuple(round(float(x), 3) for x in rgb), []).append(m)
    pieces, lo, hi = [], np.full(3, 1e9), np.full(3, -1e9)
    for k, (rgb, ms) in enumerate(sorted(by_color.items())):
        m = trimesh.util.concatenate(ms)
        m.merge_vertices()
        if len(m.faces) > 40000:
            m = m.simplify_quadric_decimation(face_count=40000)
        v = to_glb(np.asarray(m.vertices))
        m = trimesh.Trimesh(v, m.faces, process=False)
        metal = 0.85 if P[pid]["category"] == "bearing" else 0.05
        m.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
            baseColorFactor=[int(255 * rgb[0]), int(255 * rgb[1]), int(255 * rgb[2]), 255],
            metallicFactor=metal, roughnessFactor=0.55, doubleSided=True))
        scene.add_geometry(m, node_name="%s__%d" % (pid, k), geom_name="%s__%d" % (pid, k))
        pieces.append(m); lo = np.minimum(lo, m.bounds[0]); hi = np.maximum(hi, m.bounds[1])
        total_faces += len(m.faces)
    np.savez_compressed(OUT / "meshes" / (pid + ".npz"), **{("v%d" % k): m.vertices for k, m in enumerate(pieces)},
                        **{("f%d" % k): m.faces for k, m in enumerate(pieces)},
                        rgb=np.array(sorted(by_color)))
    meta.append(dict(part, modelled=pid in MODELLED, center=((lo + hi) / 2).round(1).tolist(), size=(hi - lo).round(1).tolist()))

# GLB stays in millimetres; the viewer scales it
scene.export(OUT / "lamp_parts.glb")
json.dump(dict(steps=[dict(title=t, text=x) for t, x in STEPS], parts=meta), open(OUT / "parts.json", "w"), indent=1)
with open(OUT / "bom.csv", "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(["id", "name", "category", "assembly_step", "est_mass_g", "source", "description"])
    for m in meta:
        w.writerow([m["id"], m["name"], m["category"], m["step"] + 1, m["mass"],
                    "modelled placeholder" if m["modelled"] else "official CAD", m["desc"]])

# ------------------------------------------------------------------ STEP with named parts
sdoc = TDocStd_Document(TCollection_ExtendedString("lamp"))
tool = XCAFDoc_DocumentTool.ShapeTool_s(sdoc.Main())
ctool = XCAFDoc_DocumentTool.ColorTool_s(sdoc.Main())
builder = TopoDS_Builder()
top = tool.NewShape()
TDataStd_Name.Set_s(top, TCollection_ExtendedString("LampLab complete"))
for pid, items in shapes.items():
    comp = TopoDS_Compound(); builder.MakeCompound(comp)
    for sh, _ in items:
        builder.Add(comp, sh)
    lab = tool.AddShape(comp, False)
    TDataStd_Name.Set_s(lab, TCollection_ExtendedString(pid + (" (placeholder)" if pid in MODELLED else "")))
    rgb = items[0][1]
    ctool.SetColor(lab, Quantity_Color(*[float(x) for x in rgb], Quantity_TOC_RGB), XCAFDoc_ColorType.XCAFDoc_ColorGen)
    tool.AddComponent(top, lab, TopLoc_Location())
tool.UpdateAssemblies()
wr = STEPCAFControl_Writer()
wr.Transfer(sdoc)
wr.Write(str(OUT / "LampLab_complete.step"))
print("parts %d  triangles %d  head turn %.1f deg  pivot %s" % (len(meta), total_faces, math.degrees(HEAD_TURN), [round(x, 1) for x in PIVOT]))
