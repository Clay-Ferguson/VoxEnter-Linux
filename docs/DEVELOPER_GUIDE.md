# VoxEnter Developer Guide

Everything you need to work on VoxEnter: how to run it from a checkout, how it is built and packaged, and how each part works inside.

Related documents:

- `README.md`, at the top of the project: what the application is, for everyone
- [User Guide](USER_GUIDE.md): how to use it
- [Troubleshooting & Tips](TROUBLESHOOTING.md): fixing problems, with the commands to diagnose them
- `AGENTS.md`, at the top of the project: code conventions, and the full list of deliberate choices that look like mistakes but aren't. Read it before changing anything that seems odd

## Contents

- [Technology Stack](#technology-stack)
- [Running from the Checkout](#running-from-the-checkout)
- [Building and Installing the Package](#building-and-installing-the-package)
- [Code Layout](#code-layout)
- [How It Fits Together](#how-it-fits-together)
- [Audio Capture and Silence Detection](#audio-capture-and-silence-detection)
- [Transcription](#transcription)
- [The Speech Engine](#the-speech-engine)
- [Speech Models](#speech-models)
- [Typing the Text](#typing-the-text)
- [The User Interface](#the-user-interface)
- [Configuration File](#configuration-file)
- [Logging](#logging)
- [Checking GPU Performance](#checking-gpu-performance)

## Technology Stack

| Part | Technology |
|------|------------|
| Language | Python 3.11 or later, on the system's own `/usr/bin/python3` |
| User interface | PyQt6, with the title bar and border from our own `windowchrome` library |
| Audio capture | `sounddevice` (PortAudio), `numpy` |
| Speech recognition | [whisper.cpp](https://github.com/ggml-org/whisper.cpp)'s `whisper-server`, on the GPU through Vulkan |
| Typing | XDG Remote Desktop Portal, over QtDBus (part of PyQt6) |
| Settings | YAML (`python3-yaml`) |
| Packaging | a Debian package made with `dpkg-deb` |

There is no build step for the application, no virtualenv, and nothing from PyPI. Everything it runs on is an Ubuntu 26.04 package, except `windowchrome`. That was the first Ubuntu release checked to have them all.

## Running from the Checkout

The [Debian package](#building-and-installing-the-package) is the way to install VoxEnter for everyday use. To run it straight from the checkout while working on it, you need three things.

### 1. The Ubuntu packages

These are the same ones the Debian package depends on:

```bash
sudo apt install python3-pyqt6 python3-sounddevice python3-numpy python3-yaml whisper.cpp libggml0-backend-vulkan mesa-vulkan-drivers
```

`python3-sounddevice` brings PortAudio with it. `libggml0-backend-vulkan` is what lets whisper.cpp use the GPU. `whisper.cpp` does not depend on it, and without it everything runs on the CPU.

The list is kept in two places, `run.sh` and the `Depends` line in `packaging/build-deb.sh`. Keep them the same.

### 2. The `windowchrome` checkout

The title bar and window border, the check boxes' larger, lighter indicator, the look of the text fields and buttons, and the User Guide window come from **[windowchrome](https://github.com/Clay-Ferguson/windowchrome)**, a small reusable PyQt6 library kept in its own repository so several apps can share the same look. It is not an Ubuntu package: `run.sh` and the package build both take it from `../windowchrome`, so its checkout belongs beside this one:

```bash
cd ..                      # the directory holding this checkout
git clone https://github.com/Clay-Ferguson/windowchrome.git
```

giving:

```
projects/
├── VoxEnter-Linux/        <- this project
└── windowchrome/          <- must sit beside it
```

It is used in place, so an edit there is live here on the next run. Other apps share the library, so don't change it just to suit this one.

### 3. Run it

```bash
./run.sh
```

`run.sh` checks for the packages and the `windowchrome` checkout, and prints the command to install whatever is missing. It then puts `../windowchrome` on `PYTHONPATH` and runs `python3 -s -m voice_typer`. The `-s` keeps pip-installed copies in `~/.local` out of the way of Ubuntu's packages.

## Building and Installing the Package

```bash
./build.sh
```

`build.sh` runs `packaging/build-deb.sh`, which builds `dist/voxenter_<version>_all.deb`, then asks whether to install it with `sudo apt install --reinstall` (default no). It skips the question when it isn't run from a terminal, so a scripted run only builds. To do the two steps by hand:

```bash
packaging/build-deb.sh
```

```bash
sudo apt install --reinstall ./dist/voxenter_2.0_all.deb
```

`--reinstall` matters when installing over an earlier build. A rebuild keeps the version from `pyproject.toml`, and apt skips a `.deb` whose version is already installed without looking at its contents.

### Build requirements

- `dpkg-deb`, which every Debian-based system has
- the `windowchrome` checkout beside this one, whose source is copied into the package
- a maintainer name, taken from `git config user.name` and `user.email`. Override it with `VOXENTER_MAINTAINER="Name <email>"`

### What the package installs

| Path | Contents |
|------|----------|
| `/usr/bin/voxenter` | the launcher |
| `/usr/lib/voxenter/voice_typer/` | the app |
| `/usr/lib/voxenter/windowchrome/` | a copy of `../windowchrome` |
| `/usr/lib/voxenter/docs/` | the User Guide, which the app shows, and the guides it links to |
| `/usr/lib/voxenter/voxenter-logo.png` | the window and menu icon |
| `/usr/share/applications/com.voxenter.voicetyper.desktop` | the menu entry |

The package is tiny and `Architecture: all`, because it holds no compiled code: `apt` installs everything it needs along with it. The speech model is not in it either. That is per-user data, downloaded on first launch.

The launcher runs `python3 -I` (isolated mode), so pip-installed packages and `PYTHONPATH` can't interfere. `postinst` compiles the Python files, since a user can't write `__pycache__` under `/usr/lib`, and `prerm` removes what it compiled.

### The smoke test

Before packing, `build-deb.sh` checks the staged files: every import inside them has to name a file that was staged, the User Guide has to be there, every relative link in `docs/` has to lead to a staged file, and every module except `__main__` has to import, as far as the build machine has the packages for it. If the check fails, nothing is packaged.

### Names and versions that must match

- The version in `pyproject.toml` (used for the package) and `WINDOW_TITLE` in `voice_typer/__init__.py` (shown to the user).
- `APP_ID` in `voice_typer/__init__.py`, the desktop file's name, and its `StartupWMClass`. If they differ, the dock shows a generic icon.

### Leftovers from the old `setup.sh`

If you installed the desktop entry with the old `setup.sh`, remove `~/.local/share/applications/com.voxenter.voicetyper.desktop`. It takes precedence over the package's and keeps launching the checkout.

## Code Layout

The Qt-free logic is deliberately kept separate from the GUI, so the parts that do the real work are also the parts that are easiest to test headlessly:

| Module | Responsibility | Qt? |
|--------|----------------|-----|
| `voice_typer/config.py` | YAML settings, audio-device enumeration | no |
| `voice_typer/engine.py` | the speech engine: model download, whisper-server process | no |
| `voice_typer/transcribe.py` | resample, normalize, ask the engine, clean up output | no |
| `voice_typer/audio.py` | recording, RMS silence detection, threshold calibration | signals and a timer |
| `voice_typer/keyboard.py` | XDG Remote Desktop Portal keystroke injection (QtDBus) | D-Bus and timers |
| `voice_typer/window.py` | the control window | yes |
| `voice_typer/settings_dialog.py` | the settings dialog (widgets + validation only) | yes |
| `voice_typer/help.py` | the User Guide window | yes |
| `voice_typer/messages.py` | message boxes in the app's window frame | yes |
| `voice_typer/__main__.py` | dependency checks and startup | yes |

Outside the package:

| Path | Purpose |
|------|---------|
| `run.sh` | runs the app from the checkout |
| `build.sh` | builds the Debian package and offers to install it |
| `packaging/` | the package build script and the menu entry |
| `docs/` | the guides. The whole folder is in the package, because the app shows the User Guide from there |
| `check-gpu.sh` | times a speech model without the app |
| `models-backup/` | backup copies of the speech models (not in git) |

There is no automated test suite.

## How It Fits Together

```
microphone
    │
    ▼
sounddevice, 48kHz mono int16          PortAudio callback thread
    │
    ▼
RMS silence detection (audio.py)       PortAudio callback thread
    │   a finished phrase
    ▼
resample to 16kHz, normalize           one worker thread per phrase
    │
    ▼
whisper-server on 127.0.0.1            separate process, on the GPU
    │   text
    ▼
clean up (transcribe.py)               the same worker thread
    │   Qt signal
    ▼
Remote Desktop Portal (keyboard.py)    Qt main thread
    │
    ▼
the application with keyboard focus
```

### Threads

The PortAudio callback, the transcription workers and the thread that starts the engine all reach the UI through `pyqtSignal`. None of them touches a widget directly. Requests to the engine go through a one-thread executor, so phrases come back in the order they were spoken. The server queues overlapping requests too, but on a mutex, which promises no order.

### Phases

The recorder reports a phase, and the window shows it as its background color:

| Phase | Color | Meaning |
|-------|-------|---------|
| `idle` | the theme's own | listening, or the mic is off |
| `speech-detected` | green `#229954` | sound above the threshold |
| `transcribing` | orange `#CA6F1E` | waiting for whisper. Also shown while the engine starts and while calibrating |
| `typing` | white `#FFFFFF` | sending keystrokes |

### Startup

1. `__main__.py` sets up logging, sets the model from the config file, and checks that PortAudio works and that there is an input device.
2. The window appears, turns orange, and starts the engine on a background thread.
3. Meanwhile, if auto-adjust is on, the window measures the room's background noise.
4. When both are done, recording starts and the portal session is opened. This is when the permission dialog appears on first use.

The mic stays off until the engine is ready, first-run download included. Speech recorded earlier would be typed long after it was said, wherever the cursor is by then.

## Audio Capture and Silence Detection

`AudioRecorder` in `audio.py` records at 48kHz, mono, int16, in blocks of 1024 frames (about 21ms). For each block it computes the RMS loudness, scaled to 0..1, and compares it with the silence threshold.

| Constant | Value | Meaning |
|----------|-------|---------|
| `DEFAULT_SILENCE_THRESHOLD` (`config.py`) | 0.005 | below this, a block is silence |
| `VOICE_THRESHOLDS` (`config.py`) | low 10, medium 5, high 1 | times the silence threshold, how loud a block must be to count towards confirming speech |
| `SILENCE_DURATION_S` | 1.0 | unbroken silence that ends a phrase |
| `MIN_AUDIO_DURATION_S` | 0.5 | shorter recordings are dropped |
| `MIN_VOICED_DURATION_S` | 0.2 | recordings with less sound than this are dropped |
| `SPEECH_CONFIRM_CHUNKS` | 3 | loud blocks needed to count as speech |
| `MAX_PHRASE_DURATION_S` | 120 | a phrase this long turns the mic off, with a message |

**This state machine is tuned against real microphones.** Changing the constants or the branch structure causes missed or spurious phrases. For the same reason there is no option for whisper's own voice activity detection: a second pass would second-guess this one.

### Voice sensitivity

The Voice Sensitivity setting keeps small noises, such as a tap on the desk, from counting as speech. A phrase is confirmed as speech only once `SPEECH_CONFIRM_CHUNKS` of its blocks reach the silence threshold times the setting's multiplier. 5 is 14dB and 10 is 20dB.

Sound between the two thresholds doesn't confirm a phrase or turn the window green, but it isn't silence either: it is recorded, and it restarts the silence timer. So a sentence that starts quietly is kept from its first word once a louder part confirms it. If no part is loud enough, the whole phrase is dropped at the end.

The names describe how sensitive the mic is, so Low has the largest multiplier. High is 1: no margin at all.

### Turning the mic off

`_check_auto_off()` in `window.py` runs once a second while the mic is on:

- **Auto-off:** the mic turns off once `mic_auto_off_timeout` seconds have passed since text was last typed, but not while the recorder is busy with a phrase (`AudioRecorder.is_busy()`: hearing, transcribing or typing). Being busy only holds auto-off back. It doesn't restart the timer, so occasional noise can't keep the mic on.
- **The phrase limit:** steady noise, such as a fan, looks like a phrase that never ends. It would keep the mic on and the recording growing in memory. So at `MAX_PHRASE_DURATION_S` the mic turns off and the recording is discarded, even with auto-off disabled. A modal message box says why, and the mic can't be turned on again until it is closed. The mic stays off after that until the user checks the box.

The limit is measured by the amount of audio recorded, not by the clock, which also runs while the computer is suspended.

### Calibration

`NoiseCalibrator` listens to the room for 3 seconds with exactly the recorder's format and block size, since the RMS of a block depends on its length. It ignores the first 0.3 seconds, takes the 95th percentile of the block loudness, and sets the threshold 9dB above it, never below 0.004.

A high percentile is used rather than the average because noise that crosses the threshold even now and then keeps restarting the one-second silence timer, and the phrase never ends. The maximum isn't used either, so a single click during the measurement doesn't push the threshold too high.

The recorder is stopped while calibrating. It would act on the noise being measured, and some devices can't be opened twice.

## Transcription

`transcribe.py` handles each phrase in these steps:

1. **Resample** from 48kHz to 16kHz, the only rate whisper takes, by linear interpolation.
2. **Normalize** the peak to 80% of full scale, with at most 20x gain. Near-silent audio is left alone.
3. **Transcribe** through the engine.
4. **Clean up** the text in `clean_text()`:
   - Drop lines starting with `[`, such as `[BLANK_AUDIO]`.
   - Discard the result if its first character isn't a letter or digit, which catches imagined text like `(music)`.
   - Strip punctuation from the end, make the first letter lowercase and add a space, so that phrases join up in continuous dictation.

## The Speech Engine

`engine.py` runs Ubuntu's `whisper-server` as a private helper process that keeps the model loaded, so each phrase costs only the transcription itself. It is a separate process rather than a library because a GPU driver fault aborts the process it happens in. This way it costs a restart, not the app.

`whisper-server` is only a program that Ubuntu provides. It is not a system service, and nothing runs in the background while VoxEnter is closed.

### Starting

1. Download the model if it isn't there, and [verify it](#download).
2. Pick a free port and a random request path, and start `whisper-server` on `127.0.0.1`.
3. Poll its `/health` address until it answers, which it does once the model is loaded.
4. Read from its output whether it is running on the GPU.
5. On the GPU, transcribe a second of silence. This compiles the GPU's shaders, so the user's first phrase isn't slow. It is skipped on the CPU, where it would only cost time.

### Stopping and crashing

- **Closing VoxEnter** stops the server and frees its memory. The larger model uses about 1.5GB for as long as VoxEnter is open, even with the mic off.
- **If the server fails**, VoxEnter restarts it once and repeats the request. If that fails too, the user gets an error message and the mic is turned off. Checking the box again retries.
- **If VoxEnter crashes**, the server stops as well, because it is started through `setpriv --pdeathsig`. Linux ties that signal to the *thread* that started the process, so the thread that starts the server is also the one that stays to read its output. Starting it from a short-lived thread would kill the server when that thread ends.

### Requests

Each phrase is a form upload over HTTP, holding an in-memory WAV file (mono int16, 16kHz). Nothing spoken is written to disk.

- **`no_timestamps` depends on the length of the audio.** Past 30 seconds, whisper without timestamps cuts mid-sentence and loses words. Under 30 seconds, timestamps make it look again at the trailing silence and imagine words there.
- **Requests use `http.client`, not `urllib`**, which would send them through a configured `http_proxy`.

### Security

Only programs on the same computer can reach the server. That still includes web pages open in a browser, because `whisper-server` sends `Access-Control-Allow-Origin: *`. So its request path is random and changes each time it starts, which keeps out anything that can't guess it.

### GPU or CPU

Any GPU with a Vulkan driver works: Intel, AMD or NVIDIA. whisper.cpp falls back to the CPU without an error, and the only place it says so is its error output. `_ServerOutput` reads that output with the patterns at the top of `engine.py`. When the model is on the CPU, the app shows a message with the likely fix, and the window's title reads *VoxEnter 2.0 (slow: no GPU)*. Mesa's software driver, `llvmpipe`, counts as the CPU.

If a whisper.cpp update rewords those lines, the app will report the CPU while running on the GPU. Fix the patterns if that happens. They were written against whisper.cpp 1.8.3 and ggml 0.9.11.

## Speech Models

| Model | Size | 11 seconds of speech on an Intel Arc 140V | The same on a 4-core CPU |
|-------|------|------|------|
| `small.en` (the default) | 488MB | 0.6 s | 6.5 s |
| `distil-large-v3.5` | 1.5GB | 1.6 s | about 38 s |

The model is set once, at launch. Choosing another one in Settings only saves the choice for the next launch. Swapping the model in a running engine would mean handling downloads, phrases in flight and a new model that fails to load, for something hardly ever done.

### Download

Models come from Hugging Face and are kept in `~/.cache/voxenter` (or under `$XDG_CACHE_HOME`), one file each, named `ggml-<model>.bin`. An interrupted download is kept as a `.part` file and carries on where it left off. The finished file is checked against its SHA256, and deleted if it doesn't match. Once the model is there, the app makes no requests beyond the ones to its own server.

### Adding a model

To offer another English or multilingual Whisper model:

1. Add it to the `MODELS` table near the top of `voice_typer/engine.py`. Any model in whisper.cpp's `ggml` format works. Its page on [Hugging Face](https://huggingface.co/ggerganov/whisper.cpp) shows the size and SHA256. Pin the URL to one revision, and always change the URL, size and checksum together.
2. Describe it in `MODEL_HELP` in `voice_typer/settings_dialog.py`.
3. Change `DEFAULT_MODEL` if it should be the default.

The server is started with `--language en`, in `SERVER_OPTIONS`. Change that as well to dictate in another language.

### If a model can't be downloaded

The online copies could disappear some day. In case that happens, the `models-backup` folder in the checkout holds a copy of both files:

- `ggml-distil-large-v3.5.bin` (1.5GB)
- `ggml-small.en.bin` (488MB)

If VoxEnter ever has trouble downloading a model, copy its file into `~/.cache/voxenter`, keeping the name as it is:

```bash
mkdir -p ~/.cache/voxenter
```

```bash
cp models-backup/*.bin ~/.cache/voxenter/
```

VoxEnter looks there before downloading anything, so at the next launch it uses the copied file and doesn't need the network. The folder is only a backup: the app never reads it, and it is not part of the `.deb`.

The folder is not in the git repository either, because GitHub rejects files this large. A fresh clone won't have it, so the files have to come from someone who kept a copy.

## Typing the Text

Wayland does not let one application send keystrokes to another directly. `keyboard.py` uses the XDG Remote Desktop Portal instead, which needs neither root nor X11. The protocol is `CreateSession`, `SelectDevices`, `Start`, then `NotifyKeyboardKeysym` for each key press and release.

- **Permission:** the first `Start` shows the desktop's permission dialog. The portal then returns a restore token, saved in the config file, which skips the dialog from then on. If the user refuses, the token is cleared so the next attempt asks again.
- **Lost sessions:** the desktop can close a session, for example after hours of idling. The app then opens a new one with the restore token and types the rest of the text, once per phrase.
- **`_send_key()` waits for each reply on purpose.** Without that wait, key events outrun the compositor and arrive scrambled and truncated.

Rules for QtDBus arguments, each found by experiment:

- `uint32` values must be `QDBusArgument(v, QMetaType.Type.UInt)`. A plain Python int is sent as `int32`, and the portal rejects the message. The rejection is only logged, so the symptom is that nothing gets typed.
- `a{sv}` options must be plain Python dicts. Wrapping the values in `QDBusVariant` crashes xdg-desktop-portal.
- Object paths must be `QDBusObjectPath`, never a string.
- Signal handlers must be `@pyqtSlot` methods of a `QObject`.

## The User Interface

### Main window

`window.py` holds one row: the Enable Mic check box, the recalibrate button (shown only while auto-adjust is on) and the gear. It has minimize and close buttons, but no maximize button.

**The main window must never resize itself.** On Wayland, GNOME's compositor replays an old size on focus changes, and a window that had resized itself would get that size back, with its widgets overlapping. This is why Settings is a separate dialog, and why the recalibrate button keeps its space while hidden. The user can change the width, which is saved on close. The height is fixed.

### Settings dialog

`settings_dialog.py` owns widgets and input validation, and nothing else. It sends validated values out as signals, and the window applies them. Most settings affect a running recorder, so the window is the single owner of both the recorder and the config file.

Its **Help** button opens the User Guide. The button is here, and the app has no menu bar, because the main window is kept small on purpose.

### User Guide window

`help.py` shows `docs/USER_GUIDE.md` with windowchrome's markdown viewer. The file is found beside the package, both in the checkout and under `/usr/lib/voxenter`. The window is a child of the main window, not of the Settings dialog, so it stays open when Settings is closed. `closeEvent()` in `window.py` closes it.

Links between files in `docs/` must stay inside that folder, because the rest of the project isn't installed.

### Window frame

Every window and dialog gets its title bar and border from `windowchrome.apply_frame()`, called before the window is first shown. Show message boxes through `messages.py`, never with `QMessageBox.warning()` and friends, which leave nothing to frame.

- Never call `setContentsMargins()` on a framed window. Put margins on its layout.
- Set the phase color through the window's palette, not a stylesheet. The frame paints over a stylesheet background.
- Put stylesheets on the individual controls. A stylesheet on the window stops its palette from reaching the frame.

`AGENTS.md` gives the reasoning behind these and the other interface choices.

## Configuration File

Settings are in `~/.config/voxenter.yaml`:

| Key | Default | Meaning |
|-----|---------|---------|
| `audio_device` | `null` | microphone name; `null` is the system default |
| `speech_model` | `small.en` | a name from the `MODELS` table |
| `silence_threshold` | `0.005` | overwritten by each calibration |
| `auto_adjust_sensitivity` | `true` | calibrate at every launch |
| `voice_threshold` | `high` | the Voice Sensitivity setting: `low`, `medium` or `high` |
| `mic_auto_off_timeout` | `30` | seconds; `0` turns auto-off off |
| `window_width` | `400` | main window width in pixels |
| `portal_restore_token` | `null` | skips the portal's permission dialog |

Missing keys and unusable values fall back to the defaults. Don't rename the file: that would lose the restore token and make every user go through the permission dialog again.

Save one setting at a time, with the window's `_save_setting()`. `keyboard.py` writes a new restore token to the file while the window still holds a copy from launch, and saving that whole copy would put the old token back.

## Logging

The log is overwritten on every launch:

- From the checkout: `voice_typer.log` in the project folder
- Installed: `~/.local/state/voxenter/voice_typer.log` (or under `$XDG_STATE_HOME`)

The same lines go to the console. The engine's own output is included, marked `[whisper-server]`. Never log audio or transcribed text, only lengths: what people say is private.

Useful lines when a phrase goes missing or is slow:

| Line | Tells you |
|------|-----------|
| `VOICE CONFIRMED` | the loudness that counted as speech, and the threshold, with the voice sensitivity applied |
| `TRIGGERING WHISPER` | the phrase's length, voiced time and peak loudness |
| `SUBMITTING TO WHISPER` … `WHISPER RETURNED` | how long transcription took |
| `Calibration:` | the measured noise and the threshold chosen |

## Checking GPU Performance

`check-gpu.sh` runs the engine without the window or the microphone, on a short public-domain recording that it downloads, and times it:

```bash
./check-gpu.sh
```

```bash
./check-gpu.sh distil-large-v3.5
```

The first command tests the default model, the second the larger one. It downloads the model first if you don't have it yet. The results and the engine's output are also saved in `check-gpu.log`.
