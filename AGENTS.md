# VoxEnter - AI Coding Instructions

## Project Overview
VoxEnter provides **system-wide voice typing for Ubuntu**: it listens to the microphone, transcribes speech on the GPU with Ubuntu's own [whisper.cpp](https://github.com/ggml-org/whisper.cpp) packages (Vulkan), and types the text into whatever application has keyboard focus.

**Philosophy**: Ubuntu-only and framework-light. PyQt6 + plain Python, no build step. Everything it runs on is an Ubuntu 26.04 package: no PyPI, no virtualenv, nothing compiled or bundled. (A separate, older copy of the project is the portable pure-Python version, on faster-whisper.)

## Architecture

```
voice_typer/ (PyQt6)
    │
    ▼
sounddevice (48kHz) → RMS silence detection → resample to 16kHz → normalize
    │
    ▼
whisper-server, a private helper process (small.en or distil-large-v3.5, Vulkan, on 127.0.0.1)
    │
    ▼
XDG Remote Desktop Portal over QtDBus → keystrokes into the focused app
```

## Developer Commands

```bash
./run.sh     # Launch the control window from the checkout
./build.sh   # Build dist/voxenter_<version>_all.deb, then offer to install it
```

`build.sh` is a wrapper around `packaging/build-deb.sh`, which does the building and smoke-tests the staged tree before packing it. `run.sh` uses the system's `/usr/bin/python3` and lists any Ubuntu packages that are missing. `check-gpu.sh` times the model on this machine's GPU without the app.

## Code Conventions

- **Section markers**: `# ====` blocks organize each module
- **Paths**: Always use `Path` from pathlib
- **Logging**: Writes to `voice_typer.log` beside the package (overwritten each run); when that directory isn't writable, as in the installed `/usr/lib/voxenter`, to `~/.local/state/voxenter/voice_typer.log`
- **Config file**: `~/.config/voxenter.yaml` stores user preferences (microphone, speech model, silence threshold, auto-adjust sensitivity, voice sensitivity, auto-off timeout, window width) and the portal restore token
- **Device selection**: dropdown in the Settings dialog lets user pick microphone; saved to config file
- **UI shape**: the main window is one row -- the "Enable Mic" checkbox, a recalibrate icon (shown only while auto-adjust is on) and a gear -- and never resizes itself. The user can drag its width (default 400, saved as `window_width` in the config file on close); its height is fixed to the row. Settings open in a separate modeless dialog (`settings_dialog.py`), whose **Help** button opens the User Guide. There is deliberately no menu bar: the window is kept very small by design. There is no in-window close button; the title bar's is the same size and a few pixels away
- **Window chrome**: every window draws `windowchrome`'s title bar and 2px border instead of the system's, and the checkboxes' enlarged, lighter indicator comes from the same library -- a library of ours in its own repository. See the entries under "Deliberate non-obvious choices" below
- **Every window is framed**: each top-level window and dialog the app opens gets `windowchrome.apply_frame()` before it is first shown -- `apply_frame(self)` in the constructor of a window or `QDialog` subclass, `apply_frame(box)` before `exec()` on a hand-built `QMessageBox`. Message boxes go through `voice_typer/messages.py` (`messages.warning(...)` and siblings, same arguments and results as `QMessageBox`'s static functions), never the static `QMessageBox.warning()` and friends, which build and run their box in one call and leave nothing to frame. File pickers (`QFileDialog.get…()`), and colour or font pickers if the desktop supplies them, stay native: they belong to another process and cannot be framed, and switching them to Qt's own dialogs to frame them is not worth it. The Remote Desktop permission prompt is the portal's own window, for the same reason
- **Module layout**: `voice_typer/` holds `__main__.py` (startup), `window.py` (the control window), `settings_dialog.py` (the Settings dialog), `messages.py` (framed message boxes), `help.py` (the User Guide window), `audio.py`, `engine.py` (the whisper-server process and the model file), `transcribe.py`, `keyboard.py` and `config.py`
- **Thread bridge**: the PortAudio callback, whisper worker and engine-start threads reach the UI through `pyqtSignal`, never by touching widgets directly

## Deliberate non-obvious choices - do not "fix" these

- **The config file also holds `portal_restore_token`.** Renaming `voxenter.yaml` would orphan it and force users through the Remote Desktop permission dialog again. `keyboard.py` writes the token while the window holds a copy of the config from launch, so the window saves one setting at a time (`_save_setting()`), never its whole copy, which would put the old token back.
- **The engine is a separate process, not a library in ours.** A GPU driver fault aborts the process it happens in. `engine.py` restarts `whisper-server` once and repeats the request, without the user having to do anything.
- **`setpriv --pdeathsig` and the thread that starts the server.** The server must not outlive a crashed VoxEnter with up to 1.5GB on the GPU. Linux ties that signal to the *thread* that started the process, so the thread that calls `Popen` is the one that stays to read its output. Starting it from a short-lived thread would kill the server when that thread ends.
- **The server's `--request-path` is random.** whisper-server sends `Access-Control-Allow-Origin: *`, so any web page open on this machine could otherwise use it.
- **GPU or CPU is read from the server's stderr** (`_ServerOutput`), the only place it says so. whisper.cpp falls back to the CPU without an error, and the CPU is many times slower, so the window warns in a message box at startup and in its title for as long as it lasts. If a whisper.cpp update rewords those lines, the app reports the CPU while running on the GPU: fix the patterns at the top of `engine.py`.
- **The mic stays off until the engine is ready**, first-run download included. Speech recorded earlier would be typed long after it was said, wherever the cursor is by then.
- **The warm-up request in `_launch()`.** The GPU's shaders are compiled on first use; a second of silence does that before the user speaks. It is skipped on the CPU, where it would only cost time.
- **`no_timestamps` depends on the length of the audio** (`_request`). Past 30 seconds, whisper without timestamps cuts mid-sentence and loses words. Under 30, timestamps make it look again at the trailing silence and imagine words there.
- **Requests go through a one-thread executor.** The server queues overlapping requests on a mutex, which does not keep them in the order they were spoken.
- **Requests use `http.client`, not `urllib`**, which would send them through a configured `http_proxy`.
- **Each model is pinned by revision, size and SHA256** in the `MODELS` table in `engine.py`. Changing a model means changing all of them together.
- **Choosing another model in Settings needs a restart.** `__main__.py` sets `engine.model` once, at launch; `window.py` only saves the new choice (`speech_model`) and says so in a message box. Swapping the model in a running engine would mean handling downloads, phrases in flight and a new model that fails to load, which is not worth it for something hardly ever done.
- **No VAD option.** Silence detection already happened in `audio.py`; a second pass would second-guess the tuned state machine.
- **Audio goes to the server as an in-memory WAV**, mono int16 at 16kHz. Nothing spoken is written to disk, and neither the audio nor the text is logged.
- **`_send_key` blocks on `bus.call()` instead of using fire-and-forget `bus.send()`.** The round-trip is load-bearing back-pressure: without it, key events outrun the compositor and arrive scrambled and truncated.
- **uint32 D-Bus arguments must be `QDBusArgument(v, QMetaType.Type.UInt)`.** A plain Python int marshals as int32 and the portal rejects the message. The rejection is only logged, so getting this wrong shows up as nothing being typed.
- **`a{sv}` options are plain Python dicts.** Wrapping the values in `QDBusVariant` crashes xdg-desktop-portal outright.
- **The RMS silence-detection state machine in `audio.py` is tuned**, not arbitrary. Changing the constants or the branch structure causes missed or spurious utterances.
- **The voice sensitivity decides whether a phrase counts, never what is silence.** It multiplies the silence threshold (`VOICE_THRESHOLDS` in `config.py`), and a phrase needs a few blocks that loud to be confirmed as speech. Sound between the two thresholds doesn't confirm anything or turn the window green, but `_audio_callback` still keeps it and still restarts the silence timer. Treating it as silence empties the buffer every second while someone starts a sentence quietly, which used to drop the first words. The names describe the mic's sensitivity, so "low" has the largest multiplier, and "high" (1.0, the default) adds no margin. The setting was first called Voice Threshold, and the code and the config key (`voice_threshold`) keep that name: renaming the key would reset everyone's saved choice.
- **The main window must never resize itself.** That is why Settings lives in `settings_dialog.py` rather than an expanding panel. On Wayland, mutter replays a stale size in the configure that comes with focus changes, and a window that had resized itself got that stale size applied, which used to make the widgets overlap. Only the user changes the window's size, by dragging the frame.
- **The window's minimum width is the controls', not the title's.** The frame's title bar elides the title once the window is too narrow for it. That is accepted: the default width of 400 shows the whole title, and a user who drags it narrower can see what they are doing.
- **The main window's title bar has minimize and close, but no maximize.** Its height is pinned to the title bar plus one row of controls, so maximizing could only stretch that row across the screen. `apply_frame(self, maximize=False)` in `window.py`; without the button, double-clicking the title bar does nothing either. The Settings dialog and message boxes get a close button only, the frame's default for a `QDialog`.
- **The settings dialog never touches the config file or the recorder.** It validates input and emits signals; `window.py` applies them. Most settings have live side effects (the threshold reaches a running recorder, a device change stops the mic, calibration pauses it), and the window is the only thing that owns both. Calibration lives in the window for the same reason.
- **The User Guide window is a child of the main window, not of the Settings dialog that opens it**, so it outlives Settings and doesn't inherit that dialog's stylesheet. `closeEvent()` in `window.py` closes it. `docs/` is runtime content, shipped in the `.deb`, and relative links in it must stay inside `docs/`.
- **The recalibrate button keeps its space while hidden** (`setRetainSizeWhenHidden(True)` in `_build_top_row`). It is shown only while auto-adjust is on, and without the retained space showing it would raise the row's minimum width; a window dragged to its narrowest would then resize itself, which it must never do. The hidden space just joins the spacer's gap.
- **The icon buttons are painted white once, at construction, and never change.** An icon is a pixmap and does not follow the stylesheet's `color` rule, so it has to be painted by hand -- but one fixed color is all this window needs, so it does not track the phase. Only the `-symbolic` theme icons are painted; the full-color fallbacks silhouette into a blob, so they are used as they ship.
- **`on_processing_phase_changed` repolishes the mic checkbox as well as the window.** A repolish reaches exactly one widget, and the rule that flips the checkbox text black for the white phase lives on the checkbox.
- **`sounddevice` is imported lazily**, so a missing PortAudio produces the friendly dependency message instead of an import traceback.
- **`windowchrome` is a sibling library.** `run.sh` puts `../windowchrome` on `PYTHONPATH` and `packaging/build-deb.sh` copies its source into the package, so the checkout has to be there for both. This app takes six things from it: the window frame (`apply_frame()`, `windowchrome/README.md` §13, which also gives every dialog the shared background color, §18, so never color one here), the check-box indicator (`apply_checkboxes()`, §12, the entry below), the Settings dialog's text fields (`apply_text_fields()`, §15; pass any new entry field to it too), its drop-downs (`apply_comboboxes()`, §17; pass any new `QComboBox` to it too), the push buttons (`apply_buttons()`, §16; pass any new `QPushButton` to it too, and `messages.py` does so for every message box) and the User Guide window (`show_markdown()`, §5, whose `shared_look=True` frames and styles it). None has a setup call or an ordering rule beyond framing a window before it is first shown. The app has no scroll areas of its own, so it does not use `apply_scrollbars()`; if one is added, pass it `handle="#777777"` (the GTK theme's handle gray, as Start Menu does) through a named constant beside the stylesheet code. Do not edit `windowchrome` from here: all the apps share it.
- **The checkboxes' enlarged, lighter indicator is `windowchrome.apply_checkboxes()`, not a stylesheet rule.** Both the mic checkbox and the Settings dialog's Auto-Adjust one use it. It is the shared component the other apps use, so they all draw a check box the same way. Its tick keeps the theme's text color when the 'typing' phase turns the label black, because the indicator's fill stays dark. It has to be a `QProxyStyle` applied to the widget rather than a rule in the sheet -- `windowchrome/README.md` §12 has the reasoning -- so do not move it into `build_stylesheet()` when tidying that function. The font size stays in the sheet, which is what a stylesheet is good for.
- **Checking the mic does not recolor its label.** The window background is already reporting the pipeline's state in three colors chosen for the job, and a fourth color on the text would compete with it. The label keeps the theme's foreground in every state -- white on a dark desktop, black on a light one -- and the label keeps its normal weight too; the check mark alone shows the state. Do not pin it to a hex value: the 'typing' phase paints the window white, so a hard-coded white label would disappear into it, which is the very thing the `phase="typing"` rule exists to prevent. The same goes for the *disabled* state: calibration disables the checkbox while the window is orange, and the theme's disabled gray washes out on it, so `keep_label_readable_when_disabled()` in `window.py` copies the normal text color into the checkbox palette's Disabled group.
- **The title bar and border are `windowchrome`'s, drawn inside the window, and only through `apply_frame()`.** The system title bar on a dark GNOME desktop is as dark as the window and sets nothing apart. The frame makes the window frameless and draws its own bar and border as child widgets in the window's contents margins, so the app's layout lands below the title bar by itself. Three rules follow. Never call `setContentsMargins()` on a framed window itself -- the frame owns those margins and overwrites them on the next resize; margins go on its *layout*. Do not wrap the window in anything to paint a border: the phase colors live on the plain toplevel `QWidget#voiceTyperWindow`, and a wrapper would take the window's identity away from it. And never hold a reference from a frame part back to its window -- no subclassing `TitleBar`/`WindowFrame`, no connecting frame buttons to window slots (§13 explains the crash). Pass no colors: the defaults (`FrameColors()`) are the shared look. Do not reintroduce coloring of the *system* title bar either; that relied on undocumented decoration-plugin internals and leaked into unrelated widgets. Expected, not bugs: dragging a modal dialog moves the main window too (GNOME's `attach-modal-dialogs`); right-clicking the title bar opens no window menu (Alt+Space does, including Always on Top); there is no drop shadow.
- **The phase color is the window's palette, not a stylesheet background, and the window carries no stylesheet.** The frame paints the window's background itself, from the `Window` palette role, on a child widget that covers the whole window (it is what rounds the corners). A stylesheet `background` on the window is painted underneath that child and never seen -- the colors went missing exactly that way when the frame arrived. And a widget that carries a stylesheet stops passing its palette down to its children, the frame's included, so `build_stylesheet()` is set on the checkbox and the icon buttons, not on the window. Its selectors still name `#voiceTyperWindow[phase=...]` as an ancestor, which works wherever the sheet is set. `on_processing_phase_changed` sets a palette with only `Window` in it, or a default-constructed one for idle, which hands the window back to the theme.

- **The `.deb` bundles nothing but `windowchrome`.** Every other dependency is an Ubuntu package in its `Depends` line, which is why it is `Architecture: all`. `libggml0-backend-vulkan` has to be named there: `whisper.cpp` does not depend on it, and without it everything runs on the CPU. The launcher runs `python3 -I`, so pip-installed copies in `~/.local` can't get in the way.

## Silence Detection Config

```python
# DEFAULT_SILENCE_THRESHOLD and VOICE_THRESHOLDS live in config.py, the rest in
# audio.py. Both are also user-editable at runtime in the Settings dialog.
DEFAULT_SILENCE_THRESHOLD = 0.005  # RMS threshold
VOICE_THRESHOLDS = {"low": 10.0, "medium": 5.0, "high": 1.0}  # × the threshold, to count as speech
SILENCE_DURATION_S = 1.0           # Seconds of silence → transcribe
MIN_AUDIO_DURATION_S = 0.5         # Skip very short clips
MAX_PHRASE_DURATION_S = 120        # Unbroken sound → mic off, with a message
```

## Common Modifications

**Add or replace a Whisper model**: Edit the `MODELS` table (and `DEFAULT_MODEL`, if need be) in `voice_typer/engine.py`, and `MODEL_HELP` in `settings_dialog.py`, which describes the choices (any model in whisper.cpp's ggml format, e.g. from [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp)). A newly chosen model downloads on the next launch; the old file stays in `~/.cache/voxenter` until deleted.

**Tune for quiet mics**: Lower the silence threshold in the Settings dialog, check RMS in `voice_typer.log`

## Dependencies

- All Ubuntu packages: `python3-pyqt6`, `python3-numpy`, `python3-sounddevice` (brings PortAudio), `python3-yaml`, `whisper.cpp`, `libggml0-backend-vulkan` and `mesa-vulkan-drivers`. The list is in two places, `run.sh` and the `Depends` line in `packaging/build-deb.sh`; keep them the same
- `windowchrome`, our own library, from the checkout at `../windowchrome`
- Keyboard injection: XDG Remote Desktop Portal via QtDBus (part of PyQt6; no PyGObject)

## Note to AI Agents

Do not ever commit code to the 'git' repo yourself, unless the developer asks you to.

