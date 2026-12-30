"""Audio -> text via the whisper-server engine. Deliberately Qt-free.

Everything here is plain Python and numpy, so the resampling, normalization
and whisper post-processing rules can be exercised without a display or a
microphone attached -- feed `transcribe_audio` samples read from a WAV file,
after `engine.start()`. The engine itself (the model file and the server
process) is engine.py's business.

The commented-out `log.debug` calls are left in place on purpose: they are the
diagnostic scaffolding referenced by TROUBLESHOOTING.md when a quiet mic is
not triggering, and are meant to be uncommented rather than rewritten.
"""

from __future__ import annotations

import logging

import numpy as np

from .engine import SAMPLE_RATE as WHISPER_SAMPLE_RATE
from .engine import engine

log = logging.getLogger(__name__)

# =============================================================================
# Configuration
# =============================================================================

# Recording at 48kHz (common USB mic rate), resampled to 16kHz for whisper.
RECORD_SAMPLE_RATE = 48000  # Rate to record from microphone
CHANNELS = 1
DTYPE = np.int16

# =============================================================================
# Audio Conditioning
# =============================================================================


def normalize_audio(audio_data: np.ndarray) -> np.ndarray:
    """Normalize audio to use more of the int16 dynamic range.

    This helps whisper recognize quieter audio.
    """
    audio_float = audio_data.astype(np.float32)

    peak = max(abs(audio_float.min()), abs(audio_float.max()))

    if peak < 100:
        # Audio is basically silent, don't amplify noise
        # log.debug(f"Audio too quiet to normalize (peak={peak})")
        return audio_data

    # Target peak at 80% of int16 max to avoid clipping
    target_peak = 32767 * 0.8
    gain = target_peak / peak

    # Limit gain to avoid amplifying quiet audio too much
    gain = min(gain, 20.0)  # Max 20x amplification

    # log.debug(f"Normalizing audio: peak={peak:.0f}, gain={gain:.2f}x")

    normalized = audio_float * gain

    normalized = np.clip(normalized, -32768, 32767)
    return normalized.astype(np.int16)


def resample_audio(audio_data: np.ndarray, orig_rate: int, target_rate: int) -> np.ndarray:
    """Resample audio from orig_rate to target_rate using linear interpolation.

    Accepts the (N, channels) shape sounddevice produces as well as 1D, and
    always returns 1D.
    """
    if audio_data.ndim > 1:
        audio_data = audio_data.flatten()

    if orig_rate == target_rate:
        return audio_data

    duration = len(audio_data) / orig_rate
    num_samples = int(duration * target_rate)

    indices = np.linspace(0, len(audio_data) - 1, num_samples)

    resampled = np.interp(indices, np.arange(len(audio_data)), audio_data.astype(np.float32))

    return resampled.astype(np.int16)


# =============================================================================
# Transcription
# =============================================================================


def clean_text(raw: str) -> str | None:
    """Turn whisper's output into text to type, or None if it holds no speech."""
    clean_lines = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        # Skip blank-audio markers such as "[BLANK_AUDIO]"
        if line.startswith("["):
            continue
        clean_lines.append(line)

    text = " ".join(clean_lines)

    # Filter out whisper hallucinations: if the first character is not
    # alphanumeric it is likely "(music)" or "[BLANK_AUDIO]" - ignore it.
    if not text or not text[0].isalnum():
        return None

    # Post-process for continuous dictation: this is a sentence fragment
    # being appended mid-sentence, not a standalone utterance.
    text = text.rstrip(".?!,;:").strip()
    if text[0].isupper():
        text = text[0].lower() + text[1:]
    return text + " "  # Add space for smooth sentence flow


def transcribe_audio(audio_data: np.ndarray) -> str | None:
    """Transcribe int16 samples at RECORD_SAMPLE_RATE, returning text or None.

    None means there was no usable speech in the audio. An engine that is not
    working raises EngineError instead: the user has to hear about that one.
    """
    if RECORD_SAMPLE_RATE != WHISPER_SAMPLE_RATE:
        audio_data = resample_audio(audio_data, RECORD_SAMPLE_RATE, WHISPER_SAMPLE_RATE)

    # Normalize audio to use more dynamic range (helps whisper with quiet audio)
    audio_data = normalize_audio(audio_data)

    return clean_text(engine.transcribe(audio_data))
