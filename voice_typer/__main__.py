"""Entry point: python -m voice_typer

Close the window with the title bar close button.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from . import APP_ID, APP_NAME, WINDOW_TITLE
from .config import load_config
from .engine import MODELS, engine

# =============================================================================
# Logging Setup
# =============================================================================

# The log lives beside the package rather than inside it, keeping it at
# VoxEnter/voice_typer.log where the docs say it is. Installed from the .deb,
# that directory is /usr/lib/voxenter and not the user's to write, so the log
# goes to the XDG state directory instead.
APP_DIR = Path(__file__).parent.parent.absolute()
ICON = APP_DIR / "voxenter-logo.png"


def _log_file() -> Path:
    if os.access(APP_DIR, os.W_OK):
        return APP_DIR / "voice_typer.log"
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    log_dir = state / "voxenter"
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir / "voice_typer.log"


LOG_FILE = _log_file()

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, mode="w"),  # Overwrite each run
        logging.StreamHandler(),  # Also print to console
    ],
)
log = logging.getLogger(__name__)

# =============================================================================
# Startup Checks
# =============================================================================


def check_dependencies() -> list[str]:
    """Return a list of human-readable problems, empty if everything is present.

    The speech engine is deliberately not checked here: the window starts it
    in the background, and shows a message box if that fails.
    """
    errors = []

    # Imported here, not at module scope: sounddevice raises at import time
    # when PortAudio is missing, and that is precisely one of the problems
    # this function exists to report.
    try:
        import sounddevice as sd

        devices = sd.query_devices()
        input_devices = [d for d in devices if d["max_input_channels"] > 0]
        if not input_devices:
            errors.append("No audio input devices found")
    except OSError as e:
        errors.append(f"PortAudio not available ({e}). Install it with: sudo apt install python3-sounddevice")
    except Exception as e:
        errors.append(f"Error querying audio devices: {e}")

    return errors


def main() -> int:
    print(f"{APP_NAME} Voice Typer - Starting...")
    # The only place the model is chosen, so a change in Settings waits for the
    # next launch.
    engine.model = MODELS[load_config()["speech_model"]]
    print(f"Whisper model: {engine.model.name} (whisper.cpp, Vulkan)")

    errors = check_dependencies()
    if errors:
        print("\n⚠️  Missing dependencies:")
        for error in errors:
            print(f"   - {error}")
        print("\nSee \"Running from the Checkout\" in docs/DEVELOPER_GUIDE.md for the system packages.")
        return 1

    print("✅ All dependencies found. Starting application...")

    # Imported only once the checks pass, so a missing audio stack produces the
    # message above rather than an import traceback.
    from .window import VoiceTyperWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    # The same as the window's title, or Qt adds it to the end of that title in
    # the task switcher.
    app.setApplicationDisplayName(WINDOW_TITLE)
    # Ties the window to com.voxenter.voicetyper.desktop so the dock and alt-tab
    # show our icon. Without it the Wayland app_id comes from argv[0]
    # ("python3") and matches nothing.
    app.setDesktopFileName(APP_ID)
    if ICON.is_file():
        app.setWindowIcon(QIcon(str(ICON)))

    window = VoiceTyperWindow()
    window.show()

    try:
        return app.exec()
    finally:
        engine.stop()  # already done if the window was closed


if __name__ == "__main__":
    sys.exit(main())
