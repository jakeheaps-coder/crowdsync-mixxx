"""Smart cue point calculator: finds the best play window for each track.

NOT a fixed duration. The window adapts to the track's structure:
- A track with one 40-second banger section gets a 40-second window
- A track that sustains energy for 2 minutes gets a longer window
- Cue-in lands on a high-energy moment (drop, kick-in)
- Mix-out lands while energy is still high (before the breakdown)

The auto-DJ loop separately handles crowd-reactive early bailout.
"""

from __future__ import annotations

import numpy as np
import librosa


def compute_cue_points(
    y: np.ndarray,
    sr: int = 44100,
    min_play_sec: float = 30.0,
    max_play_sec: float = 150.0,
    energy_threshold: float = 0.55,
) -> dict:
    """Find the optimal DJ play window based on the track's energy structure.

    Instead of a fixed target duration, this finds the longest sustained
    high-energy section and sets cue points around it.

    Returns:
        {
            "cue_in_sec": float,
            "mix_out_sec": float,
            "play_duration_sec": float,
            "energy_profile": list[float],  # 1-sec energy values for crowd monitoring
        }
    """
    duration = len(y) / sr

    if duration <= min_play_sec + 10:
        return _full_track(duration)

    # Compute energy profile in 1-second windows
    hop = sr
    rms = librosa.feature.rms(y=y, frame_length=sr * 2, hop_length=hop)[0]

    if rms.max() > 0:
        energy = rms / rms.max()
    else:
        return _full_track(duration)

    # Find all high-energy sections (above threshold)
    # A "high section" is a contiguous run where energy > threshold
    sections = _find_high_sections(energy, energy_threshold, min_length=8)

    if not sections:
        # No clear high section — lower threshold and try again
        sections = _find_high_sections(energy, energy_threshold * 0.7, min_length=6)

    if not sections:
        # Still nothing — just use the middle of the track
        mid = duration / 2
        play_len = min(max_play_sec, duration * 0.5)
        return {
            "cue_in_sec": round(max(0, mid - play_len / 2), 2),
            "mix_out_sec": round(min(duration, mid + play_len / 2), 2),
            "play_duration_sec": round(play_len, 2),
            "energy_profile": energy.tolist(),
        }

    # Pick the best section: longest + highest average energy
    best = max(sections, key=lambda s: (s[1] - s[0]) * 0.6 + np.mean(energy[s[0]:s[1]]) * 0.4)
    section_start, section_end = best

    # Extend to include a lead-in (4-8 seconds before the high section starts)
    # This catches the buildup before the drop
    lead_in = 6
    cue_in = max(0, section_start - lead_in)

    # Find the natural mix-out: where energy drops after the high section
    # Look for the first significant dip after the section
    mix_out = section_end
    if section_end < len(energy) - 4:
        # Scan forward for energy drop
        for i in range(int(section_end), min(len(energy), int(section_end) + 20)):
            if energy[i] < energy_threshold * 0.7:
                mix_out = i
                break
        else:
            mix_out = min(section_end + 10, len(energy))

    # If the section itself is within another high section, extend
    # (some tracks have long sustained energy — don't cut them short)
    if mix_out - cue_in < min_play_sec:
        mix_out = min(cue_in + min_play_sec, duration)

    # Cap at max
    if mix_out - cue_in > max_play_sec:
        mix_out = cue_in + max_play_sec

    cue_in_sec = round(float(cue_in), 2)
    mix_out_sec = round(float(min(mix_out, duration)), 2)

    return {
        "cue_in_sec": cue_in_sec,
        "mix_out_sec": mix_out_sec,
        "play_duration_sec": round(mix_out_sec - cue_in_sec, 2),
        "energy_profile": energy.tolist(),
    }


def _find_high_sections(
    energy: np.ndarray,
    threshold: float,
    min_length: int = 8,
) -> list[tuple[int, int]]:
    """Find contiguous sections where energy exceeds threshold.

    Returns list of (start_idx, end_idx) tuples.
    Only returns sections longer than min_length seconds.
    """
    sections = []
    in_section = False
    start = 0

    for i, e in enumerate(energy):
        if e >= threshold:
            if not in_section:
                start = i
                in_section = True
        else:
            if in_section:
                length = i - start
                if length >= min_length:
                    sections.append((start, i))
                in_section = False

    # Handle section that runs to the end
    if in_section:
        length = len(energy) - start
        if length >= min_length:
            sections.append((start, len(energy)))

    return sections


def _full_track(duration: float) -> dict:
    return {
        "cue_in_sec": 0.0,
        "mix_out_sec": round(duration, 2),
        "play_duration_sec": round(duration, 2),
        "energy_profile": [],
    }


def compute_quick_cue(y: np.ndarray, sr: int = 44100) -> tuple[float, float]:
    """Quick version: returns (cue_in_sec, mix_out_sec)."""
    result = compute_cue_points(y, sr)
    return result["cue_in_sec"], result["mix_out_sec"]
