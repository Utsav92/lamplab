"""CAD parts (build/meshes) + joint data (vendor/lamp.model.json) -> build/sim/lamp.xml.

Joint convention is the official simulator's: qpos = servo degrees from home (in radians), the CAD rest pose is at qpos = zero_deg.
Link masses and inertias are summed from per-part ESTIMATES in cad/parts.py; none are measured on a real lamp.
"""
import json, math, pathlib
import numpy as np
import trimesh

from kinematics import CHAIN, rest_frames

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "build/sim"
LIMIT_DEG = {"base_yaw": 150.0, "base_pitch": 90.0, "elbow_pitch": 90.0, "wrist_pitch": 100.0, "wrist_roll": 100.0}
# Ring centre and light direction at the CAD rest pose (glTF frame, metres). Filled from the built LED ring below.
BEAM_ANGLE_DEG = 45.7


def fmt(v):
    return " ".join("%.6g" % x for x in np.ravel(v))


def quat_wxyz(R):
    t = np.trace(R)
    if t > 0:
        s = math.sqrt(t + 1) * 2
        return [0.25*s, (R[2, 1]-R[1, 2])/s, (R[0, 2]-R[2, 0])/s, (R[1, 0]-R[0, 1])/s]
    i = int(np.argmax(np.diag(R))); j, k = (i+1) % 3, (i+2) % 3
    s = math.sqrt(R[i, i]-R[j, j]-R[k, k]+1) * 2; q = [0]*4
    q[1+i] = 0.25*s; q[0] = (R[k, j]-R[j, k])/s; q[1+j] = (R[j, i]+R[i, j])/s; q[1+k] = (R[k, i]+R[i, k])/s
    return q


def inertial(items):
    """items: [(mass kg, centre, box size)] in the body frame -> <inertial> element."""
    m = sum(i[0] for i in items)
    com = sum(i[0] * i[1] for i in items) / m
    I = np.zeros((3, 3))
    for mi, c, s in items:
        I += np.diag(mi / 12.0 * (np.sum(s**2) - s**2))
        d = c - com
        I += mi * (np.dot(d, d) * np.eye(3) - np.outer(d, d))
    return '<inertial pos="%s" mass="%.5g" fullinertia="%s"/>' % (
        fmt(com), m, fmt([I[0, 0], I[1, 1], I[2, 2], I[0, 1], I[0, 2], I[1, 2]]))


def main():
    (OUT / "meshes").mkdir(parents=True, exist_ok=True)
    meta = json.load(open(ROOT / "build/parts.json"))["parts"]
    frames, joints = rest_frames()
    link_frame = {"base": np.eye(4)}
    for twin, _, link in CHAIN:
        link_frame[link] = frames[twin]
    geoms = {k: [] for k in link_frame}
    masses = {k: [] for k in link_frame}
    assets = []
    centres = {}
    for part in meta:
        link = part["link"]; inv = np.linalg.inv(link_frame[link])
        z = np.load(ROOT / "build/meshes" / (part["id"] + ".npz"))
        lo, hi = np.full(3, 1e9), np.full(3, -1e9)
        for k, rgb in enumerate(z["rgb"]):
            v = z["v%d" % k] / 1000.0
            m = trimesh.Trimesh(v, z["f%d" % k], process=False)
            if len(m.faces) > 9000:
                m = m.simplify_quadric_decimation(face_count=9000)
            m.apply_transform(inv)
            lo, hi = np.minimum(lo, m.bounds[0]), np.maximum(hi, m.bounds[1])
            name = "%s_%d" % (part["id"], k)
            m.export(OUT / "meshes" / (name + ".stl"))
            assets.append('<mesh name="%s" file="%s.stl" inertia="shell"/>' % (name, name))
            geoms[link].append('<geom class="visual" name="v_%s" mesh="%s" rgba="%s 1"/>' % (name, name, fmt(rgb)))
        centres[part["id"]] = np.array(part["center"]) / 1000.0
        masses[link].append((part["mass"] / 1000.0, (lo + hi) / 2, hi - lo))
    # the optional 3 kg steel ballast disc keeps a real lamp from tipping; the sim base is bolted down
    to_link = lambda link, p: (np.linalg.inv(link_frame[link]) @ np.append(p, 1.0))[:3]
    ring = centres["led_ring"]
    a = math.radians(BEAM_ANGLE_DEG)
    beam_glb = np.array([math.cos(a), -math.sin(a), 0.0])
    beam_pos = to_link("head", ring)
    beam_dir = link_frame["head"][:3, :3].T @ beam_glb
    up_dir = link_frame["head"][:3, :3].T @ np.array([math.sin(a), math.cos(a), 0.0])
    right = np.cross(beam_dir, up_dir)

    # simple collision shapes (the visual meshes never collide)
    org = {link: link_frame[link][:3, 3] for link in link_frame}
    cap = lambda link, a_, b_, r: '<geom class="hit" name="c_%s" type="capsule" size="%g" fromto="%s %s"/>' % (link, r, fmt(to_link(link, a_)), fmt(to_link(link, b_)))
    lerp = lambda a_, b_, t: a_ + (b_ - a_) * t
    hit = {
        "base": ['<geom class="hit" name="c_base" type="cylinder" size="0.094 0.03" pos="0 0.03 0" quat="0.707107 0.707107 0 0"/>'],
        "swivel": [],
        "lower_arm": [cap("lower_arm", lerp(org["lower_arm"], org["upper_arm"], 0.22), lerp(org["lower_arm"], org["upper_arm"], 0.78), 0.016)],
        "upper_arm": [cap("upper_arm", lerp(org["upper_arm"], org["neck"], 0.22), lerp(org["upper_arm"], org["neck"], 0.72), 0.016)],
        "neck": [],
        "head": ['<geom class="hit" name="c_head" type="sphere" size="0.068" pos="%s"/>' % fmt(to_link("head", ring - 0.035 * beam_glb))],
    }
    X = ['<mujoco model="lamplab">', '<compiler angle="radian" meshdir="meshes" autolimits="true"/>',
         '<option timestep="0.004" integrator="implicitfast"/>',
         '<visual><global offwidth="1600" offheight="1200"/><headlight ambient="0.35 0.35 0.35" diffuse="0.4 0.4 0.4"/></visual>',
         '<default><default class="visual"><geom type="mesh" contype="0" conaffinity="0" group="1" mass="0"/></default>',
         '<default class="hit"><geom contype="1" conaffinity="1" group="3" rgba="1 0 0 0.3" mass="0"/></default></default>',
         '<asset>', *assets,
         '<texture name="grid" type="2d" builtin="checker" rgb1="0.19 0.2 0.23" rgb2="0.23 0.24 0.27" width="300" height="300"/>',
         '<material name="floor" texture="grid" texrepeat="8 8" texuniform="true"/>', '</asset>', '<worldbody>',
         '<light pos="0.4 -0.6 1.2" dir="-0.3 0.4 -1" diffuse="0.6 0.6 0.6"/>',
         '<geom name="floor" type="plane" size="1.2 1.2 0.05" material="floor" contype="1" conaffinity="1"/>',
         '<body name="target" mocap="true" pos="0.4 0 0.1"><geom type="sphere" size="0.022" rgba="1 0.45 0.1 1" contype="0" conaffinity="0"/></body>',
         '<body name="base" quat="0.70710678 0.70710678 0 0">', *geoms["base"], *hit["base"]]
    depth = 0
    for twin, joint, link in CHAIN:
        j = joints[twin]
        axis = [j["sign"] * v for v in j["axis"]]
        q = np.array(j["rest_quat"], float)
        x, y, zz, w = q / np.linalg.norm(q)
        lim = math.radians(LIMIT_DEG[joint])
        X.append('<body name="%s" pos="%s" quat="%s">' % (link, fmt(j["origin_m"]), fmt([w, x, y, zz])))
        X.append(inertial(masses[link]))
        X.append('<joint name="%s" type="hinge" axis="%s" ref="%.8g" range="%.8g %.8g" damping="0.12" armature="0.012" frictionloss="0.02"/>'
                 % (joint, fmt(axis), math.radians(j["zero_deg"]), -lim, lim))
        X += geoms[link] + hit[link]
        if link == "head":
            X.append('<site name="beam" pos="%s" size="0.004" rgba="1 1 0 1" zaxis="%s"/>' % (fmt(beam_pos), fmt(beam_dir)))
            X.append('<camera name="head_cam" pos="%s" xyaxes="%s %s" fovy="60"/>' % (fmt(beam_pos + 0.02 * beam_dir), fmt(right), fmt(np.cross(right, beam_dir))))
            X.append('<light name="ring_light" pos="%s" dir="%s" cutoff="40" exponent="8" diffuse="1.0 0.85 0.55" specular="0 0 0"/>' % (fmt(beam_pos + 0.02 * beam_dir), fmt(beam_dir)))
        depth += 1
    X += ['</body>'] * (depth + 1) + ['</worldbody>', '<contact>']
    for a_, b_ in (("base", "swivel"), ("base", "lower_arm"), ("lower_arm", "upper_arm"), ("upper_arm", "neck"), ("upper_arm", "head")):
        X.append('<exclude body1="%s" body2="%s"/>' % (a_, b_))
    X += ['</contact>', '<actuator>']
    for _, joint, _ in CHAIN:
        lim = math.radians(LIMIT_DEG[joint])
        X.append('<position name="act_%s" joint="%s" kp="40" kv="1.2" ctrlrange="%.8g %.8g" forcerange="-2.9 2.9"/>' % (joint, joint, -lim, lim))
    X += ['</actuator>', '</mujoco>']
    (OUT / "lamp.xml").write_text("\n".join(X) + "\n")
    print("wrote", OUT / "lamp.xml", "| link masses g:", {k: round(1000 * sum(i[0] for i in v)) for k, v in masses.items()})


if __name__ == "__main__":
    main()
