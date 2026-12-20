"""Extract only the stock microphone model's float tensors, once."""

from pathlib import Path
import numpy as np
import onnx
from openbroadcast.audio.denoiser import ROOT

if __name__ == "__main__":
    model = onnx.load(ROOT / "models" / "denoiser_48k.onnx")
    weights = {
        v.name: onnx.numpy_helper.to_array(v)
        for v in model.graph.initializer
        if v.data_type == onnx.TensorProto.FLOAT
    }
    np.savez(Path(__file__).with_name("weights.npz"), **weights)
