# Experimental Apple Silicon microphone menu

This checkout-only example sends one physical microphone through the stock noise
removal model to [BlackHole 2ch](https://github.com/ExistentialAudio/BlackHole).
It runs a single 48 kHz duplex stream. Each callback processes four 480-frame
hops. Budget for device buffering in addition to the model's 70 ms delay.

## Run from the repository root

Use a Python 3.12 virtual environment with the project installed. Install BlackHole
2ch separately, set both devices to 48 kHz and grant microphone access to the
launching application. Use a physical default input to start.

```sh
python -m pip install onnx
python -m pip install mlx  # optional, for Metal
python examples/macos_mic/prepare.py
python -m openbroadcast.cli devices
python examples/macos_mic/menu.py --input "Exact physical microphone name"
```

Select Start in the menu bar, then choose BlackHole 2ch in your call app.
Stop before changing backends. Run only one route feeding BlackHole. The worker
logs timing and device status to the terminal. It exits on Stop or Quit.
Do not run another instance of the main GUI route at the same time.

For optional system integration, compile the helper using Xcode Command Line Tools.

```sh
swiftc examples/macos_mic/Audio.swift -o examples/macos_mic/audioctl
python examples/macos_mic/menu.py --input "Exact physical microphone name" --default-input --manage-blackhole
```

- `--default-input` selects BlackHole after the first successful callbacks.
  Stop restores the previous input by UID if BlackHole is still selected.
- `--manage-blackhole` requires a driver exposing the BlackHole2ch_UID box
  (tested with 0.7.1). Stop hides **both** ends system-wide, including from
  other applications. Only use this with a dedicated driver. Omit this flag
  for shared routing. To make it visible manually, run
  `examples/macos_mic/audioctl show`.
- If the controller is force-quit or the previous input is disconnected, you
  may need to reselect a physical input in System Settings.

## Model and verification

The CPU implementation uses NumPy (Accelerate with compatible macOS wheels).
Metal runs the CNN and four GRUs in MLX, with half precision for large matrix
products and float32 recurrent states. Core ML uses the existing ONNX Runtime
backend. macOS chooses its compute devices.

Both custom backends implement the specific denoiser_48k.onnx graph in this
release. Rerun prepare.py after model updates and check parity before use.
The generated local weights are excluded from Git. Run the checks with

```sh
python examples/macos_mic/test_backends.py
```

The tests compare streaming output and hidden states against ONNX Runtime,
including reset. Metal is skipped without MLX. Watch the terminal for late
callbacks or device status events during actual calls. Inference runs within
the callback deadline and system load may affect results.
