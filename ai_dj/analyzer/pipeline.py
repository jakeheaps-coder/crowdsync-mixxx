"""Track analysis pipeline: BPM, key, energy, loudness, beat grid."""

from __future__ import annotations

import json
import time
import numpy as np
from pathlib import Path
from typing import Optional

import librosa
import pyloudnorm


def analyze_track(
    audio_path: Optional[str | Path] = None,
    y: Optional[np.ndarray] = None,
    sr: int = 44100,
) -> dict:
    """Analyze a track for DJ-relevant features.

    Accepts either a file path or a pre-loaded audio array.
    Returns a dict compatible with TrackRecord fields.
    """
    start = time.time()

    # Load audio
    if y is None:
        if audio_path is None:
            raise ValueError("Must provide either audio_path or y (audio array)")
        y, sr = librosa.load(str(audio_path), sr=sr, mono=True)

    duration = len(y) / sr

    # BPM + beat grid
    tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr, units="frames")
    bpm = float(np.atleast_1d(tempo)[0])
    beat_times = librosa.frames_to_time(beat_frames, sr=sr).tolist()

    # Phrase boundaries (every 16 beats = 4 bars in 4/4)
    phrase_grid = []
    for i in range(0, len(beat_times), 16):
        if i < len(beat_times):
            phrase_grid.append(beat_times[i])

    # Key detection via chroma
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    key_raw, key_camelot = _detect_key(chroma)

    # Energy (RMS-based, 0-1 normalized)
    rms = librosa.feature.rms(y=y)[0]
    energy = float(np.clip(np.mean(rms) / 0.15, 0, 1))  # 0.15 is a rough normalizer

    # Loudness (LUFS)
    meter = pyloudnorm.Meter(sr)
    # pyloudnorm needs at least 0.4s of audio
    if len(y) > int(sr * 0.4):
        # Needs stereo or mono float64
        loudness = meter.integrated_loudness(y.astype(np.float64))
    else:
        loudness = -24.0  # fallback

    elapsed = time.time() - start

    return {
        "bpm": round(bpm, 1),
        "key": key_camelot,
        "key_raw": key_raw,
        "energy": round(energy, 3),
        "loudness_lufs": round(loudness, 1),
        "duration_sec": round(duration, 2),
        "beat_grid_json": json.dumps([round(t, 4) for t in beat_times]),
        "phrase_grid_json": json.dumps([round(t, 4) for t in phrase_grid]),
        "analyzed_at": time.time(),
        "_analysis_time_sec": round(elapsed, 2),
    }


def analyze_quick(
    y: np.ndarray,
    sr: int = 44100,
    seconds: int = 30,
) -> dict:
    """Quick analysis on the first N seconds of audio.

    Used for on-the-fly analysis of streaming tracks while they buffer.
    Returns BPM, key, and loudness (no beat grid or structure).
    """
    samples = min(len(y), sr * seconds)
    y_short = y[:samples]

    tempo, _ = librosa.beat.beat_track(y=y_short, sr=sr)
    bpm = float(np.atleast_1d(tempo)[0])

    chroma = librosa.feature.chroma_cqt(y=y_short, sr=sr)
    key_raw, key_camelot = _detect_key(chroma)

    rms = librosa.feature.rms(y=y_short)[0]
    energy = float(np.clip(np.mean(rms) / 0.15, 0, 1))

    meter = pyloudnorm.Meter(sr)
    if len(y_short) > int(sr * 0.4):
        loudness = meter.integrated_loudness(y_short.astype(np.float64))
    else:
        loudness = -24.0

    return {
        "bpm": round(bpm, 1),
        "key": key_camelot,
        "key_raw": key_raw,
        "energy": round(energy, 3),
        "loudness_lufs": round(loudness, 1),
    }


# --- Key detection ---

# Krumhansl-Schmuckler key profiles
_MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])

_KEY_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# Camelot wheel mapping
_CAMELOT = {
    "C major": "8B", "G major": "9B", "D major": "10B", "A major": "11B",
    "E major": "12B", "B major": "1B", "F# major": "2B", "C# major": "3B",
    "G# major": "4B", "D# major": "5B", "A# major": "6B", "F major": "7B",
    "A minor": "8A", "E minor": "9A", "B minor": "10A", "F# minor": "11A",
    "C# minor": "12A", "G# minor": "1A", "D# minor": "2A", "A# minor": "3A",
    "F minor": "4A", "C minor": "5A", "G minor": "6A", "D minor": "7A",
}


def _detect_key(chroma: np.ndarray) -> tuple[str, str]:
    """Detect musical key from chroma features. Returns (key_raw, camelot)."""
    chroma_avg = np.mean(chroma, axis=1)

    best_corr = -1.0
    best_key = "C major"

    for i in range(12):
        major_shifted = np.roll(_MAJOR_PROFILE, i)
        minor_shifted = np.roll(_MINOR_PROFILE, i)

        corr_major = float(np.corrcoef(chroma_avg, major_shifted)[0, 1])
        corr_minor = float(np.corrcoef(chroma_avg, minor_shifted)[0, 1])

        if corr_major > best_corr:
            best_corr = corr_major
            best_key = f"{_KEY_NAMES[i]} major"
        if corr_minor > best_corr:
            best_corr = corr_minor
            best_key = f"{_KEY_NAMES[i]} minor"

    camelot = _CAMELOT.get(best_key, "1A")
    return best_key, camelot
