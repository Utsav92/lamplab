"""Measure the trained policies on fresh random targets, with and without randomised physics.

    python sim/evaluate.py [--episodes 200]
"""
import argparse, json, pathlib
import numpy as np

from lamp_env import LampEnv
from policy import Policy

OUT = pathlib.Path(__file__).resolve().parents[1] / "build/policies"


def run(task, randomize, n, policy):
    env = LampEnv(task, randomize=randomize, episode_steps=150)
    final, settle, hits, ok = [], [], 0, 0
    for ep in range(n):
        obs, _ = env.reset(seed=50_000 + ep)
        env.target_vel = np.zeros(3)          # score against a still ball
        first, done, touched = None, False, False
        step = 0
        while not done:
            obs, _, _, done, info = env.step(policy(obs))
            step += 1
            err = info["aim_deg"] if task == "look" else info["dist_m"] * 1000
            good = err < (5.0 if task == "look" else 30.0)
            if good and first is None:
                first = step * 0.04
            touched = touched or info["hit"]
        final.append(err); hits += touched; ok += good
        if first is not None:
            settle.append(first)
    unit = "deg" if task == "look" else "mm"
    return {"episodes": n, "success_rate": round(ok / n, 3), "median_final_error_" + unit: round(float(np.median(final)), 2),
            "p90_final_error_" + unit: round(float(np.percentile(final, 90)), 2),
            "median_seconds_to_target": round(float(np.median(settle)), 2) if settle else None,
            "episodes_with_contact": round(hits / n, 3)}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--episodes", type=int, default=200)
    a = ap.parse_args()
    report = {"success_means": {"look": "aim error under 5 degrees at 6 s", "reach": "within 30 mm at 6 s"}}
    for task in ("look", "reach"):
        pol = Policy(task)
        report[task] = {"nominal_physics": run(task, False, a.episodes, pol), "randomised_physics": run(task, True, a.episodes, pol)}
    (OUT / "evaluation.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
