# TODOs

Ideas for later. Nothing here is needed for VoxEnter to work.

## Mic Sensitivity Setting
This utility does have the ability to automatically calibrate the microphone, but what I'm noticing is that when it's listening, even the slightest amount of noise will trigger it to begin processing (the indicator turns green). so this means that even if my air conditioner turns on, which is not very loud at all, that will cause me to need to click the recalibrate button so that it adjusts to the new level of background noise. so I think we just need to add a little bit of cushioning in there to make sure that our sensitivity isn't so finely tuned, that even the slightest noise will trigger the mic processing.

## Filter out high frequencies before resampling

**In short:** the way we convert microphone audio for whisper lets the hiss in "s", "sh", "f" and "t" sounds turn into false noise in the middle of the speech range. A small filter would remove it. It might make recognition more accurate, but that hasn't been tested.

### The problem

The microphone records 48,000 samples per second, and whisper only accepts 16,000. Audio at 16,000 samples per second can only hold sounds up to 8,000 Hz. Anything higher has to be removed *before* converting, or it doesn't disappear: it comes back as a false sound at a lower frequency. This is called **aliasing**.

`resample_audio()` in `voice_typer/transcribe.py` doesn't remove it. It uses simple linear interpolation (`np.interp`), which barely weakens those high sounds. Measured with pure test tones on 2026-12-29:

| Tone going in | What comes out today | With the filter below |
|---|---|---|
| 1,000 Hz | 1,000 Hz, unchanged | 1,000 Hz, unchanged |
| 4,000 Hz | 4,000 Hz, unchanged | 4,000 Hz, unchanged |
| 9,000 Hz | false tone at 7,000 Hz, 82% as strong | 0.1% as strong |
| 10,000 Hz | false tone at 6,000 Hz, 79% as strong | 0.1% as strong |
| 12,000 Hz | false tone at 4,000 Hz, 72% as strong | 0.1% as strong |
| 14,000 Hz | false tone at 2,000 Hz, 66% as strong | 0.1% as strong |

Vowels are mostly well below 8,000 Hz and aren't affected. Consonants like "s" and "sh" have a lot of energy above it, and so do fan noise and electrical hiss.

### The fix

Apply a **low-pass filter** (one that keeps low frequencies and removes high ones) and then keep every third sample, since 48,000 / 16,000 is exactly 3. NumPy can do this, so it needs no new package. This is the version measured above:

```python
def resample_audio(audio, taps=97, cutoff_hz=7200):
    n = np.arange(taps) - (taps - 1) / 2
    kernel = np.sinc(2 * cutoff_hz / 48000 * n) * np.hamming(taps)
    kernel /= kernel.sum()
    filtered = np.convolve(audio.astype(np.float32), kernel.astype(np.float32), mode="same")
    return np.clip(np.rint(filtered[::3]), -32768, 32767).astype(np.int16)
```

Things to know when doing it for real:

- **It's a sketch.** The real function also has to flatten the `(N, 1)` arrays that `sounddevice` delivers and handle its `orig_rate` and `target_rate` arguments, as the current one does.
- **Speed is not a concern.** Filtering 30 seconds of audio took about 12 milliseconds, against roughly 1.5 seconds for the transcription.
- **The cutoff is a trade-off.** At 7,200 Hz, real sound at 7,000 Hz is weakened to about 70%. More `taps` make the filter sharper.
- **Leave silence detection alone.** It works on the original 48 kHz audio in `audio.py`, before this step, so its tuned settings aren't affected.

### How to tell if it helped

Whisper copes well with imperfect audio, so the gain could be anything from noticeable to none. To find out, record 10 to 20 of your own sentences at 48 kHz, with plenty of "s" and "sh" words, and transcribe the same recordings with the old and the new function. Compare the number of wrong words. If there's no difference, the change is still harmless, but it isn't a priority.

## Vocabulary hints for names and technical terms

**In short:** a setting where you list words you use often, such as names, products and jargon, so that the model recognizes and spells them correctly. This is probably the most useful idea here if those are the words it gets wrong.

### How it works

Whisper accepts a short piece of text along with the audio, called a **prompt**. It treats it as what was said just before, so it leans towards the words and spellings in it. It is a nudge and not a rule: it helps with words that sound right but come out misspelled, and guarantees nothing.

### How to do it

- **Setting:** a text field in the Settings dialog (`settings_dialog.py`), saved under a new key in `~/.config/voxenter.yaml` through `config.py`. As with the other settings, the dialog only emits a signal and `window.py` applies it.
- **Engine:** add a form field named `prompt` to the request in `_request()` in `engine.py`, the same way `no_timestamps` is sent now. It goes with each request, so a change takes effect on the next phrase, without restarting the engine.
- **Wording:** a plain comma-separated list, such as `VoxEnter, PyQt6, Vulkan, Lunar Lake`, is a good first try.

### Things to know

- **The limit is about 224 tokens**, roughly 150 ordinary words, and unusual names use up more. The field should warn when the list is too long.
- **Hints can backfire.** On silence or noise, whisper sometimes "hears" words from the prompt, and a long list makes that more likely. Test with keyboard clicks and coughs as well as speech.
- **Test it on both models.** We haven't tried how well either one follows a prompt.

## Shorter pause before transcribing

**In short:** VoxEnter waits for 1 second of silence before it transcribes. Shortening that would make text appear sooner, at the risk of splitting sentences.

### Where the time goes

Text appears about 2.5 seconds after you stop talking: 1 second of waiting, then about 1.5 seconds of transcribing (measured with `distil-large-v3.5` on the Arc 140V on 2026-12-29; the default `small.en` takes about 0.4 to 0.6 seconds). At 0.6 seconds of silence, the total would be about 2.1.

### How to do it

The value is `SILENCE_DURATION_S` in `voice_typer/audio.py`. Trying a different one takes a one-line change. If it turns out to be a matter of taste, it could become a setting beside the silence threshold.

### Things to know

- **Pauses for thought would end a phrase.** Whisper then gets two fragments with less context each, which can cost accuracy. (Stray punctuation and capitals are not a concern: `clean_text()` in `transcribe.py` already strips them from the ends of each phrase.)
- **Shorter phrases can pile up.** Each one takes about 1.5 seconds however short it is, so many quick fragments could fall behind your speech.
- **This part of the code is tuned.** `AGENTS.md` warns against changing its constants casually. Change only this one, in small steps (0.8, then 0.6), and dictate normally for a while at each.

## Smaller model when there is no GPU

**In short:** without a usable GPU, VoxEnter warns you and then runs the chosen model on the CPU. If that is `distil-large-v3.5`, it is painfully slow, and VoxEnter could switch to `small.en` instead. Since `small.en` became the default, this only matters to people who chose the larger model.

### Why

On the 4-core development VM, `distil-large-v3.5` took about 38 seconds on the CPU for 11 seconds of speech. `small.en` took 6.5 seconds. It makes somewhat more mistakes, but dictation might stay usable.

### How to do it

- **Model file:** `ggml-small.en-q8_0.bin` (264 MB) from [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) on Hugging Face, pinned by revision, size and SHA256 like the current ones.
- **Engine:** `engine.py` already has a table of models (`MODELS`), with the larger `ggml-small.en.bin` (488 MB) as `small.en`, and downloads and launches whichever one `engine.model` names. Either use that file here too, or add this one to the table.
- **Switching:** whisper.cpp only reports GPU or CPU while it loads a model. The simplest way is to start as now, and if `_note_backend()` finds no GPU, download `small.en` if needed and start again with it.
- **Window:** keep the startup warning and the title, and have them say that the smaller model is in use.

### Things to know

- **Someone without a GPU who picks `distil-large-v3.5` would download 1.5 GB for nothing**, because the check comes after the download. Checking for a GPU first would avoid that, but takes more work.
- **It matters most for other people's computers.** On a laptop where the GPU works, this only helps if a driver update breaks something.
