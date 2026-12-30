# VoxEnter: Speech-to-Text Desktop App 🎤

[![Ubuntu](https://img.shields.io/badge/Ubuntu-26.04-E95420?logo=ubuntu&logoColor=white)](#installing)
[![PyQt6](https://img.shields.io/badge/PyQt-6-41CD52?logo=qt&logoColor=white)](voice_typer/window.py)
[![whisper.cpp](https://img.shields.io/badge/whisper.cpp-Vulkan-purple)](https://github.com/ggml-org/whisper.cpp)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE.md)

A lightweight Ubuntu desktop application that provides system-wide voice-to-text input. Speak naturally and your words appear wherever your cursor is focused - in any application! This app runs as a tiny window that you keep open while you work. The window has an Enable Mic checkbox. Whenever you click this checkbox, anything you speak gets immediately typed into whatever app has the keyboard focus.

## Two Versions of VoxEnter

**This project is VoxEnter 2.0, the Linux-only version.** It transcribes on the GPU through Vulkan, so it is specific to both the operating system (Ubuntu 26.04 or later) and the hardware (a GPU with a Vulkan driver).

There is also a plain **VoxEnter**, which you should find on [the same GitHub account](https://github.com/Clay-Ferguson) as this one. It is nearly identical to use, but does its transcription with the Python `faster-whisper` library, entirely on the CPU. That makes it more cross-platform, and it is fast too, but its transcription is slightly less accurate.

| | VoxEnter 2.0 (this project) | VoxEnter |
|---|---|---|
| Runs on | Ubuntu 26.04 or later | more cross-platform |
| Speech engine | whisper.cpp | `faster-whisper` (Python) |
| Transcribes on | GPU, through Vulkan | CPU |
| Accuracy | better | slightly lower |

If you aren't on Ubuntu, or don't have a suitable GPU, use the plain VoxEnter.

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

Transcription runs entirely on your machine, on the GPU, with **[whisper.cpp](https://github.com/ggml-org/whisper.cpp)** and the `small.en` Whisper model (English), or the larger and more accurate `distil-large-v3.5` if you [choose it in Settings](#choosing-a-model). whisper.cpp and its Vulkan support are ordinary Ubuntu packages, so there is nothing to compile, and any GPU with a Vulkan driver works: Intel, AMD or NVIDIA. VoxEnter runs whisper.cpp's server as a private helper process that keeps the model loaded, so each utterance costs only the transcription itself.

**The first launch downloads the model** (488MB for the default one) from Hugging Face to `~/.cache/voxenter`. The window's title shows the progress, and the mic comes on when it is done. An interrupted download carries on where it left off. After that the app makes no network requests at all.

**Without a usable GPU** the model runs on the CPU, which works but can take many seconds per phrase. VoxEnter tells you when it starts, with the likely fix, and its title reads *VoxEnter 2.0 (slow: no GPU)*. To see what your GPU manages, run `./check-gpu.sh`.

### How the speech engine starts and stops

VoxEnter starts and stops the engine itself. Ubuntu only provides the program, `whisper-server`; it is not a system service, and nothing runs in the background while VoxEnter is closed. So there is nothing to start by hand after a reboot. Just open VoxEnter:

1. The window appears and turns orange, and VoxEnter starts its own `whisper-server`.
2. The server loads the model from disk onto the GPU, and VoxEnter runs a second of silence through it so that your first phrase isn't slow. This takes a few seconds.
3. Meanwhile VoxEnter measures the room's background noise, if auto-adjust is on.
4. When everything is ready, the mic comes on.

The model stays loaded while VoxEnter is open, even with the mic off, and the larger one uses about 1.5GB of memory. Closing VoxEnter stops the server and frees it. If the server crashes, VoxEnter restarts it and tries your phrase again; if VoxEnter itself crashes, the server stops too.

Only programs on your own computer can reach the server, and it uses a new random address each time it starts.

### Choosing a model

The default, `small.en`, is the smaller of the two models (488MB). If it makes too many mistakes, you can switch to `distil-large-v3.5` (1.5GB), which is more accurate but slower:

| Model | 11 seconds of speech on an Intel Arc 140V | The same on a 4-core CPU |
|-------|------|------|
| `small.en` (the default) | 0.6 s | 6.5 s |
| `distil-large-v3.5` | 1.6 s | about 38 s |

To change it, click the gear, pick the other model under **Speech model**, and restart VoxEnter. A model you haven't used before is downloaded at that launch. Each model keeps its own file in `~/.cache/voxenter`, so nothing is downloaded twice; delete the one you don't use to free the space.

To time a model on your GPU, run `./check-gpu.sh` for the default one or `./check-gpu.sh distil-large-v3.5` for the larger one. It downloads the model first if you don't have it yet.

To offer another English or multilingual Whisper model, add it to the `MODELS` table near the top of [voice_typer/engine.py](voice_typer/engine.py). Any model in whisper.cpp's `ggml` format works. Its page on [Hugging Face](https://huggingface.co/ggerganov/whisper.cpp) shows the size and SHA256, which the download is checked against.

### If a model can't be downloaded

The models come from Hugging Face, and the online copies could disappear some day. In case that happens, the `models-backup` folder in this project holds a copy of both files:

- `ggml-distil-large-v3.5.bin` (1.5GB)
- `ggml-small.en.bin` (488MB)

If VoxEnter ever has trouble downloading a model, copy its file into `~/.cache/voxenter`, keeping the name as it is:

```bash
mkdir -p ~/.cache/voxenter
cp models-backup/*.bin ~/.cache/voxenter/
```

VoxEnter looks there before downloading anything, so at the next launch it uses the copied file and doesn't need the network. The folder is only a backup: the app never reads it, and it is not part of the `.deb`.

The folder is not in the git repository either, because GitHub rejects files this large. A fresh clone won't have it, so the files have to come from someone who kept a copy.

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
sudo apt install --reinstall ./dist/voxenter_2.0_all.deb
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
