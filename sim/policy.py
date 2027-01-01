"""Run a trained policy with numpy only."""
import pathlib
import numpy as np

OUT = pathlib.Path(__file__).resolve().parents[1] / "build/policies"


class Policy:
    def __init__(self, task):
        z = np.load(OUT / (task + ".npz"))
        self.mean, self.std = z["mean"], np.sqrt(z["var"] + 1e-8)
        self.layers = [(z["w%d" % i], z["b%d" % i]) for i in range(int(z["n"]))]

    def __call__(self, obs):
        x = np.clip((obs - self.mean) / self.std, -10, 10)
        for w, b in self.layers[:-1]:
            x = np.tanh(w @ x + b)
        w, b = self.layers[-1]
        return np.clip(w @ x + b, -1, 1)
