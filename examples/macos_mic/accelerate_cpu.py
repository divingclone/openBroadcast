from pathlib import Path
from types import SimpleNamespace
import numpy as np
from openbroadcast.audio.denoiser import Denoiser


def sigmoid(x):
    return 1 / (1 + np.exp(-np.clip(x, -80, 80)))


class Accelerate(Denoiser):
    def _create_session(self, *args):
        with np.load(Path(__file__).resolve().parent / "weights.npz") as src:
            self.w = dict(src)
        for i in range(1, 4):
            p = f"conv{i}_w"
            a = self.w[p]
            self.w[p] = a.transpose(0, 2, 3, 1).reshape(len(a), -1).copy()
        return self

    def get_outputs(self):
        return [
            SimpleNamespace(name=n)
            for n in ["main_output", "output_1", "output_2", "output_3", "output_4"]
        ]

    def get_providers(self):
        return ["Accelerate"]

    def run(self, _, feed):
        w = self.w
        cnn = feed["main_input"].reshape(10, 320, 1)
        x = cnn[6:, :, 0]
        for i in range(1, 4):
            p = f"conv{i}_"
            a = np.pad(cnn, ((0, 0), (2, 2), (0, 0)))
            patches = np.lib.stride_tricks.sliding_window_view(a, (3, 5), axis=(0, 1))
            cols = patches.transpose(0, 1, 3, 4, 2).reshape((len(a) - 2) * 320, -1)
            y = cols @ w[p + "w"].T
            y += w[p + "b"]
            np.maximum(y, 0, out=y)
            y *= w[p + "scale"].ravel()
            y += w[p + "shift"].ravel()
            cnn = y.reshape(len(a) - 2, 320, -1)
        # ONNX GRU gate order is update, reset, candidate. The stock model
        # applies the reset gate after the recurrent projection.
        layers = []
        for i in range(1, 5):
            h = feed[f"input_{i}"][0]
            p = f"gru{i}_"
            if i == 2:
                x = np.concatenate([x, cnn.reshape(4, -1)], axis=1)
            wb, rb = w[p + "b"].reshape(2, -1)
            inputs = x @ w[p + "w"][0].T + wb
            seq = []
            for row in inputs:
                z, r, c = row.reshape(3, -1)
                hz, hr, hc = (w[p + "r"][0] @ h + rb).reshape(3, -1)
                gate = sigmoid(z + hz)
                h = gate * h + (1 - gate) * np.tanh(c + sigmoid(r + hr) * hc)
                seq.append(h)
            x = np.stack(seq)
            layers.append(x[None])
        return [sigmoid(x @ w["projection_w"] + w["projection_b"])[None], *layers]
