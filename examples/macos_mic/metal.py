import mlx.core as mx
import numpy as np
from pathlib import Path
from types import SimpleNamespace
from openbroadcast.audio.denoiser import Denoiser


class Metal(Denoiser):
    def __init__(self, *, half=True):
        self.half = half
        super().__init__()

    def _create_session(self, *args):
        mx.set_default_device(mx.gpu)
        mx.set_cache_limit(4 * 1024 * 1024)
        self.weights = mx.load(str(Path(__file__).resolve().parent / "weights.npz"))
        if self.half:
            for k, v in self.weights.items():
                if v.size >= 65536:
                    self.weights[k] = v.astype(mx.float16)
            mx.eval(*self.weights.values())
            mx.clear_cache()
        self.forward = mx.compile(self.predict)
        return self

    def get_outputs(self):
        return [
            SimpleNamespace(name=n)
            for n in ["main_output", "output_1", "output_2", "output_3", "output_4"]
        ]

    def get_providers(self):
        return ["MLX Metal"]

    def predict(self, features, *states):
        w = self.weights
        cnn = features.reshape(1, 10, 320, 1)
        for i in range(1, 4):
            p = f"conv{i}_"
            cnn = mx.conv2d(cnn, w[p + "w"].transpose(0, 2, 3, 1), padding=(0, 2))
            cnn = (
                mx.maximum(cnn + w[p + "b"], 0) * w[p + "scale"].flatten()
                + w[p + "shift"].flatten()
            )
        x = features.reshape(10, 320)[6:]
        # ONNX GRU gate order is update, reset, candidate. The stock model
        # applies the reset gate after the recurrent projection.
        layers = []
        for i, h in enumerate(states, 1):
            p = f"gru{i}_"
            if i == 2:
                x = mx.concatenate([x, cnn.reshape(4, -1)], axis=1)
            wb, rb = mx.split(w[p + "b"][0], 2)
            inputs = (x.astype(w[p + "w"].dtype) @ w[p + "w"][0].T).astype(
                mx.float32
            ) + wb
            seq = []
            for t in range(4):
                z, r, c = mx.split(inputs[t : t + 1], 3, axis=1)
                hz, hr, hc = mx.split(
                    (h.astype(w[p + "r"].dtype) @ w[p + "r"][0].T).astype(mx.float32)
                    + rb,
                    3,
                    axis=1,
                )
                gate = mx.sigmoid(z + hz)
                h = gate * h + (1 - gate) * mx.tanh(c + mx.sigmoid(r + hr) * hc)
                seq.append(h)
            x = mx.concatenate(seq, axis=0)
            layers.append(x[None])
        return [mx.sigmoid(x @ w["projection_w"] + w["projection_b"])[None], *layers]

    def run(self, _, feed):
        result = self.forward(
            *[
                mx.array(feed[k])
                for k in ["main_input", "input_1", "input_2", "input_3", "input_4"]
            ]
        )
        mx.eval(*result)
        return [np.asarray(a) for a in result]
