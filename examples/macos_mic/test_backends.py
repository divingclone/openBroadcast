"""Run after prepare.py. No audio hardware needed."""

import importlib.util
import unittest

import numpy as np
from openbroadcast.audio.denoiser import Denoiser, HOP
from accelerate_cpu import Accelerate


class BackendTests(unittest.TestCase):
    def compare(self, engine, tolerance):
        reference = Denoiser(provider="cpu")
        rng = np.random.default_rng(42)
        audio = rng.normal(0, 0.02, HOP * 100).astype(np.float32)
        audio[: HOP * 4] = 0
        audio[HOP * 20 : HOP * 40] += 0.2 * np.sin(np.arange(HOP * 20) * 0.06)
        blocks = audio.reshape(-1, HOP)
        expected = np.concatenate([reference.process(block) for block in blocks])
        for _ in range(2):
            engine.reset()
            actual = np.concatenate([engine.process(block) for block in blocks])
            self.assertTrue(np.isfinite(actual).all())
            np.testing.assert_allclose(actual, expected, atol=tolerance, rtol=tolerance)
            for key, state in engine.states.items():
                np.testing.assert_allclose(
                    state,
                    reference.states[key],
                    atol=tolerance * 100,
                    rtol=tolerance * 100,
                )

    def test_cpu(self):
        self.compare(Accelerate(), 1e-5)

    @unittest.skipUnless(importlib.util.find_spec("mlx"), "MLX is optional")
    def test_metal(self):
        from metal import Metal

        self.compare(Metal(), 1e-4)


if __name__ == "__main__":
    unittest.main()
