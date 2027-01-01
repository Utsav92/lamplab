"""Joint frames from the upstream digital twin's lamp.model.json (same maths as os/tools/mujoco/lamp/build_assets.py, Apache-2.0)."""
import json, math, pathlib
import numpy as np

MODEL = json.load(open(pathlib.Path(__file__).resolve().parents[1] / "vendor/lamp.model.json"))
# (name in the twin model, joint name, link name)
CHAIN = [("yaw", "base_yaw", "swivel"), ("shoulder", "base_pitch", "lower_arm"), ("elbow", "elbow_pitch", "upper_arm"),
         ("pitch", "wrist_pitch", "neck"), ("roll", "wrist_roll", "head")]


def q2m(q):
    x, y, z, w = np.array(q, float) / np.linalg.norm(q)
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                     [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])


def rest_frames():
    """4x4 bone frames (glTF Y-up, metres) at the CAD rest pose, and the joint table."""
    joints = {j["name"]: j for j in MODEL["joints"]}
    M, out = np.eye(4), {}
    for name, *_ in CHAIN:
        j = joints[name]
        step = np.eye(4); step[:3, 3] = j["origin_m"]
        r = np.eye(4); r[:3, :3] = q2m(j["rest_quat"])
        M = M @ step @ r
        out[name] = M.copy()
    return out, joints
