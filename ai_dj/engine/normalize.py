"""LUFS loudness normalization for consistent volume across sources.

Measures integrated loudness and applies gain correction so all tracks
play at a consistent level regardless of source (SoundCloud, Spotify, local).
"""

from __future__ import annotations

import numpy as np
import pyloudnorm


TARGET_LUFS = -14.0  # Broadcast standard, good for DJ use


def measure_loudness(audio: np.ndarray, sr: int = 44100) -> float:
    """Measure integrated loudness in LUFS.

    Args:
        audio: float32 mono or stereo audio array
        sr: Sample rate

    Returns:
        Loudness in LUFS (e.g., -12.5)
    """
    meter = pyloudnorm.Meter(sr)
    if audio.ndim == 1:
        # pyloudnorm works best with float64
        return meter.integrated_loudness(audio.astype(np.float64))
    else:
        return meter.integrated_loudness(audio.astype(np.float64))


def compute_gain_db(current_lufs: float, target_lufs: float = TARGET_LUFS) -> float:
    """Compute gain adjustment in dB to reach target loudness.

    Args:
        current_lufs: Measured loudness of the track
        target_lufs: Target loudness (default -14 LUFS)

    Returns:
        Gain in dB (positive = louder, negative = quieter)
    """
    if current_lufs == float("-inf") or np.isnan(current_lufs):
        return 0.0
    return target_lufs - current_lufs


def db_to_linear(db: float) -> float:
    """Convert dB gain to linear multiplier."""
    return 10 ** (db / 20.0)


def apply_gain(audio: np.ndarray, gain_db: float) -> np.ndarray:
    """Apply gain correction to audio.

    Args:
        audio: Audio array (any shape)
        gain_db: Gain in dB

    Returns:
        Gain-adjusted audio (clipped to [-1, 1])
    """
    multiplier = db_to_linear(gain_db)
    result = audio * multiplier
    return np.clip(result, -1.0, 1.0).astype(np.float32)


def normalize_audio(
    audio: np.ndarray,
    sr: int = 44100,
    target_lufs: float = TARGET_LUFS,
) -> tuple[np.ndarray, float]:
    """Measure and normalize audio to target loudness.

    Returns:
        (normalized_audio, gain_applied_db)
    """
    current = measure_loudness(audio, sr)
    gain = compute_gain_db(current, target_lufs)

    # Limit gain to prevent extreme corrections
    gain = max(-12.0, min(12.0, gain))

    return apply_gain(audio, gain), gain
