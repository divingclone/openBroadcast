"""Private worker started by menu.py, one process per active route."""

import collections
import os
import signal
import sys
import threading
import time

os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
import sounddevice as sd
import numpy as np
from openbroadcast.audio.denoiser import Denoiser, HOP, RATE


mode, microphone = sys.argv[1:]
if mode not in ("cpu", "coreml", "metal") or microphone == "BlackHole 2ch":
    raise SystemExit("Invalid backend or input device")
stop = threading.Event()
for sig in (signal.SIGINT, signal.SIGTERM):
    signal.signal(sig, lambda *_: stop.set())


def find(label, direction):
    matches = [
        i
        for i, d in enumerate(sd.query_devices())
        if d["name"] == label and d["max_" + direction + "_channels"]
    ]
    if len(matches) != 1:
        raise RuntimeError(label + " unavailable")
    return matches[0]


pair = (find(microphone, "input"), find("BlackHole 2ch", "output"))
if mode == "metal":
    from metal import Metal
    from concurrent.futures import ThreadPoolExecutor

    # MLX streams are thread-local. Build and evaluate the model on one thread.
    pool = ThreadPoolExecutor(max_workers=1)
    engine = pool.submit(Metal).result()
elif mode == "cpu":
    from accelerate_cpu import Accelerate

    engine = Accelerate()
else:
    engine = Denoiser(provider=mode, threads=2)


def denoise(src, dst):
    for i in range(0, len(src), HOP):
        dst[i : i + HOP, 0] = engine.process(src[i : i + HOP, 0])


def render(src, dst):
    if mode == "metal":
        pool.submit(denoise, src, dst).result()
    else:
        denoise(src, dst)


warm = np.zeros((8 * HOP, 1), "f")
render(warm, warm.copy())
engine.reset()
stats = collections.Counter()
times = collections.deque(maxlen=1500)


def process(src, dst, n, when, status):
    start = time.perf_counter()
    if n != 4 * HOP:
        raise sd.CallbackAbort
    if status:
        stats[str(status)] += 1
    try:
        render(src, dst)
        if not np.isfinite(dst).all():
            raise ValueError("Non-finite denoiser output")
        np.clip(dst, -1, 1, out=dst)
    except Exception:
        dst.fill(0)
        raise
    dt = (time.perf_counter() - start) * 1000
    times.append(dt)
    if dt > 40:
        stats["late"] += 1
    stats["blocks"] += 1


# Exit when the menu process closes its pipe, including on an unexpected exit.
def watch_parent():
    os.read(0, 1)
    stop.set()


threading.Thread(target=watch_parent, daemon=True).start()
with sd.Stream(
    device=pair,
    channels=1,
    samplerate=RATE,
    blocksize=4 * HOP,
    dtype="float32",
    callback=process,
) as stream:
    last = 0
    while not stop.wait(1):
        if not stream.active or stats["blocks"] == last:
            raise RuntimeError("stream stalled")
        previous = last
        last = stats["blocks"]
        if not previous:
            print("READY", flush=True)
        if last // 1500 != previous // 1500 or not previous:
            print(
                time.ctime(),
                mode,
                dict(stats),
                "p99/max",
                np.percentile(list(times), [99, 100]).round(2),
                flush=True,
            )
