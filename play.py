"""The same lamp and policy in MuJoCo's own viewer.

    .venv/bin/mjpython play.py look        (or reach)
Double-click the orange ball, then Ctrl + right-drag to move it. Space pauses.
"""
import pathlib, sys, time
import mujoco, mujoco.viewer

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "sim"))
from lamp_env import LampEnv, CONTROL_DT  # noqa: E402
from policy import Policy                 # noqa: E402

task = sys.argv[1] if len(sys.argv) > 1 else "look"
env = LampEnv(task, randomize=False, episode_steps=10**9)
env.reset(seed=0)
policy = Policy(task)
with mujoco.viewer.launch_passive(env.model, env.data) as viewer:
    viewer.cam.lookat[:] = (0.1, 0.0, 0.17)
    viewer.cam.distance, viewer.cam.azimuth, viewer.cam.elevation = 1.3, 135, -22
    while viewer.is_running():
        start = time.perf_counter()
        with viewer.lock():
            env.target = env.data.mocap_pos[env.mocap].copy()
            action = policy(env.obs())
            env.apply(action)
            env.prev = action
        viewer.sync()
        time.sleep(max(0.0, CONTROL_DT - (time.perf_counter() - start)))
