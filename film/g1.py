"""Kinematic animation of the Unitree G1 (MuJoCo Menagerie model, BSD-3): planted or stepping feet by inverse
kinematics, arm and waist poses blended on top. It is choreography, not a walking controller."""
import math, pathlib
import numpy as np
import mujoco

import os
XML = pathlib.Path(os.environ.get("MENAGERIE", pathlib.Path.home() / "RoboDex/third_party/menagerie")) / "unitree_g1/g1.xml"
DT = 1 / 25
PELVIS = 0.755
ARM = ["shoulder_pitch", "shoulder_roll", "shoulder_yaw", "elbow", "wrist_roll", "wrist_pitch", "wrist_yaw"]
REST = [0.25, 0.18, 0.0, 1.22, 0.0, 0.0, 0.0]


def arms(left=None, right=None, waist=(0, 0, 0)):
    """A pose: values are for the left arm; the right arm is given the same way and mirrored here."""
    l, r = list(left or REST), list(right or REST)
    r = [r[0], -r[1], -r[2], r[3], -r[4], r[5], -r[6]]
    return np.array(l + r + list(waist), float)


#                  pitch  roll  yaw  elbow
WAVE_HI = [-0.3, 1.9, 0.6, -0.1, 0, 0, 0]
WAVE_LO = [-0.3, 1.9, -0.3, 0.5, 0, 0, 0]
POSES = {
    "rest": arms(),
    "wave_a": arms(right=WAVE_HI), "wave_b": arms(right=WAVE_LO),
    "sad": arms([0.35, 0.12, 0, 1.35, 0, 0, 0], [0.35, 0.12, 0, 1.35, 0, 0, 0], (0, 0, 0.38)),
    "talk_a": arms(right=[-0.35, 0.3, 0.1, 0.55, 0, 0, 0]),
    "talk_b": arms([-0.15, 0.3, 0.1, 0.8, 0, 0, 0], [-0.55, 0.35, -0.1, 0.35, 0, 0, 0]),
    "cheer": arms([-2.6, 0.45, 0, 0.9, 0, 0, 0], [-2.6, 0.45, 0, 0.9, 0, 0, 0], (0, 0, -0.08)),
    "stretch": arms([-2.95, 0.25, 0, 1.45, 0, 0, 0], [-2.95, 0.25, 0, 1.45, 0, 0, 0], (0, 0, -0.15)),
    "point": arms(right=[-1.2, 0.15, 0, 1.45, 0, 0, 0], waist=(0.2, 0, 0.1)),
    "show": arms([-0.7, 0.25, 0, 0.3, 1.5, 0, 0], [-0.7, 0.25, 0, 0.3, 1.5, 0, 0], (0, 0, 0.12)),
    "think": arms(right=[-0.75, 0.15, -0.5, -0.35, 0, 0, 0], waist=(0, 0.05, 0.08)),
    "sit": arms([-0.1, 0.25, 0, 0.55, 0, 0, 0], [-0.1, 0.25, 0, 0.55, 0, 0, 0]),
    "dance_a": arms([-1.6, 1.0, 0.3, 0.2, 0, 0, 0], [0.2, 0.7, 0, 0.3, 0, 0, 0], (0.25, 0.08, 0)),
    "dance_b": arms([0.2, 0.7, 0, 0.3, 0, 0, 0], [-1.6, 1.0, 0.3, 0.2, 0, 0, 0], (-0.25, -0.08, 0)),
    "dance_c": arms([-1.1, 0.5, 0.5, -0.4, 0, 0, 0], [-1.1, 0.5, 0.5, -0.4, 0, 0, 0], (0.15, 0, 0.1)),
    "dance_d": arms([-2.3, 0.9, 0, 0.6, 0, 0, 0], [-2.3, 0.9, 0, 0.6, 0, 0, 0], (-0.15, 0, -0.05)),
}


def ease(a):
    a = min(1.0, max(0.0, a))
    return a * a * (3 - 2 * a)


def rot2(yaw, x, y):
    return np.array([math.cos(yaw) * x - math.sin(yaw) * y, math.sin(yaw) * x + math.cos(yaw) * y])


class G1:
    def __init__(self, x, y, yaw):
        self.m = mujoco.MjModel.from_xml_path(str(XML))
        self.d = mujoco.MjData(self.m)
        m = self.m
        jid = lambda n: m.joint(n).id
        self.upper = [m.jnt_qposadr[jid("%s_%s_joint" % (s, j))] for s in ("left", "right") for j in ARM]
        self.upper += [m.jnt_qposadr[jid("waist_%s_joint" % a)] for a in ("yaw", "roll", "pitch")]
        self.legs = {}
        for s in ("left", "right"):
            joints = [jid("%s_%s_joint" % (s, j)) for j in ("hip_pitch", "hip_roll", "hip_yaw", "knee", "ankle_pitch", "ankle_roll")]
            self.legs[s] = (np.array([m.jnt_qposadr[j] for j in joints]), np.array([m.jnt_dofadr[j] for j in joints]),
                            m.jnt_range[joints], m.body("%s_ankle_roll_link" % s).id)
        mujoco.mj_resetData(m, self.d)
        self.d.qpos[2] = PELVIS
        for qa, _, _, _ in self.legs.values():
            self.d.qpos[qa] = [-0.2, 0, 0, 0.42, -0.22, 0]
        mujoco.mj_kinematics(m, self.d)
        self.side = {s: float(self.d.xpos[b][1]) for s, (_, _, _, b) in self.legs.items()}     # hip width
        self.ankle = float(self.d.xpos[self.legs["left"][3]][2])
        low = self._lowest()
        self.ankle -= low                                          # soles exactly on the floor
        self.x, self.y, self.yaw = x, y, yaw
        self.pose = POSES["rest"].copy()
        self.from_pose, self.to_pose, self.blend, self.blend_t = self.pose, self.pose, 1.0, 0.4
        self.path = None
        self.sit, self.sit_goal = 0.0, 0.0
        self.dance = None
        self.t = 0.0

    def _lowest(self):
        m, d = self.m, self.d
        low = 1e9
        for g in range(m.ngeom):
            if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH and "ankle_roll" in m.body(m.geom_bodyid[g]).name:
                i = m.geom_dataid[g]
                v = m.mesh_vert[m.mesh_vertadr[i]:m.mesh_vertadr[i] + m.mesh_vertnum[i]]
                low = min(low, float((v @ d.geom_xmat[g].reshape(3, 3).T + d.geom_xpos[g])[:, 2].min()))
        return low

    # ---- commands
    def to(self, name, seconds=0.5):
        self.from_pose, self.to_pose, self.blend, self.blend_t = self.pose.copy(), POSES[name], 0.0, max(0.05, seconds)

    def walk(self, x, y, end_yaw, speed=0.55):
        a = np.array([self.x, self.y]); b = np.array([x, y])
        dist = float(np.linalg.norm(b - a))
        steps = max(2, int(math.ceil(dist / 0.26)) + 1)
        self.path = dict(a=a, b=b, yaw0=self.yaw, yaw1=end_yaw, t=0.0, dur=max(1.6, dist / speed + 0.5), n=steps,
                         head=math.atan2(b[1] - a[1], b[0] - a[0]))
        return self.path["dur"]

    def head(self):
        return self.d.body("torso_link").xpos + self.d.body("torso_link").xmat.reshape(3, 3) @ np.array([0.02, 0, 0.43])

    # ---- per frame
    def _ik(self, side, pos, yaw):
        qa, va, rng, body = self.legs[side]
        m, d = self.m, self.d
        want = np.array([[math.cos(yaw), -math.sin(yaw), 0], [math.sin(yaw), math.cos(yaw), 0], [0, 0, 1]])
        jp, jr = np.zeros((3, m.nv)), np.zeros((3, m.nv))
        for _ in range(12):
            mujoco.mj_kinematics(m, d); mujoco.mj_comPos(m, d)
            have = d.xmat[body].reshape(3, 3)
            err = np.concatenate([pos - d.xpos[body], 0.5 * sum(np.cross(have[:, i], want[:, i]) for i in range(3)) * 0.5])
            if np.linalg.norm(err) < 2e-3:
                break
            mujoco.mj_jacBody(m, d, jp, jr, body)
            J = np.vstack([jp[:, va], jr[:, va] * 0.5])
            dq = J.T @ np.linalg.solve(J @ J.T + 1e-3 * np.eye(6), err)
            d.qpos[qa] = np.clip(d.qpos[qa] + dq, rng[:, 0], rng[:, 1])

    def step(self):
        self.t += DT
        m, d = self.m, self.d
        self.blend = min(1.0, self.blend + DT / self.blend_t)
        self.pose = self.from_pose + (self.to_pose - self.from_pose) * ease(self.blend)
        upper = self.pose.copy()
        sway, bob, turn = 0.0, 0.0, 0.0
        if self.dance:
            beat, start = self.dance
            k = (self.t - start) / beat
            names = ("dance_a", "dance_b", "dance_c", "dance_d")
            seq = [0, 1, 0, 1, 2, 3, 2, 3]
            i = int(k // 2)
            a, b = POSES[names[seq[i % 8]]], POSES[names[seq[(i + 1) % 8]]]
            upper = a + (b - a) * ease(((k / 2) % 1 - 0.55) / 0.45)
            sway = 0.055 * math.sin(math.pi * k / 1.0)
            bob = -0.045 * abs(math.sin(math.pi * k))
            turn = 0.14 * math.sin(math.pi * k / 4)
        feet = {}
        if self.path:
            p = self.path
            p["t"] += DT
            u = min(1.0, p["t"] / p["dur"])
            along = lambda s: p["a"] + (p["b"] - p["a"]) * min(1.0, max(0.0, s))
            # first turn towards where we are going, at the end turn to the requested heading
            face = p["yaw0"] + _wrap(p["head"] - p["yaw0"]) * ease(u / 0.18)
            face = face + _wrap(p["yaw1"] - face) * ease((u - 0.8) / 0.2)
            n = p["n"]
            phase = u * n
            k, f = int(min(phase, n - 1e-6)), phase - int(min(phase, n - 1e-6))
            for i, s in enumerate(("left", "right")):
                # each foot lands every second step, half a stride ahead of the body
                prev = [j for j in range(-1, k) if j % 2 == i]
                at = lambda j: along((j + 1.0) / (n - 0.0)) if j >= 0 else p["a"]
                start = at(prev[-1]) if prev else p["a"]
                if k % 2 == i:
                    target = at(k)
                    xy = start + (target - start) * ease(f)
                    lift = 0.075 * math.sin(math.pi * f)
                else:
                    xy, lift = start, 0.0
                if u >= 1.0:
                    xy, lift = p["b"], 0.0
                feet[s] = (xy + rot2(face, 0, self.side[s]), self.ankle + lift, face)
            mid = along(u - 0.02)
            self.x, self.y, self.yaw = float(mid[0]), float(mid[1]), face
            stance = "right" if k % 2 == 0 else "left"
            sway = self.side[stance] * 0.45 * math.sin(math.pi * f)
            bob = -0.018 * math.cos(2 * math.pi * f) - 0.02
            swing = math.sin(math.pi * phase)
            upper[0] += 0.35 * swing; upper[7] -= 0.35 * swing
            if u >= 1.0:
                self.x, self.y, self.yaw, self.path = float(p["b"][0]), float(p["b"][1]), p["yaw1"], None
        self.sit += max(-DT / 1.3, min(DT / 1.3, self.sit_goal - self.sit))
        s_ = ease(self.sit)
        yaw = self.yaw + turn
        back = -0.20 * s_                                          # the pelvis moves back over the seat
        base = np.array([self.x, self.y]) + rot2(yaw, back, sway)
        d.qpos[0:2] = base
        d.qpos[2] = PELVIS + 0.004 * math.sin(self.t * 1.7) + bob - 0.25 * s_
        d.qpos[3:7] = [math.cos(yaw / 2), 0, 0, math.sin(yaw / 2)]
        d.qpos[self.upper] = upper
        for s in ("left", "right"):
            if s in feet:
                xy, z, fy = feet[s]
            else:
                xy = np.array([self.x, self.y]) + rot2(self.yaw, 0.1 * s_, self.side[s] * (1 + 0.15 * s_))
                z, fy = self.ankle, self.yaw
            self._ik(s, np.array([xy[0], xy[1], z]), fy)
        mujoco.mj_kinematics(m, d)


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi
