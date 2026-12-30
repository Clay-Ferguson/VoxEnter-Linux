#!/usr/bin/env bash
# Check that the speech engine runs on this machine's GPU, and time it.
#
#   ./check-gpu.sh                       # the default model
#   ./check-gpu.sh distil-large-v3.5     # another one from the table in engine.py
#
# Runs VoxEnter's own engine code (voice_typer/engine.py) without the window or
# the microphone, on a short public-domain recording. Downloads the speech model
# first if VoxEnter hasn't yet (the default one is 488MB). The result is also saved in
# check-gpu.log, engine output included.
set -euo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SAMPLE_URL=https://raw.githubusercontent.com/ggml-org/whisper.cpp/v1.8.3/samples/jfk.wav

missing=()
for package in python3-numpy whisper.cpp libggml0-backend-vulkan mesa-vulkan-drivers; do
  [ "$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null)" = installed ] || missing+=("$package")
done
if [ ${#missing[@]} -gt 0 ]; then
  echo "Install these Ubuntu packages first:  sudo apt install ${missing[*]}" >&2
  exit 1
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
curl -sSfL -o "$TMP/sample.wav" "$SAMPLE_URL"

cd "$HERE"
/usr/bin/python3 -s -B - "$TMP/sample.wav" "$HERE/check-gpu.log" "${1:-}" <<'PY'
import logging
import sys
import time
import wave

import numpy as np

from voice_typer.engine import DEFAULT_MODEL, MODELS, SAMPLE_RATE, EngineError, engine

RUNS = 3
sample_file, log_file, model_name = sys.argv[1:]
model_name = model_name or DEFAULT_MODEL
if model_name not in MODELS:
    sys.exit(f"Unknown model '{model_name}'. Choose one of: {', '.join(MODELS)}")
engine.model = MODELS[model_name]
logging.basicConfig(filename=log_file, filemode="w", level=logging.DEBUG,
                    format="%(asctime)s [%(levelname)s] %(message)s")


def say(text: str) -> None:
    print(text, flush=True)
    logging.info(text)


with wave.open(sample_file) as f:
    speech = np.frombuffer(f.readframes(f.getnframes()), np.int16)

try:
    say(f"Model: {model_name}")
    started = time.monotonic()
    engine.start(lambda text: print(f"\r{text}...   ", end="", flush=True))
    print()
    say(f"Engine ready in {time.monotonic() - started:.1f}s, any download included")
    if engine.gpu_name:
        say(f"Running on the GPU: {engine.gpu_name}")
    else:
        say(f"Running on the CPU, which is slow. {engine.cpu_reason}")

    # A short phrase and the whole recording. One run is enough on the CPU.
    for seconds in (4, 11):
        clip = speech[:seconds * SAMPLE_RATE]
        times = []
        for _ in range(RUNS if engine.gpu_name else 1):
            started = time.monotonic()
            text = engine.transcribe(clip)
            times.append(time.monotonic() - started)
        say(f"{seconds:2d}s of speech: " + ", ".join(f"{t:.2f}s" for t in times) + f"  ->{text.rstrip()}")
except EngineError as e:
    print()
    say(f"FAILED: {e}")
    sys.exit(1)
finally:
    engine.stop()
PY
echo "Saved to check-gpu.log"
