"""CrowdSync Phrase Matching — detect musical phrase boundaries for DJ transitions.

Professional DJs don't transition at random points. They align transitions
to phrase boundaries (every 8 or 16 beats) where musical sections change.
This module analyzes audio to find those boundaries.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import librosa
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class PhraseMarker:
    """A detected phrase boundary."""
    time_sec: float
    strength: float  # 0-1, how strong the boundary is
    beat_num: int  # which beat number this falls on


def detect_phrase_boundaries(
    audio: np.ndarray,
    sr: int = 44100,
    bpm: float = 120.0,
    min_phrase_beats: int = 8,
) -> list[PhraseMarker]:
    """Find phrase boundaries using spectral flux at beat positions.

    Algorithm:
    1. Get beat positions from BPM
    2. Compute spectral flux (how much the spectrum changes over time)
    3. Sample spectral flux at each beat position
    4. Look for beats where flux > mean + 1.5*std (significant musical change)
    5. Filter to only keep boundaries >= min_phrase_beats apart
    6. If no strong boundaries found, default to every 16 beats

    Returns: sorted list of PhraseMarkers
    """
    # Get beat times
    beat_frames = librosa.beat.beat_track(y=audio, sr=sr, bpm=bpm, units="frames")[1]
    beat_times = librosa.frames_to_time(beat_frames, sr=sr)

    if len(beat_times) < 4:
        return []

    # Compute spectral flux (onset strength envelope)
    onset_env = librosa.onset.onset_strength(y=audio, sr=sr)
    onset_times = librosa.times_like(onset_env, sr=sr)

    # Also compute RMS energy at beat positions
    rms = librosa.feature.rms(y=audio)[0]
    rms_times = librosa.times_like(rms, sr=sr)

    # Compute spectral contrast changes at beat positions
    contrast = librosa.feature.spectral_contrast(y=audio, sr=sr)
    contrast_mean = np.mean(contrast, axis=0)
    contrast_times = librosa.times_like(contrast_mean, sr=sr)

    # For each beat, compute a "change score" — how different the music is
    # compared to the previous beat
    change_scores = []
    for i, bt in enumerate(beat_times):
        if i == 0:
            change_scores.append(0.0)
            continue

        # Find nearest onset envelope frame
        idx = np.argmin(np.abs(onset_times - bt))
        prev_idx = max(0, idx - 4)

        # Onset strength change
        onset_change = abs(float(onset_env[idx]) - float(onset_env[prev_idx]))

        # RMS energy change
        rms_idx = np.argmin(np.abs(rms_times - bt))
        rms_prev = max(0, rms_idx - 4)
        rms_change = abs(float(rms[rms_idx]) - float(rms[rms_prev]))

        # Spectral contrast change
        c_idx = np.argmin(np.abs(contrast_times - bt))
        c_prev = max(0, c_idx - 4)
        contrast_change = float(np.mean(np.abs(contrast_mean[c_idx] - contrast_mean[c_prev])))

        # Combined score (weighted)
        score = 0.4 * onset_change + 0.3 * rms_change * 10 + 0.3 * contrast_change
        change_scores.append(score)

    scores = np.array(change_scores)
    if len(scores) < 2 or np.std(scores) == 0:
        # No variation — return every 16 beats
        return _default_phrases(beat_times, 16)

    # Threshold: significant changes
    threshold = np.mean(scores) + 1.5 * np.std(scores)
    candidates = []
    for i, (bt, score) in enumerate(zip(beat_times, scores)):
        if score > threshold:
            candidates.append(PhraseMarker(
                time_sec=float(bt),
                strength=min(1.0, float(score / (np.max(scores) + 1e-6))),
                beat_num=i,
            ))

    if not candidates:
        return _default_phrases(beat_times, 16)

    # Filter: keep only boundaries at least min_phrase_beats apart
    filtered = [candidates[0]]
    for pm in candidates[1:]:
        if pm.beat_num - filtered[-1].beat_num >= min_phrase_beats:
            filtered.append(pm)

    if len(filtered) < 2:
        return _default_phrases(beat_times, 16)

    logger.debug(f"Found {len(filtered)} phrase boundaries")
    return filtered


def _default_phrases(beat_times: np.ndarray, every_n: int) -> list[PhraseMarker]:
    """Fallback: return a phrase marker every N beats."""
    markers = []
    for i in range(0, len(beat_times), every_n):
        markers.append(PhraseMarker(
            time_sec=float(beat_times[i]),
            strength=0.5,
            beat_num=i,
        ))
    return markers


def find_mix_out_on_phrase(
    phrase_times: list[PhraseMarker],
    current_sec: float,
    min_remaining: float = 8.0,
) -> float:
    """Find the next phrase boundary that's at least min_remaining seconds away.

    This is where the transition should START — at a musically
    meaningful point rather than a fixed countdown.
    """
    target = current_sec + min_remaining
    for pm in phrase_times:
        if pm.time_sec > target:
            return pm.time_sec
    # Fallback: fixed offset
    return current_sec + min_remaining


def find_best_cue_phrase(
    phrase_times: list[PhraseMarker],
    cue_in_sec: float,
) -> float:
    """Snap a cue-in point to the nearest phrase boundary.

    Ensures the incoming track starts at a musically meaningful point.
    """
    if not phrase_times:
        return cue_in_sec

    # Find nearest phrase boundary to the requested cue point
    best = min(phrase_times, key=lambda pm: abs(pm.time_sec - cue_in_sec))

    # Only snap if within 4 seconds (don't move the cue too far)
    if abs(best.time_sec - cue_in_sec) < 4.0:
        return best.time_sec

    return cue_in_sec
