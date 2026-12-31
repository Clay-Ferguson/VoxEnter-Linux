# VoxEnter: Speech-to-Text Desktop App 🎤

[![Ubuntu](https://img.shields.io/badge/Ubuntu-26.04-E95420?logo=ubuntu&logoColor=white)](#installing)
[![PyQt6](https://img.shields.io/badge/PyQt-6-41CD52?logo=qt&logoColor=white)](#architecture)
[![whisper.cpp](https://img.shields.io/badge/whisper.cpp-Vulkan-purple)](https://github.com/ggml-org/whisper.cpp)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE.md)

A lightweight Ubuntu desktop application that provides system-wide voice-to-text input. Speak naturally and your words appear wherever your cursor is focused - in any application! This app runs as a tiny window that you keep open while you work. The window has an Enable Mic checkbox. While it is checked, anything you speak is typed into whatever app has the keyboard focus.

## Features

- **Works in every application** - documents, email, chat, web pages, code editors, terminals
- **Private** - your speech is transcribed on your own computer and never sent anywhere
- **Works offline** - it needs the internet only to download a speech model
- **Fast** - uses your graphics processor (GPU), so a short phrase usually takes less than a second to transcribe
- **Hands-free** - no key to hold down: it types whenever you pause
- **Shows what it's doing** - the window changes color as it hears you, transcribes and types
- **Adjusts to your room** - measures the background noise at startup and sets the mic's sensitivity to suit
- **Turns the mic off by itself** - after 30 seconds without dictation, or a time you choose
- **Two speech models** - a fast one, and a larger one that makes fewer mistakes

VoxEnter understands English.

## How It Works

1. **Open VoxEnter** - the mic comes on by itself when it is ready
2. **Click where you want the text to go** - in any application
3. **Speak naturally** - after 1 second of silence, your speech is transcribed
4. **Text is typed** wherever your cursor is focused

The window's background tells you what is happening, so you can dictate without looking away from what you are typing into:

| Color | Meaning |
|-------|---------|
| default | idle, listening |
| 🟢 green | sound detected |
| 🟠 orange | transcribing, or getting ready |
| ⬜ white | typing the text out |

The **[User Guide](docs/USER_GUIDE.md)** covers everything else, including choosing a microphone and changing the settings.

## Requirements

- Ubuntu 26.04 or later
- A microphone
- An Intel, AMD or NVIDIA GPU with a Vulkan driver. Without one, VoxEnter still works, but each phrase can take many seconds
- About 500MB of disk space for the speech model, which is downloaded the first time you start VoxEnter

## Installing

VoxEnter installs as a normal Ubuntu package, which you build from this project's folder. The build also needs our `windowchrome` library in a folder beside this one. From this project's folder, download it once:

```bash
git clone https://github.com/Clay-Ferguson/windowchrome.git ../windowchrome
```

Then build the package, and answer `y` when it offers to install it:

```bash
./build.sh
```

VoxEnter then appears in your applications menu. If the build reports a problem, see [Building and Installing the Package](docs/DEVELOPER_GUIDE.md#building-and-installing-the-package).

## Two Versions of VoxEnter

**This project is VoxEnter 2.0, the Linux-only version.** It needs Ubuntu 26.04 or later, and a GPU to run at full speed.

There is also a plain **VoxEnter**, which you should find on [the same GitHub account](https://github.com/Clay-Ferguson) as this one. It is nearly identical to use, but transcribes entirely on the CPU. That makes it more cross-platform, and it is fast too, but its transcription is slightly less accurate.

| | VoxEnter 2.0 (this project) | VoxEnter |
|---|---|---|
| Runs on | Ubuntu 26.04 or later | more cross-platform |
| Speech engine | whisper.cpp | `faster-whisper` (Python) |
| Transcribes on | GPU, through Vulkan | CPU |
| Accuracy | better | slightly lower |

If you aren't on Ubuntu, or don't have a suitable GPU, use the plain VoxEnter.

## Documentation

- **[User Guide](docs/USER_GUIDE.md)** - how to use VoxEnter. The app shows it too: click the gear, then **Help**
- **[Troubleshooting & Tips](docs/TROUBLESHOOTING.md)** - what to do when something isn't working
- **[Developer Guide](docs/DEVELOPER_GUIDE.md)** - running from source, packaging, and how everything works inside

## Architecture

VoxEnter is a native Linux desktop application written in **Python**, with a **PyQt6** user interface. It is not a web or Electron app.

| Part | Technology |
|------|------------|
| Language | Python 3.11+ |
| User interface | PyQt6 (Qt widgets), plus `windowchrome`, our own small library for the window frame |
| Audio capture | `sounddevice` (PortAudio) and NumPy |
| Speech recognition | OpenAI's Whisper models, run by [whisper.cpp](https://github.com/ggml-org/whisper.cpp) on the GPU through Vulkan |
| Typing into other apps | XDG Remote Desktop Portal, over D-Bus |
| Settings | a YAML file |
| Packaging | a Debian package (`.deb`) |

```
microphone → silence detection → whisper.cpp on the GPU → keystrokes into the focused app
```

The app records continuously and treats a second of silence as the end of a phrase. It sends each phrase to whisper.cpp's server, which it runs as a private helper process on the same computer, and types the text that comes back. There is no cloud service.

The code is framework-light: plain Python with no compile step, no virtualenv and nothing from PyPI. Apart from `windowchrome`, everything it runs on is a standard Ubuntu package.

The [Developer Guide](docs/DEVELOPER_GUIDE.md) has the full details.
