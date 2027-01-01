"""Train the lamp with PPO.   python sim/train.py look [--steps 6000000]

Writes build/policies/<task>.npz (plain numpy weights, used by the app) and <task>_log.csv.
"""
import argparse, csv, math, pathlib, time
import numpy as np
import torch
from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback
from stable_baselines3.common.vec_env import SubprocVecEnv, VecNormalize

from lamp_env import LampEnv

OUT = pathlib.Path(__file__).resolve().parents[1] / "build/policies"


class Log(BaseCallback):
    """Mean reward and final error of finished episodes, every rollout."""
    def __init__(self, path):
        super().__init__(); self.rows, self.path, self.t0 = [], path, time.time(); self.end, self.ret = [], []

    def _on_step(self):
        for info, done, r in zip(self.locals["infos"], self.locals["dones"], self.locals["rewards"]):
            if done:
                self.end.append((info["aim_deg"], info["dist_m"]))
        return True

    def _on_rollout_end(self):
        if not self.end:
            return
        e = np.array(self.end); self.end = []
        row = [self.num_timesteps, round(float(np.median(e[:, 0])), 2), round(float(np.median(e[:, 1])), 4), round(time.time() - self.t0)]
        self.rows.append(row)
        with open(self.path, "w", newline="") as fh:
            w = csv.writer(fh); w.writerow(["steps", "median_final_aim_deg", "median_final_dist_m", "seconds"]); w.writerows(self.rows)
        if len(self.rows) % 10 == 1:
            print("steps %9d  aim %6.1f deg  dist %.3f m  %ds" % tuple(row), flush=True)


def export(model, venv, path):
    pol = model.policy
    layers = [m for m in pol.mlp_extractor.policy_net if isinstance(m, torch.nn.Linear)] + [pol.action_net]
    arrays = {"mean": venv.obs_rms.mean, "var": venv.obs_rms.var, "n": np.array(len(layers))}
    for i, layer in enumerate(layers):
        arrays["w%d" % i] = layer.weight.detach().numpy()
        arrays["b%d" % i] = layer.bias.detach().numpy()
    np.savez(path, **arrays)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("task", choices=["look", "reach"])
    ap.add_argument("--steps", type=int, default=6_000_000)
    ap.add_argument("--envs", type=int, default=14)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(4)

    def make(rank):
        def f():
            env = LampEnv(a.task)
            env.reset(seed=1000 + rank)
            return env
        return f

    venv = VecNormalize(SubprocVecEnv([make(i) for i in range(a.envs)]), norm_obs=True, norm_reward=True, gamma=0.97)
    lr = lambda left: 3e-5 + (8e-4 - 3e-5) * left
    model = PPO("MlpPolicy", venv, n_steps=512, batch_size=1024, n_epochs=8, gamma=0.97, gae_lambda=0.95,
                learning_rate=lr, ent_coef=0.002, clip_range=0.2, device="cpu", seed=1,
                policy_kwargs=dict(net_arch=dict(pi=[128, 128], vf=[128, 128]), activation_fn=torch.nn.Tanh, log_std_init=-0.7))
    model.learn(a.steps, callback=Log(OUT / (a.task + "_log.csv")))
    export(model, venv, OUT / (a.task + ".npz"))
    venv.save(str(OUT / (a.task + "_vecnorm.pkl")))
    model.save(OUT / (a.task + "_ppo.zip"))
    venv.close()
    print("saved", OUT / (a.task + ".npz"))


if __name__ == "__main__":
    main()
