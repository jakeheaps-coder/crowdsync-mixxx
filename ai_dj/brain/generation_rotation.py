"""Era rotation: manages music era distribution based on crowd age detection.

Weighted heavily toward modern music (2018-2026) for young crowds.
Dynamically adjusts based on Gemini's crowd age estimation from the camera feed.
"""

from __future__ import annotations

import logging
import time
from collections import Counter
from pathlib import Path
from typing import Optional

import yaml

logger = logging.getLogger(__name__)

CONFIG_DIR = Path(__file__).parent.parent / "config"

# Era boundaries
ERAS = {
    "current_2018_2026": (2018, 2026),
    "recent_2008_2017": (2008, 2017),
    "early_2000s": (2000, 2007),
    "classics_pre_2000": (1900, 1999),
}

# Genre cycling order within open dancing
GENRE_CYCLE = ["pop", "hip-hop", "r&b", "dance", "latin pop", "afrobeats"]


def year_to_era(year: int | None) -> str:
    """Map a year to an era key."""
    if year is None:
        return "current_2018_2026"
    for era, (start, end) in ERAS.items():
        if start <= year <= end:
            return era
    return "current_2018_2026"


def decade_from_year(year: int | None) -> str:
    """Map a year to a decade string (e.g., '2010s')."""
    if year is None:
        return "2020s"
    decade = (year // 10) * 10
    return f"{decade}s"


class EraRotation:
    """Manages era distribution and genre cycling for track selection."""

    def __init__(self):
        self._era_weights: dict[str, dict[str, float]] = {}
        self._current_age: str = "late_20s"
        self._age_confidence: float = 0.0
        self._played_eras: list[str] = []  # Track which eras have been played
        self._played_genres: list[str] = []  # Track genre cycling
        self._genre_cycle_idx: int = 0
        self._last_throwback_count: int = 0  # Songs since last pre-2000 track

    def load_config(self, config_path: Optional[str | Path] = None) -> None:
        """Load era weights from config."""
        if config_path is None:
            config_path = CONFIG_DIR / "wedding_template.yaml"

        path = Path(config_path)
        if path.exists():
            with open(path) as f:
                data = yaml.safe_load(f)
            self._era_weights = data.get("era_weights", {})
            logger.info(f"Loaded era weights for {len(self._era_weights)} age profiles")

    def update_crowd_age(self, age_estimate: str, confidence: float = 0.5) -> None:
        """Update crowd age from Gemini vision detection."""
        valid_ages = {"teens", "early_20s", "late_20s", "thirties", "forties", "mixed"}
        if age_estimate in valid_ages:
            self._current_age = age_estimate
            self._age_confidence = confidence
            logger.info(f"Crowd age updated: {age_estimate} (confidence: {confidence:.1%})")

    def get_era_weights(self) -> dict[str, float]:
        """Get current era weight distribution based on crowd age."""
        weights = self._era_weights.get(self._current_age)
        if not weights:
            weights = self._era_weights.get("default", {
                "current_2018_2026": 0.60,
                "recent_2008_2017": 0.25,
                "early_2000s": 0.10,
                "classics_pre_2000": 0.05,
            })

        # Rebalance based on what's been underserved
        if len(self._played_eras) >= 5:
            played_counts = Counter(self._played_eras[-20:])
            total = sum(played_counts.values())
            for era, target_weight in weights.items():
                actual = played_counts.get(era, 0) / max(total, 1)
                if actual < target_weight * 0.5:
                    # This era is underserved — boost it
                    weights[era] = min(weights[era] * 1.5, 0.8)

            # Re-normalize
            total_w = sum(weights.values())
            if total_w > 0:
                weights = {k: v / total_w for k, v in weights.items()}

        return weights

    def score_era(self, track_year: int | None) -> float:
        """Score a track based on how well its era fits current targets.

        Returns 0.0-1.0.
        """
        era = year_to_era(track_year)
        weights = self.get_era_weights()
        target_weight = weights.get(era, 0.05)

        # Base score from weight
        score = min(1.0, target_weight * 3)  # Scale so 0.33+ → 1.0

        # Bonus if this era is underserved
        if len(self._played_eras) >= 3:
            recent = self._played_eras[-10:]
            era_count = recent.count(era)
            expected = len(recent) * target_weight
            if era_count < expected * 0.5:
                score = min(1.0, score + 0.2)

        # Penalty for pre-2000 if we just played one
        if era == "classics_pre_2000" and self._last_throwback_count < 8:
            score *= 0.3  # Heavy penalty — wait 8+ songs between throwbacks

        return round(score, 3)

    def record_played(self, track_year: int | None, genre: str = "") -> None:
        """Record that a track was played."""
        era = year_to_era(track_year)
        self._played_eras.append(era)

        if genre:
            self._played_genres.append(genre.lower())

        if era == "classics_pre_2000":
            self._last_throwback_count = 0
        else:
            self._last_throwback_count += 1

    def get_next_genre_suggestion(self) -> str:
        """Get the next genre in the cycling rotation."""
        # Check what's been played recently
        if len(self._played_genres) >= 3:
            last_3 = [g for g in self._played_genres[-3:]]
            # If last 3 are same genre, force a change
            if len(set(last_3)) == 1:
                # Advance the cycle past the repeated genre
                current = last_3[0]
                for i, g in enumerate(GENRE_CYCLE):
                    if g != current:
                        self._genre_cycle_idx = i
                        break

        genre = GENRE_CYCLE[self._genre_cycle_idx % len(GENRE_CYCLE)]
        self._genre_cycle_idx += 1
        return genre

    def score_genre_rotation(self, genre: str) -> float:
        """Score how well a genre fits the current rotation.

        Penalizes playing the same genre as the last 3 tracks.
        """
        if not genre:
            return 0.5

        genre_lower = genre.lower()
        if len(self._played_genres) < 2:
            return 0.8  # Too early to penalize

        # Count same genre in recent history
        recent = [g for g in self._played_genres[-4:]]
        same_count = sum(1 for g in recent if g == genre_lower)

        if same_count == 0:
            return 1.0  # Fresh genre
        elif same_count == 1:
            return 0.7
        elif same_count == 2:
            return 0.4  # Getting repetitive
        else:
            return 0.1  # Too much of the same

    def get_state(self) -> dict:
        """Get rotation state for debugging/UI."""
        return {
            "crowd_age": self._current_age,
            "age_confidence": self._age_confidence,
            "era_weights": self.get_era_weights(),
            "songs_since_throwback": self._last_throwback_count,
            "genre_cycle_position": GENRE_CYCLE[self._genre_cycle_idx % len(GENRE_CYCLE)],
            "recent_eras": self._played_eras[-10:],
            "recent_genres": self._played_genres[-10:],
        }
