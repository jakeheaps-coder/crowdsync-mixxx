"""Wedding DJ rules engine: multi-dimensional track scoring for events.

Scores tracks across 7 dimensions tailored for weddings:
  - Era recency (20%): Bias toward modern music, adjusted by crowd age
  - Genre rotation (15%): Cycle through genres, penalize repetition
  - Wedding safety (10%): Thematic appropriateness (explicit is OK)
  - Crowd familiarity (20%): Recognizable songs score higher at peaks
  - Must-play urgency (10%): Unplayed must-plays get increasing priority
  - Harmonic/BPM fit (15%): DJ compatibility (relaxed for genre jumps)
  - Energy fit (10%): Match wave-based target

Anti-robotic rules:
  - Never same transition technique twice in a row
  - ±5% score randomness on top 5 candidates
  - Vary transition lengths
"""

from __future__ import annotations

import logging
import random
from dataclasses import dataclass
from typing import Optional

from analyzer.db import TrackRecord
from brain.harmonic import transition_score, compatible_keys
from brain.safety_filter import SafetyFilter
from brain.generation_rotation import EraRotation

logger = logging.getLogger(__name__)


@dataclass
class TransitionDecision:
    """Output of the rules engine for a transition."""
    next_track: TrackRecord
    score: float
    technique: str
    transition_bars: int
    cue_point_sec: float
    tempo_adjust: float
    key_compatible: bool
    reasons: list[str]


# Transition technique history for anti-robotic variation
_last_techniques: list[str] = []


def select_next_track(
    current_track: TrackRecord,
    candidates: list[TrackRecord],
    target: dict,
    safety: SafetyFilter,
    era_rotation: EraRotation,
    recently_played_ids: list[int] | None = None,
    must_play_ids: list[int] | None = None,
    max_results: int = 5,
) -> list[TransitionDecision]:
    """Score and rank candidates for the next track in a wedding set."""
    recently_played = set(recently_played_ids or [])
    must_plays = set(must_play_ids or [])
    target_energy = target.get("target_energy", 0.5)
    bpm_range = target.get("bpm_range", (90, 140))
    phase = target.get("phase", "open_dancing")

    scored: list[tuple[float, TrackRecord, list[str]]] = []

    for track in candidates:
        if track.id and track.id in recently_played:
            continue
        if not track.bpm:
            continue

        reasons = []

        # --- SAFETY CHECK (hard block) ---
        safety_score, safety_reasons = safety.score(
            track_id=track.id, title=track.title, artist=track.artist
        )
        if safety_score == 0.0:
            continue  # DNP or cringe — skip entirely

        # --- 7-DIMENSION SCORING ---

        # 1. ERA RECENCY (20%)
        track_year = _guess_year(track)
        era_score = era_rotation.score_era(track_year) * 0.20

        # 2. GENRE ROTATION (15%)
        genre_score = era_rotation.score_genre_rotation(track.genre or "") * 0.15
        if genre_score > 0.12:
            reasons.append(f"Fresh genre: {track.genre}")

        # 3. WEDDING SAFETY (10%)
        safety_dim = safety_score * 0.10

        # 4. CROWD FAMILIARITY (20%)
        familiarity = track.crowd_familiarity or 0.5
        if target_energy > 0.8:
            familiarity = min(1.0, familiarity * 1.3)  # Boost at peak
        familiarity_dim = familiarity * 0.20

        # 5. MUST-PLAY URGENCY (10%)
        must_play_dim = (1.0 if track.id and track.id in must_plays else 0.5) * 0.10
        if track.id and track.id in must_plays:
            reasons.append("MUST-PLAY")

        # 6. HARMONIC/BPM FIT (15%)
        harmonic = transition_score(
            key_a=current_track.key or "",
            key_b=track.key or "",
            bpm_a=current_track.bpm or 120,
            bpm_b=track.bpm or 120,
            energy_a=current_track.energy or 0.5,
            energy_b=track.energy or 0.5,
            target_energy=target_energy,
        )
        # Relax for genre jumps
        if track.genre and current_track.genre and track.genre != current_track.genre:
            harmonic = max(harmonic, 0.5)
        harmonic_dim = harmonic * 0.15

        # 7. ENERGY FIT (10%)
        if track.energy is not None:
            energy_diff = abs(track.energy - target_energy)
            energy_fit = max(0, 1.0 - energy_diff * 2.5)
        else:
            energy_fit = 0.5
        energy_dim = energy_fit * 0.10

        total = era_score + genre_score + safety_dim + familiarity_dim + must_play_dim + harmonic_dim + energy_dim
        scored.append((total, track, reasons))

    scored.sort(key=lambda x: x[0], reverse=True)

    # ANTI-ROBOTIC: jitter top 5
    for i in range(min(5, len(scored))):
        s, t, r = scored[i]
        scored[i] = (s + random.uniform(-0.05, 0.05), t, r)
    scored.sort(key=lambda x: x[0], reverse=True)

    results = []
    for score, track, reasons in scored[:max_results]:
        technique = _pick_technique(current_track, track, target_energy, phase)
        results.append(TransitionDecision(
            next_track=track,
            score=round(max(0, score), 3),
            technique=technique,
            transition_bars=_pick_bars(technique),
            cue_point_sec=_pick_cue(track),
            tempo_adjust=round((current_track.bpm or 120) - (track.bpm or 120), 1),
            key_compatible=track.key in compatible_keys(current_track.key or "")[:4],
            reasons=reasons,
        ))

    return results


def _pick_technique(current: TrackRecord, incoming: TrackRecord, energy: float, phase: str) -> str:
    """Pick transition technique with anti-robotic variation."""
    global _last_techniques

    if phase in ("first_dance", "parent_dances", "toasts", "last_dance"):
        return "clean_stop"

    bpm_diff = abs((current.bpm or 120) - (incoming.bpm or 120))
    genre_change = bool(current.genre and incoming.genre and current.genre != incoming.genre)
    energy_delta = (incoming.energy or 0.5) - (current.energy or 0.5)

    if bpm_diff > 15:
        preferred = "hard_cut"
    elif genre_change:
        preferred = "hard_cut"
    elif energy_delta > 0.3 and energy > 0.7:
        preferred = "crash_in"
    elif energy_delta < -0.2:
        preferred = "slow_fade"
    else:
        preferred = "bass_swap"

    # Anti-robotic: avoid repeating
    if _last_techniques and _last_techniques[-1] == preferred:
        alts = {"bass_swap": ["crossfade", "hard_cut"], "hard_cut": ["bass_swap", "crash_in"],
                "crash_in": ["hard_cut", "bass_swap"], "slow_fade": ["crossfade", "bass_swap"],
                "crossfade": ["bass_swap", "slow_fade"]}
        preferred = random.choice(alts.get(preferred, ["bass_swap"]))

    _last_techniques.append(preferred)
    if len(_last_techniques) > 10:
        _last_techniques.pop(0)

    return preferred


def _pick_bars(technique: str) -> int:
    base = {"hard_cut": 0, "crash_in": 0, "clean_stop": 0, "slow_fade": 16, "bass_swap": 16, "crossfade": 8}.get(technique, 16)
    if base == 0:
        return 0
    roll = random.random()
    if roll < 0.2:
        return max(4, base // 2)
    elif roll < 0.9:
        return base
    return base * 2


def _pick_cue(track: TrackRecord) -> float:
    if track.intro_end_sec and track.intro_end_sec > 0:
        return 0.0
    if random.random() < 0.2 and track.first_vocal_sec and track.first_vocal_sec > 10:
        return max(0, track.first_vocal_sec - 4.0)
    return 0.0


def _guess_year(track: TrackRecord) -> int | None:
    if hasattr(track, "decade") and track.decade:
        try:
            return int(track.decade.replace("s", "")) + 5
        except ValueError:
            pass
    return None
