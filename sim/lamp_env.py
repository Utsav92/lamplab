"""Gymnasium environment for the lamp. Two tasks:

  look   aim the lamp's light (and head camera) at the orange ball
  reach  bring the spot 10 cm in front of the LED ring (just outside the shade) to the orange ball

Action: 5 numbers in [-1, 1], the change of each servo's position goal per 40 ms (at most the STS3215's 250 deg/s).
The same class drives training and the interactive app, so what you play with is what was trained.
"""
import math, pathlib
import numpy as np
import mujoco
import gymnasium as gym

ROOT = pathlib.Path(__file__).resolve().parents[1]
XML = ROOT / "build/sim/lamp.xml"
JOINTS = ["base_yaw", "base_pitch", "elbow_pitch", "wrist_pitch", "wrist_roll"]
CONTROL_DT = 0.04
SUBSTEPS = 10
MAX_STEP = math.radians(250.0) * CONTROL_DT
TIP = 0.10   # reach point, metres along the light from the ring centre
OBS_SIZE = 5 + 5 + 5 + 5 + 3 + 3 + 3 + 3 + 2


class LampEnv(gym.Env):
    def __init__(self, task="look", randomize=True, episode_steps=150):
        assert task in ("look", "reach")
        self.task, self.randomize, self.episode_steps = task, randomize, episode_steps
        self.model = mujoco.MjModel.from_xml_path(str(XML))
        self.data = mujoco.MjData(self.model)
        m = self.model
        self.qadr = np.array([m.joint(j).qposadr[0] for j in JOINTS])
        self.vadr = np.array([m.joint(j).dofadr[0] for j in JOINTS])
        self.aid = np.array([m.actuator("act_" + j).id for j in JOINTS])
        self.lo = np.array([m.joint(j).range[0] for j in JOINTS])
        self.hi = np.array([m.joint(j).range[1] for j in JOINTS])
        self.site = m.site("beam").id
        self.mocap = m.body("target").mocapid[0]
        self.base_gain = m.actuator_gainprm[:, 0].copy()
        self.base_bias = m.actuator_biasprm[:, 1:3].copy()
        self.base_mass, self.base_inertia = m.body_mass.copy(), m.body_inertia.copy()
        self.observation_space = gym.spaces.Box(-np.inf, np.inf, (OBS_SIZE,), np.float32)
        self.action_space = gym.spaces.Box(-1.0, 1.0, (5,), np.float32)
        self.cmd = np.zeros(5); self.prev = np.zeros(5); self.t = 0
        self.target = np.array([0.4, 0.0, 0.1]); self.target_vel = np.zeros(3)

    # ---- helpers
    def beam(self):
        return self.data.site_xpos[self.site].copy(), self.data.site_xmat[self.site].reshape(3, 3)[:, 2].copy()

    def point(self):
        """The part of the head each task is measured from."""
        pos, axis = self.beam()
        return (pos + TIP * axis if self.task == "reach" else pos), axis

    def set_target(self, pos):
        self.target = np.array(pos, float)
        self.data.mocap_pos[self.mocap] = self.target

    def metrics(self):
        """(aim error in radians, distance in metres) of the current state."""
        pos, axis = self.point()
        d = self.target - pos
        dist = float(np.linalg.norm(d))
        ang = float(np.arccos(np.clip(np.dot(axis, d / max(dist, 1e-9)), -1, 1)))
        return ang, dist

    def colliding(self):
        return self.data.ncon > 0

    def _free_pose(self, rng, spread):
        """A random joint pose with nothing touching."""
        for _ in range(200):
            q = rng.uniform(self.lo, self.hi) * spread
            self.data.qpos[self.qadr] = q
            mujoco.mj_forward(self.model, self.data)
            if not self.colliding() and self.beam()[0][2] > 0.11:
                return q
        return np.zeros(5)

    def sample_target(self, rng):
        if self.task == "look":
            r, th = rng.uniform(0.25, 0.75), rng.uniform(-2.3, 2.3)
            return np.array([r * math.cos(th), r * math.sin(th), rng.uniform(0.02, 0.55)])
        saved = self.data.qpos.copy()
        while True:                       # any place the head can actually get to
            self._free_pose(rng, np.array([0.85, 0.9, 0.9, 0.9, 0.3]))
            pos = self.point()[0]
            if pos[2] > 0.05:
                break
        self.data.qpos[:] = saved
        mujoco.mj_forward(self.model, self.data)
        return pos

    def obs(self):
        d = self.data
        pos, axis = self.point()
        rel = self.target - pos
        dist = np.linalg.norm(rel)
        unit = rel / max(dist, 1e-9)
        o = np.concatenate([d.qpos[self.qadr] / math.pi, d.qvel[self.vadr] / 4.0, (self.cmd - d.qpos[self.qadr]) * 4.0, self.prev,
                            self.target * 2.0, pos * 3.0, axis, unit, [dist * 2.0, float(np.dot(axis, unit))]])
        if self.randomize:
            o = o + self.np_random.normal(0, 0.003, o.shape)
        return o.astype(np.float32)

    # ---- gym API
    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        rng, m = self.np_random, self.model
        mujoco.mj_resetData(m, self.data)
        if self.randomize:
            k = rng.uniform(0.75, 1.25, len(self.aid))
            m.actuator_gainprm[:, 0] = self.base_gain * k
            m.actuator_biasprm[:, 1] = self.base_bias[:, 0] * k
            m.actuator_biasprm[:, 2] = self.base_bias[:, 1] * rng.uniform(0.7, 1.3, len(self.aid))
            s = rng.uniform(0.85, 1.15, m.nbody)
            m.body_mass[:] = self.base_mass * s
            m.body_inertia[:] = self.base_inertia * s[:, None]
            mujoco.mj_setConst(m, self.data)
            mujoco.mj_resetData(m, self.data)
        q = self._free_pose(rng, 0.6)
        self.data.qpos[self.qadr] = q
        self.cmd = q.copy(); self.prev = np.zeros(5); self.t = 0
        self.data.ctrl[self.aid] = q
        self.set_target(self.sample_target(rng))
        moving = self.task == "look" and rng.random() < 0.4
        self.target_vel = rng.uniform(-0.12, 0.12, 3) * [1, 1, 0.5] if moving else np.zeros(3)
        mujoco.mj_forward(m, self.data)
        return self.obs(), {}

    def apply(self, action):
        """Advance 40 ms with the given action (used by the app as well)."""
        a = np.clip(np.asarray(action, float), -1, 1)
        q = self.data.qpos[self.qadr]
        # the goal may lead the joint by at most 20 degrees, so a blocked arm does not wind up
        self.cmd = np.clip(np.clip(self.cmd + a * MAX_STEP, q - 0.35, q + 0.35), self.lo, self.hi)
        self.data.ctrl[self.aid] = self.cmd
        hit = False
        for _ in range(SUBSTEPS):
            mujoco.mj_step(self.model, self.data)
            hit = hit or self.data.ncon > 0
        return hit

    def step(self, action):
        a = np.clip(np.asarray(action, float), -1, 1)
        hit = self.apply(a)
        self.t += 1
        if self.target_vel.any():
            p = self.target + self.target_vel * CONTROL_DT
            if not (0.25 < math.hypot(p[0], p[1]) < 0.75 and 0.02 < p[2] < 0.55 and abs(math.atan2(p[1], p[0])) < 2.3):
                self.target_vel = -self.target_vel
                p = self.target
            self.set_target(p)
            mujoco.mj_kinematics(self.model, self.data)
        ang, dist = self.metrics()
        q = self.data.qpos[self.qadr]
        if self.task == "look":
            r = 1.0 * math.exp(-(ang / 0.12) ** 2) + 0.5 * math.exp(-(ang / 0.7) ** 2) - 0.25 * ang
            r -= 0.04 * q[4] ** 2 + 0.01 * (q[1] ** 2 + q[2] ** 2)      # stay upright and natural
        else:
            r = 1.0 * math.exp(-(dist / 0.025) ** 2) + 0.5 * math.exp(-(dist / 0.12) ** 2) - 1.5 * dist
            r -= 0.03 * q[4] ** 2
        r -= 0.02 * float(np.sum((a - self.prev) ** 2)) + 0.008 * float(np.sum(a ** 2))
        r -= 0.5 if hit else 0.0
        self.prev = a
        info = {"aim_deg": math.degrees(ang), "dist_m": dist, "hit": hit}
        return self.obs(), float(r), False, self.t >= self.episode_steps, info
