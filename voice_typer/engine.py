"""The speech engine: Ubuntu's `whisper-server`, run as a private helper process.

whisper.cpp, its server and its Vulkan backend are all Ubuntu packages, so
nothing here is compiled or bundled. The server loads the model onto the GPU
once and keeps it there; each utterance is one HTTP request to 127.0.0.1.
A separate process rather than a library in ours, because a GPU driver fault
aborts the process it happens in: this way it costs one restart, not the app.

Deliberately Qt-free, like transcribe.py. The window runs `engine.start()` on
a worker thread and hears about progress through a callback.
"""

from __future__ import annotations

import hashlib
import http.client
import io
import json
import logging
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
import wave
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

# =============================================================================
# Model
# =============================================================================

MODEL_NAME = "distil-large-v3.5"

# Pinned to one revision, so that the size and checksum below stay true. To
# change the model, change all four together: Hugging Face shows the size and
# SHA256 on the file's own page.
MODEL_URL = (
    "https://huggingface.co/distil-whisper/distil-large-v3.5-ggml/resolve/"
    "960ecb5c2ecfba3ebb9ebe485c1032ec266cf436/ggml-model.bin"
)
MODEL_SIZE = 1_519_521_155
MODEL_SHA256 = "ec2498919b498c5f6b00041adb45650124b3cd9f26f545fffa8f5d11c28dcf26"

CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "voxenter"
MODEL_FILE = CACHE_DIR / f"ggml-{MODEL_NAME}.bin"

DOWNLOAD_CHUNK = 1024 * 1024
DOWNLOAD_TIMEOUT_S = 30  # Without any data arriving, not for the whole file

# =============================================================================
# Server
# =============================================================================

SAMPLE_RATE = 16000  # The only rate whisper takes
WINDOW_S = 30  # Whisper hears audio in windows of this length

SERVER_COMMAND = "whisper-server"
INSTALL_HINT = "sudo apt install whisper.cpp libggml0-backend-vulkan mesa-vulkan-drivers"

SERVER_OPTIONS = [
    "--language", "en",
    "--beam-size", "5",
    "--best-of", "5",
    # Leaves out "(music)", "[BLANK_AUDIO]" and the like.
    "--suppress-nst",
]

LOAD_TIMEOUT_S = 120
# Generous, because on the CPU a long utterance really can take minutes.
REQUEST_TIMEOUT_S = 300
STOP_TIMEOUT_S = 1.0

# What the server prints on stderr, which is the only place it says where the
# model ended up. Seen with whisper.cpp 1.8.3 and ggml 0.9.11.
BACKEND_LINE = re.compile(r"whisper_backend_init_gpu: using (\S+) backend")
NO_GPU_LINE = re.compile(r"whisper_backend_init_gpu: (no GPU found|failed to initialize)")
# "ggml_vulkan: 0 = Intel(R) Arc(tm) Graphics (LNL) (driver) | uma: 1 | ..."
DEVICE_LINE = re.compile(r"ggml_vulkan: \d+ = (.+?) \| ")
VULKAN_LOADED_LINE = "loaded Vulkan backend"
# Mesa's software Vulkan driver: a "GPU" that is really the CPU.
SOFTWARE_DEVICES = ("llvmpipe", "lavapipe", "swiftshader")


class EngineError(Exception):
    """Something the user has to know about; the message is shown as it is."""


class WhisperEngine:
    """Owns the model file and the whisper-server process."""

    def __init__(self) -> None:
        # True from a successful start() until stop() or a failed restart.
        self.ready = False
        # The GPU's name, or None while the model is running on the CPU.
        self.gpu_name: str | None = None
        # Why there is no GPU, in words for the user. Empty when there is one.
        self.cpu_reason = ""

        self._closed = False
        self._process: subprocess.Popen | None = None
        self._port = 0
        self._path = ""
        self._start_lock = threading.Lock()

        # One worker, so utterances are transcribed in the order they were
        # spoken. The server queues overlapping requests too, but on a mutex,
        # which does not promise any order.
        self._requests = ThreadPoolExecutor(max_workers=1, thread_name_prefix="whisper-request")

    # -- lifecycle ---------------------------------------------------------

    def start(self, on_status: Callable[[str], None] = lambda text: None) -> None:
        """Download the model if need be, and load it. Blocks; raises EngineError.

        `on_status` is called on this thread with a few words for the user.
        """
        with self._start_lock:
            if self.ready:
                return
            if shutil.which(SERVER_COMMAND) is None:
                raise EngineError(
                    f"The speech engine ({SERVER_COMMAND}) is not installed.\n\n"
                    f"Install it with:\n{INSTALL_HINT}"
                )
            self._ensure_model(on_status)
            on_status("loading speech model")
            self._launch()
            self.ready = True

    def stop(self) -> None:
        """Shut down for good. A request still in flight fails right away."""
        self._closed = True
        self.ready = False
        self._kill()
        self._requests.shutdown(wait=False, cancel_futures=True)

    def transcribe(self, samples: np.ndarray) -> str:
        """Transcribe mono int16 audio at SAMPLE_RATE. Blocks; raises EngineError.

        Returns whisper's text as it is, one line per segment.
        """
        try:
            return self._requests.submit(self._transcribe, samples).result()
        except EngineError:
            raise
        except Exception as e:  # a cancelled or refused request at shutdown
            raise EngineError(f"The speech engine is not available: {e!r}") from e

    # -- requests ----------------------------------------------------------

    def _transcribe(self, samples: np.ndarray) -> str:
        """Send one request, restarting the server once if it has died."""
        self._check_open()
        if not self.ready:
            raise EngineError("The speech engine is not running.")
        try:
            return self._request(samples)
        except (OSError, http.client.HTTPException, ValueError) as e:
            self._check_open()
            log.error(f"whisper-server request failed ({e!r}); restarting it")

        # Replaced even if the process is still there: after a GPU fault it can
        # go on answering, with an error, for ever.
        # The lock, because start() called meanwhile would launch a second one.
        with self._start_lock:
            self.ready = False
            self._launch()
            self.ready = True
        try:
            return self._request(samples)
        except (OSError, http.client.HTTPException, ValueError) as e:
            self._check_open()
            raise EngineError(f"The speech engine failed twice on the same audio: {e!r}") from e

    def _request(self, samples: np.ndarray) -> str:
        """POST the audio as a form upload, the only format the server takes."""
        # With timestamps, whisper starts each window where the last sentence
        # of the one before ended. Without them it cuts every 30 seconds,
        # mid-word or not, and loses what was being said. Audio that fits in
        # one window goes without: there, timestamps only make whisper take a
        # second look at the silence at the end, and imagine words in it.
        no_timestamps = "true" if len(samples) <= WINDOW_S * SAMPLE_RATE else "false"
        wav = _wav(samples)
        boundary = secrets.token_hex(16)
        body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="no_timestamps"\r\n\r\n'
            f"{no_timestamps}\r\n"
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="speech.wav"\r\n'
            "Content-Type: audio/wav\r\n\r\n"
        ).encode() + wav + f"\r\n--{boundary}--\r\n".encode()

        # http.client rather than urllib, which would send a request for
        # 127.0.0.1 through the proxy when http_proxy is set.
        connection = http.client.HTTPConnection("127.0.0.1", self._port, timeout=REQUEST_TIMEOUT_S)
        try:
            connection.request(
                "POST", f"{self._path}/inference", body,
                {"Content-Type": f"multipart/form-data; boundary={boundary}"},
            )
            response = connection.getresponse()
            payload = response.read()
            if response.status != 200:
                raise ValueError(f"HTTP {response.status}")
            result = json.loads(payload)
            # Bad requests come back as 200 with an "error" instead of a "text".
            if "text" not in result:
                raise ValueError(result.get("error", "no text in the reply"))
            return result["text"]
        finally:
            connection.close()

    # -- process -----------------------------------------------------------

    def _check_open(self) -> None:
        if self._closed:
            raise EngineError("VoxEnter is closing.")

    def _launch(self) -> None:
        """Start the server and wait until it has the model loaded."""
        self._kill()
        self._check_open()
        started = time.monotonic()
        self._port = _free_port()
        # The server answers any page open in a browser on this machine (it
        # sends "Access-Control-Allow-Origin: *"). A path nobody can guess
        # keeps them out.
        self._path = "/" + secrets.token_urlsafe(16)

        command = [
            # Ends the server if VoxEnter dies without calling stop().
            "setpriv", "--pdeathsig", "TERM", "--",
            SERVER_COMMAND,
            "--model", str(MODEL_FILE),
            "--host", "127.0.0.1",
            "--port", str(self._port),
            "--request-path", self._path,
            "--public", "/nonexistent",
            *SERVER_OPTIONS,
        ]
        output = _ServerOutput()
        launched: list[subprocess.Popen | OSError] = []
        spawned = threading.Event()

        def run() -> None:
            # The parent-death signal is tied to the *thread* that started the
            # process, not to ours as a whole. So the thread that starts it is
            # the one that then stays to read its output until it exits.
            try:
                process = subprocess.Popen(
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    text=True,
                    errors="replace",
                    cwd="/",
                    # Out of reach of a Ctrl+C meant for run.sh.
                    start_new_session=True,
                )
            except OSError as e:
                launched.append(e)
                spawned.set()
                return
            launched.append(process)
            spawned.set()
            output.read(process)

        threading.Thread(target=run, name="whisper-server", daemon=True).start()
        spawned.wait()
        if isinstance(launched[0], OSError):
            raise EngineError(f"The speech engine could not be started: {launched[0]}")
        process = self._process = launched[0]
        if self._closed:  # stop() ran before there was a process to stop
            self._kill()
        self._wait_until_loaded(process, output)
        self._note_backend(output)
        log.info(f"Model '{MODEL_NAME}' loaded in {time.monotonic() - started:.2f}s")
        if self.gpu_name:
            self._warm_up()

    def _wait_until_loaded(self, process: subprocess.Popen, output: _ServerOutput) -> None:
        deadline = time.monotonic() + LOAD_TIMEOUT_S
        while True:
            self._check_open()
            if process.poll() is not None:
                raise EngineError(
                    f"The speech engine stopped while loading the model (exit code {process.returncode}).\n\n"
                    f"{output.tail()}"
                )
            if self._is_healthy():
                return
            if time.monotonic() > deadline:
                self._kill()
                raise EngineError(f"The speech engine did not load the model within {LOAD_TIMEOUT_S} seconds.")
            time.sleep(0.1)

    def _is_healthy(self) -> bool:
        """The server only opens its port once the model is loaded."""
        connection = http.client.HTTPConnection("127.0.0.1", self._port, timeout=2)
        try:
            connection.request("GET", f"{self._path}/health")
            return connection.getresponse().status == 200
        except (OSError, http.client.HTTPException):
            return False
        finally:
            connection.close()

    def _note_backend(self, output: _ServerOutput) -> None:
        """Work out whether the model is on the GPU, and if not, why not."""
        # Printed before the port opens, but read by another thread.
        output.backend_known.wait(timeout=5)
        device = output.device or output.backend
        self.gpu_name = None
        if not output.vulkan_loaded:
            self.cpu_reason = (
                "whisper.cpp's Vulkan support is not installed. Install it with:\n"
                "sudo apt install libggml0-backend-vulkan"
            )
        elif device and any(name in device.lower() for name in SOFTWARE_DEVICES):
            self.cpu_reason = f"The only Vulkan device found is a software one: {device}"
        elif output.backend:
            self.gpu_name = device
            self.cpu_reason = ""
        else:
            self.cpu_reason = (
                "No GPU with a working Vulkan driver was found. For Intel and AMD graphics "
                "the driver is in this package:\nsudo apt install mesa-vulkan-drivers"
            )
        if self.gpu_name:
            log.info(f"Speech engine is running on the GPU: {self.gpu_name}")
        else:
            log.warning(f"Speech engine is running on the CPU. {self.cpu_reason}")

    def _warm_up(self) -> None:
        """Transcribe a second of silence, so the first real utterance is quick.

        The GPU's shaders are compiled the first time they are used. Skipped on
        the CPU, which has none and would spend many seconds on this.
        """
        started = time.monotonic()
        try:
            self._request(np.zeros(SAMPLE_RATE, dtype=np.int16))
        except (OSError, http.client.HTTPException, ValueError) as e:
            self._check_open()
            self._kill()
            raise EngineError(
                f"The speech engine loaded the model but could not run it on {self.gpu_name}: {e!r}"
            ) from e
        log.info(f"GPU warm-up took {time.monotonic() - started:.2f}s")

    def _kill(self) -> None:
        process, self._process = self._process, None
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=STOP_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

    # -- model file --------------------------------------------------------

    def _ensure_model(self, on_status: Callable[[str], None]) -> None:
        if MODEL_FILE.is_file() and MODEL_FILE.stat().st_size == MODEL_SIZE:
            return
        try:
            self._download_model(on_status)
        except OSError as e:  # urllib's errors are OSErrors too
            log.error(f"Model download failed: {e!r}")
            raise EngineError(
                f"The speech model could not be downloaded.\n\n{e}\n\n"
                "What has arrived so far is kept. Check the Enable Mic box to carry on."
            ) from e

    def _download_model(self, on_status: Callable[[str], None]) -> None:
        """Fetch the model into a .part file, continuing one that is there."""
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        part = MODEL_FILE.with_suffix(".part")
        have = part.stat().st_size if part.is_file() else 0
        if have > MODEL_SIZE:
            part.unlink()
            have = 0

        missing = MODEL_SIZE - have
        free = shutil.disk_usage(CACHE_DIR).free
        if free < missing:
            raise EngineError(
                f"The speech model needs {missing / 1e9:.1f} GB more disk space in {CACHE_DIR}, "
                f"and only {free / 1e9:.1f} GB is free."
            )

        if missing:
            log.info(f"Downloading {MODEL_URL} (from byte {have} of {MODEL_SIZE})")
            request = urllib.request.Request(MODEL_URL, headers={"Range": f"bytes={have}-"})
            with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT_S) as response:
                if response.status != 206:  # the whole file, not the rest of it
                    have = 0
                shown = -1
                with open(part, "ab" if have else "wb") as f:
                    while chunk := response.read(DOWNLOAD_CHUNK):
                        self._check_open()
                        f.write(chunk)
                        have += len(chunk)
                        percent = have * 100 // MODEL_SIZE
                        if percent != shown:
                            shown = percent
                            on_status(f"downloading model {percent}%")
            if have < MODEL_SIZE:
                raise OSError("The connection was closed early.")

        on_status("checking model")
        with open(part, "rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        if digest != MODEL_SHA256:
            part.unlink()
            raise EngineError(
                "The downloaded speech model is damaged, so it was deleted.\n\n"
                "Check the Enable Mic box to download it again."
            )
        part.replace(MODEL_FILE)
        log.info(f"Model saved to {MODEL_FILE}")


class _ServerOutput:
    """Reads the server's stderr: into the log, and for what backend it uses."""

    def __init__(self) -> None:
        self.vulkan_loaded = False
        self.device: str | None = None
        self.backend: str | None = None
        self.backend_known = threading.Event()
        self._lines: list[str] = []

    def read(self, process: subprocess.Popen) -> None:
        """Runs on the server's own thread until the process exits."""
        assert process.stderr is not None
        for line in process.stderr:
            line = line.rstrip()
            if not line:
                continue
            log.debug(f"[whisper-server] {line}")
            self._lines = [*self._lines[-9:], line]
            self._scan(line)
        log.info(f"whisper-server exited with code {process.wait()}")

    def _scan(self, line: str) -> None:
        if VULKAN_LOADED_LINE in line:
            self.vulkan_loaded = True
        elif match := DEVICE_LINE.search(line):
            # The first one listed is the one whisper.cpp uses.
            self.device = self.device or match[1]
        elif match := BACKEND_LINE.search(line):
            self.backend = match[1]
            self.backend_known.set()
        elif NO_GPU_LINE.search(line):
            self.backend = None
            self.backend_known.set()

    def tail(self) -> str:
        return "\n".join(self._lines)


def _wav(samples: np.ndarray) -> bytes:
    """Wrap the samples in a WAV file, in memory: nothing spoken touches the disk."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes(samples.astype("<i2").tobytes())
    return buffer.getvalue()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# The one engine, shared by the window (start, stop) and transcribe.py.
engine = WhisperEngine()
