# VoxEnter: Speech-to-Text Desktop App 🎤

[![Ubuntu](https://img.shields.io/badge/Ubuntu-26.04-E95420?logo=ubuntu&logoColor=white)](#installing)
[![PyQt6](https://img.shields.io/badge/PyQt-6-41CD52?logo=qt&logoColor=white)](voice_typer/window.py)
[![whisper.cpp](https://img.shields.io/badge/whisper.cpp-Vulkan-purple)](https://github.com/ggml-org/whisper.cpp)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE.md)

A lightweight Ubuntu desktop application that provides system-wide voice-to-text input. Speak naturally and your words appear wherever your cursor is focused - in any application! This app runs as a tiny window that you keep open while you work. The window has an Enable Mic checkbox. Whenever you click this checkbox, anything you speak gets immediately typed into whatever app has the keyboard focus.

## How It Works

1. **Select Microphone** - click the gear to open Settings and pick your mic
2. **Click Microphone Checkbox** - when the checkbox is checked anything you speak will be typed into wherever your edit cursor is, in any application system wide.
3. **Speak naturally** - after 1 second of silence, your speech is transcribed
4. **Text is typed** wherever your cursor is focused

The window background reports what the pipeline is doing, so you can dictate without looking away from what you are typing into:

| Color | Meaning |
|-------|---------|
| default | idle, listening |
| 🟢 green | speech detected |
| 🟠 orange | transcribing with whisper |
| ⬜ white | typing the text out |

The window and its dialogs draw their own navy title bar and a thin gray border, so they stand out against a dark desktop. Drag the title bar to move a window, and drag the main window's left or right edge to change its width (its height is fixed to the one row of controls); the Settings dialog resizes from any edge or corner. The main window has minimize and close buttons; dialogs and message boxes have a close button only. To keep the window on top of what you are dictating into, press **Alt+Space** while it has focus and choose *Always on Top* from GNOME's window menu.

## Speech Recognition

Transcription runs entirely on your machine, on the GPU, with **[whisper.cpp](https://github.com/ggml-org/whisper.cpp)** and the `distil-large-v3.5` Whisper model (English). whisper.cpp and its Vulkan support are ordinary Ubuntu packages, so there is nothing to compile, and any GPU with a Vulkan driver works: Intel, AMD or NVIDIA. VoxEnter runs whisper.cpp's server as a private helper process that keeps the model loaded, so each utterance costs only the transcription itself.

**The first launch downloads the model** (1.5GB) from Hugging Face to `~/.cache/voxenter`. The window's title shows the progress, and the mic comes on when it is done. An interrupted download carries on where it left off. After that the app makes no network requests at all.

**Without a usable GPU** the model runs on the CPU, which works but can take many seconds per phrase. VoxEnter tells you when it starts, with the likely fix, and its title reads *VoxEnter (slow: no GPU)*. To see what your GPU manages, run `./check-gpu.sh`.

## Running from the checkout

The Debian package (see [Installing](#installing)) is the way to install VoxEnter. To run it straight from this checkout instead — while working on it, say — you need the same Ubuntu packages it depends on:

```bash
sudo apt install python3-pyqt6 python3-sounddevice python3-numpy python3-yaml whisper.cpp libggml0-backend-vulkan mesa-vulkan-drivers
```

It runs on the system's own `python3`: there is no virtualenv, and nothing comes from PyPI.

#### The `windowchrome` checkout

The title bar and window border, and the mic check box's enlarged indicator, come from **[windowchrome](https://github.com/Clay-Ferguson/windowchrome)**, a small reusable PyQt6 library kept in its own repository so several apps can share the same look. It is not an Ubuntu package: `run.sh` and the package build both take it from `../windowchrome`, so the checkout belongs beside this one:

```bash
cd ..                      # the directory holding VoxEnter/
git clone https://github.com/Clay-Ferguson/windowchrome.git
```

giving:

```
projects/
├── VoxEnter/                <- you are here
└── windowchrome/          <- must sit beside VoxEnter
```

The checkout is used in place, so an edit there is live here on the next run.

### Running

```bash
./run.sh
```

## Installing

```bash
./build.sh
```

`build.sh` runs `packaging/build-deb.sh`, which builds `dist/voxenter_<version>_all.deb`, then asks whether to install it with `sudo apt install --reinstall` (default no). To do the two steps by hand:

```bash
packaging/build-deb.sh
sudo apt install --reinstall ./dist/voxenter_0.2.0_all.deb
```

`--reinstall` matters when installing over an earlier build: a rebuild keeps the version from `pyproject.toml`, and apt skips a `.deb` whose version is already installed without looking at its contents.

The package installs a `voxenter` command and a menu entry, and runs the app from `/usr/lib/voxenter` on the system's `python3`. It is tiny, because everything it needs is an Ubuntu package that `apt` installs along with it. It needs Ubuntu 26.04 or later, the first release checked to have them all. The speech model is not in the package; it is downloaded on first launch as described above. Installed, the app logs to `~/.local/state/voxenter/voice_typer.log`.

Building needs `dpkg-deb` and the `windowchrome` sibling checkout, whose source is copied into the package. The Maintainer field comes from your `git config user.name` and `user.email`; override it with `VOXENTER_MAINTAINER="Name <email>"`.

If you installed the desktop entry with the old `setup.sh`, remove `~/.local/share/applications/com.voxenter.voicetyper.desktop`: it takes precedence over the package's and keeps launching the checkout.

## Code Layout

The Qt-free logic is deliberately kept separate from the GUI, so the parts that do the real work are also the parts that are easiest to test headlessly:

| Module | Responsibility | Qt? |
|--------|----------------|-----|
| `voice_typer/config.py` | YAML settings, audio-device enumeration | no |
| `voice_typer/engine.py` | the speech engine: model download, whisper-server process | no |
| `voice_typer/transcribe.py` | resample, normalize, ask the engine, clean up output | no |
| `voice_typer/audio.py` | recording + RMS silence detection | signals only |
| `voice_typer/keyboard.py` | XDG Remote Desktop Portal keystroke injection (QtDBus) | D-Bus only |
| `voice_typer/window.py` | the control window | yes |
| `voice_typer/settings_dialog.py` | the settings dialog (widgets + validation only) | yes |
| `voice_typer/messages.py` | message boxes in the app's window frame | yes |
| `voice_typer/__main__.py` | dependency checks and startup | yes |

## Troubleshooting & Tips

Troubleshooting and notes are [here](docs/TROUBLESHOOTING.md)
