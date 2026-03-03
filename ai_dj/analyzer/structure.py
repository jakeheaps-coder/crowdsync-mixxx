"""Song structure analysis: intro/outro, vocal sections, drops/breakdowns."""

from __future__ import annotations

import json
import numpy as np
import librosa


def analyze_structure(y: np.ndarray, sr: int = 44100) -> dict:
    """Detect song structure for DJ transition decisions.

    Returns intro_end, outro_start, first vocal section, and drop points.
    """
    duration = len(y) / sr

    # Compute RMS energy in ~1-second windows
    hop = sr  # 1 second
    frame_length = sr * 2  # 2 second window
    rms = librosa.feature.rms(y=y, frame_length=frame_length, hop_length=hop)[0]
    rms_times = np.arange(len(rms)) * (hop / sr)

    # Normalize RMS to 0-1
    if rms.max() > 0:
        rms_norm = rms / rms.max()
    else:
        rms_norm = rms

    # --- Intro detection ---
    # Intro ends when energy first exceeds 40% of max for at least 3 seconds
    intro_end = _find_energy_onset(rms_norm, rms_times, threshold=0.4, min_duration=3.0)

    # --- Outro detection ---
    # Outro starts when energy drops below 40% of max and stays there
    outro_start = _find_energy_offset(rms_norm, rms_times, threshold=0.4, min_duration=3.0)

    # --- Vocal detection ---
    # Vocals are typically 300Hz-3kHz. Check spectral energy in that range.
    first_vocal = _detect_first_vocal(y, sr)

    # --- Drop points ---
    # Drops are significant energy increases after a dip (breakdown → drop)
    drops = _detect_drops(rms_norm, rms_times)

    return {
        "intro_end_sec": round(intro_end, 2) if intro_end else None,
        "outro_start_sec": round(outro_start, 2) if outro_start else None,
        "first_vocal_sec": round(first_vocal, 2) if first_vocal else None,
        "drop_points_json": json.dumps([round(t, 2) for t in drops]),
    }


def _find_energy_onset(
    rms_norm: np.ndarray, times: np.ndarray, threshold: float, min_duration: float
) -> float | None:
    """Find the first time energy exceeds threshold for min_duration seconds."""
    above = rms_norm > threshold
    count = 0
    for i, is_above in enumerate(above):
        if is_above:
            count += 1
            if count >= min_duration and i < len(times):
                # Return the start of this sustained section
                return float(times[max(0, i - int(min_duration))])
        else:
            count = 0
    return 0.0  # If never found, assume no distinct intro


def _find_energy_offset(
    rms_norm: np.ndarray, times: np.ndarray, threshold: float, min_duration: float
) -> float | None:
    """Find the last time energy drops below threshold and stays there."""
    above = rms_norm > threshold
    # Walk backwards
    count = 0
    for i in range(len(above) - 1, -1, -1):
        if not above[i]:
            count += 1
        else:
            if count >= min_duration:
                return float(times[min(i + 1, len(times) - 1)])
            count = 0
    return float(times[-1]) if len(times) > 0 else None


def _detect_first_vocal(y: np.ndarray, sr: int) -> float | None:
    """Detect first vocal section by analyzing spectral energy in vocal range (300Hz-3kHz).

    Uses spectral centroid and bandwidth to identify vocal-like content.
    """
    # Compute mel spectrogram
    S = librosa.feature.melspectrogram(y=y, sr=sr, n_mels=128, hop_length=sr)

    # Vocal frequency range in mel bins (approximately)
    mel_freqs = librosa.mel_frequencies(n_mels=128, fmax=sr / 2)
    vocal_low = np.searchsorted(mel_freqs, 300)
    vocal_high = np.searchsorted(mel_freqs, 3000)

    # Energy in vocal range vs total
    vocal_energy = S[vocal_low:vocal_high, :].sum(axis=0)
    total_energy = S.sum(axis=0)

    # Vocal ratio (how much of the energy is in vocal frequencies)
    with np.errstate(divide="ignore", invalid="ignore"):
        vocal_ratio = np.where(total_energy > 0, vocal_energy / total_energy, 0)

    # Find first section where vocal ratio exceeds 0.3 for at least 2 seconds
    threshold = 0.3
    count = 0
    for i, ratio in enumerate(vocal_ratio):
        if ratio > threshold:
            count += 1
            if count >= 2:
                return float(max(0, i - 2))  # Return time in seconds (hop=sr)
        else:
            count = 0

    return None


def _detect_drops(rms_norm: np.ndarray, times: np.ndarray) -> list[float]:
    """Detect drop points: significant energy increases after a dip.

    A drop is where energy goes from <0.3 to >0.7 within 4 seconds.
    """
    drops = []
    in_dip = False
    dip_start = 0

    for i, val in enumerate(rms_norm):
        if val < 0.3:
            if not in_dip:
                in_dip = True
                dip_start = i
        elif val > 0.7 and in_dip:
            # Check if the dip lasted at least 2 seconds
            if i < len(times) and dip_start < len(times):
                dip_duration = times[i] - times[dip_start]
                if 2.0 <= dip_duration <= 16.0:
                    drops.append(float(times[i]))
            in_dip = False
        elif val > 0.5:
            in_dip = False

    return drops
