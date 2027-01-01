# Tips

This application works best in a quiet room, with the threshold setting (on the GUI) set so low that it will even pick up mouse clicks and keyboard entry noises from time to time. The background of the app will turn green whenever it has detected something on your microphone, and it will successfully ignore things that aren't speech.

However if you set the threshold too high, the input can sometimes miss chunks of your speech, so if you run into any problems at all, the first thing to try is to lower the threshold value. On a high quality microphone in a quiet room an ideal threshold may be as low as "0.001" but if you're in a more noisy environment, you might need to set the threshold up to "0.02" or even higher.

Whenever the microphone is detecting sound the background will turn green as a visual cue, however, if you see the application continuing to stay green constantly, that means you've got the threshold set too low. A common way this can happen is when you adjust the microphone threshold to what you think is a perfect value in a perfectly quiet room with total silence, and eventually perhaps your air conditioning system turns on creating some background noise, a low enough threshold setting can cause that to trigger the microphone continuously, which makes the application unable to work. So in general, if you see the green background continuously, then you need to raise the threshold setting.  

The easiest fix is "Auto-Adjust Mic Sensitivity" in Settings, which is on by default. Every time VoxEnter starts, it listens to the room for three seconds (the window stays orange; stay quiet) and sets the threshold just above the background noise it heard. If the room's noise changes, such as a fan or air conditioner turning on or off, click the recalibrate button (the icon beside the gear, shown only while auto-adjust is on) to measure it again. With the box unchecked you set the threshold yourself, either by typing it or with the "Auto-Calibrate Silence Threshold" button, which takes the same measurement on demand.

However, it's perfectly fine and probably preferable to keep the threshold set so low that random  sounds like setting a cup down on a desk or whatever, can trigger the microphone (indicated by the green background), because it will successfully ignore things that are not detected as speech. If that bothers you, set "Voice Sensitivity" in Settings to Medium or Low, which makes it take a louder sound to trigger the microphone.

# Architecture

```
┌─────────────────────────────────────────────────┐
│              PyQt6 Application                  │
│  ┌──────────────────────────────────────────┐   │
│  │  Control window: [☑ Enable Mic] [↻] [⚙]  │   │
│  └──────────────────────────────────────────┘   │
│                      │                          │
│                      ▼                          │
│  ┌─────────────────────────────────────────┐    │
│  │  Audio callback (sounddevice, 48kHz)    │    │
│  │  RMS silence detection (1s of silence)  │    │
│  └────────┬────────────────────────────────┘    │
│           │  worker thread per utterance        │
│           ▼                                     │
│  ┌─────────────────────────────────────────┐    │
│  │  whisper-server (helper process)        │    │
│  │  speech model on the GPU (Vulkan)       │    │
│  └────────┬────────────────────────────────┘    │
│           │  Qt signal back to the UI thread    │
│           ▼                                     │
│  ┌─────────────────────────────────────────┐    │
│  │  XDG Remote Desktop Portal (QtDBus)     │    │
│  │  → Types wherever cursor is focused     │    │
│  └─────────────────────────────────────────┘    │
└─────────────────────────────────────────────────┘
```

# Troubleshooting

## "No audio input devices found"

```bash
# List audio devices
/usr/bin/python3 -c "import sounddevice; print(sounddevice.query_devices())"

# Check PulseAudio/PipeWire
pactl list sources short
```

## The log

VoxEnter overwrites `voice_typer.log` on every launch: in the checkout, or in `~/.local/state/voxenter/` when installed from the `.deb`. The speech engine's own output is in it, on the lines marked `[whisper-server]`. What you say is never logged.

## "Running on the CPU", or the title says "slow: no GPU"

whisper.cpp could not use a GPU, so every phrase takes many seconds. The message gives the likely reason. To check by hand:

```bash
# The Vulkan backend and a driver have to be installed
sudo apt install libggml0-backend-vulkan mesa-vulkan-drivers

# The GPU should be listed here, and not only "llvmpipe", which is the CPU
sudo apt install vulkan-tools
vulkaninfo --summary
```

`./check-gpu.sh` in the checkout shows what whisper.cpp itself finds, and how fast it is.

## Text appears slowly, though it is on the GPU

Other programs using the GPU slow it down, a local LLM in particular: they also share the machine's memory. The log shows the time between `SUBMITTING TO WHISPER` and `WHISPER RETURNED` for each phrase.

## The speech model

The model chosen in Settings is downloaded on the first launch that uses it to `~/.cache/voxenter`, and its checksum is verified. If the download fails, check the Enable Mic box to carry on from where it stopped. To force a fresh copy, delete its file there, such as `ggml-small.en.bin`. Once it is there, VoxEnter makes no network requests.

Versions of VoxEnter before 2.0 kept their model in `~/.cache/huggingface/hub/models--Systran--faster-whisper-base.en`, which 2.0 does not use.

## Keyboard typing not working (Wayland)

This app uses the **XDG Remote Desktop Portal** for keyboard input on Wayland. On first use:

1. A system dialog will appear asking to allow remote control of your desktop
2. Click **Allow** to grant keyboard access
3. **The permission is saved** - you won't see this dialog again (uses Portal v2 `persist_mode`)

The restore token is stored in `~/.config/voxenter.yaml`. If you ever need to reset permissions (e.g., after a system update breaks things), delete the `portal_restore_token` entry from that file.

If the permission dialog doesn't appear or typing still doesn't work:

```bash
# Check that xdg-desktop-portal is running
systemctl --user status xdg-desktop-portal

# Restart it if needed
systemctl --user restart xdg-desktop-portal
systemctl --user restart xdg-desktop-portal-gnome  # or -gtk, -kde, etc.
```

**Note:** If you deny the permission, nothing you say will be typed, and the text is not kept anywhere: the log and console show only its length. To be asked again, turn Enable Mic off and back on.


### Microphone not working or wrong device selected

If the microphone stops responding or behaves unexpectedly, check if:

1. **Your selected microphone reverts to a different device** - If the Settings dropdown no longer shows your configured microphone as selected, this typically indicates another application has grabbed exclusive access to the device.

2. **Audio is not being captured** - The app may appear to be listening but no transcription occurs.

**Common causes:**
- A browser tab is using the microphone
- Another application (video call, screen recorder, etc.) has the microphone open

**Solution:**
1. Close any browser tabs that are using the microphone
2. Close any other applications that might be using the microphone
3. Restart this application

Your microphone selection is saved to `~/.config/voxenter.yaml` and will be restored on restart.
