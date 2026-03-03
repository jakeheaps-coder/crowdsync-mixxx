"""Energy curve management for wedding/event DJ sets.

Phase-aware: consumes constraints from EventTimeline.
Wave-based: during open dancing, follows a multi-peak wave pattern.
Crowd-responsive: adjusts based on perception fusion + Gemini.
No slow dances: breathers use mid-tempo grooves (5/10), not ballads.

The tension/release cycle is the core principle:
- 3 songs building energy → 1 song groove dip (not a slow dance)
- Peak sustain: max 6-8 songs → then wind down
- Never flatline at same energy for >3 songs
"""

from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class EnergyState:
    """Current energy state."""
    current_energy: float = 0.5
    target_energy: float = 0.5
    target_bpm_range: tuple[float, float] = (100, 130)
    crowd_energy: float = 0.5
    crowd_mood: str = "neutral"
    gemini_energy_suggestion: Optional[float] = None
    gemini_genre_suggestion: Optional[str] = None
    tracks_played: int = 0
    tracks_at_current_level: int = 0  # Anti-flatline counter
    last_energy_direction: str = "up"  # "up" | "down" | "hold"
    consecutive_same_direction: int = 0


class EnergyCurveManager:
    """Manages wave-based energy for wedding/event DJ sets."""

    def __init__(self):
        self.state = EnergyState()
        self._energy_nudge: float = 0.0
        self._recent_energies: list[float] = []

    def nudge_energy(self, direction: float) -> None:
        """User nudge: +1 = more energy, -1 = less."""
        self._energy_nudge = max(-0.2, min(0.2, self._energy_nudge + direction * 0.05))

    def update_crowd(
        self,
        crowd_energy: float,
        crowd_mood: str = "neutral",
        gemini_energy: Optional[float] = None,
        gemini_genre: Optional[str] = None,
    ) -> None:
        """Update with latest crowd perception data."""
        self.state.crowd_energy = crowd_energy
        self.state.crowd_mood = crowd_mood
        if gemini_energy is not None:
            self.state.gemini_energy_suggestion = gemini_energy
        if gemini_genre is not None:
            self.state.gemini_genre_suggestion = gemini_genre

    def get_target(self, phase_constraints: dict) -> dict:
        """Get current target energy and constraints, respecting the event phase.

        Args:
            phase_constraints: Output from EventTimeline.get_constraints()

        Returns:
            Dict with target_energy, energy_range, bpm_range, genres, etc.
        """
        phase = phase_constraints.get("phase", "open_dancing")

        # Special phases: return the phase's fixed energy
        if phase_constraints.get("is_special_moment") or phase_constraints.get("is_music_off"):
            return {
                "target_energy": phase_constraints.get("energy_target", 0.5),
                "energy_range": phase_constraints.get("energy_range", (0.3, 0.7)),
                "bpm_range": phase_constraints.get("bpm_range", (90, 140)),
                "genres": phase_constraints.get("genres", []),
                "phase": phase,
                "crowd_energy": self.state.crowd_energy,
                "crowd_mood": self.state.crowd_mood,
                "is_special": True,
            }

        # Background phases (cocktail, dinner): low energy, no wave
        if phase_constraints.get("is_background"):
            target = phase_constraints.get("energy_target", 0.25)
            return {
                "target_energy": target,
                "energy_range": (max(0, target - 0.1), min(1, target + 0.1)),
                "bpm_range": phase_constraints.get("bpm_range", (85, 115)),
                "genres": phase_constraints.get("genres", []),
                "phase": phase,
                "crowd_energy": self.state.crowd_energy,
                "crowd_mood": self.state.crowd_mood,
                "is_special": False,
            }

        # Open dancing: wave-based energy with tension/release
        return self._compute_wave_target(phase_constraints)

    def _compute_wave_target(self, constraints: dict) -> dict:
        """Compute wave-based energy target for open dancing."""
        # Get base target from the current wave segment
        base_energy = constraints.get("energy_target", 0.7)
        energy_range = constraints.get("energy_range", (0.5, 0.9))

        # Apply tension/release pattern
        target = self._apply_tension_release(base_energy, energy_range)

        # Crowd feedback — if crowd energy diverges, adjust
        crowd_delta = self.state.crowd_energy - target
        if abs(crowd_delta) > 0.15:
            # Stronger response than before — 50% adjustment toward crowd
            target += crowd_delta * 0.5

        # Gemini suggestion
        if self.state.gemini_energy_suggestion is not None:
            gemini_target = self.state.gemini_energy_suggestion / 100.0
            target = target * 0.6 + gemini_target * 0.4  # 40% Gemini influence

        # User nudge
        target += self._energy_nudge

        # Clamp to wave energy range (with small overflow)
        target = max(energy_range[0] - 0.05, min(energy_range[1] + 0.05, target))

        # Genres — start with phase genres, add Gemini suggestion
        genres = list(constraints.get("genres", []))
        if self.state.gemini_genre_suggestion:
            genres = [self.state.gemini_genre_suggestion] + genres

        self.state.target_energy = target

        return {
            "target_energy": round(target, 3),
            "energy_range": (
                round(max(0, target - 0.12), 3),
                round(min(1, target + 0.12), 3),
            ),
            "bpm_range": constraints.get("bpm_range", (100, 140)),
            "genres": genres,
            "phase": constraints.get("phase", "open_dancing"),
            "wave": constraints.get("wave"),
            "crowd_energy": round(self.state.crowd_energy, 3),
            "crowd_mood": self.state.crowd_mood,
            "is_special": False,
        }

    def _apply_tension_release(self, base: float, energy_range: tuple[float, float]) -> float:
        """Apply tension/release micro-pattern within the wave.

        Rule: 3 songs building → 1 song groove dip (mid-tempo, NOT slow)
        Never flatline at same level for >3 songs.
        """
        tracks = self.state.tracks_at_current_level

        # Anti-flatline: if we've been at the same level for 3+ songs, force a change
        if tracks >= 3:
            if self.state.last_energy_direction == "up":
                # We've been rising — dip for one song
                return max(energy_range[0], base - 0.15)
            elif self.state.last_energy_direction == "down":
                # We've been dipping — time to rise
                return min(energy_range[1], base + 0.1)

        # Prevent too many consecutive moves in the same direction
        if self.state.consecutive_same_direction >= 4:
            if self.state.last_energy_direction == "up":
                return max(energy_range[0], base - 0.1)  # Force a breather
            else:
                return min(energy_range[1], base + 0.1)  # Force a rise

        # Small random variation to avoid robotic precision (±5%)
        jitter = random.uniform(-0.05, 0.05)
        return base + jitter

    def record_transition(self, energy_of_new_track: float) -> None:
        """Record that a transition happened — update anti-flatline tracking."""
        prev = self.state.current_energy
        self.state.current_energy = energy_of_new_track
        self.state.tracks_played += 1
        self._recent_energies.append(energy_of_new_track)
        if len(self._recent_energies) > 20:
            self._recent_energies.pop(0)

        # Track energy direction
        delta = energy_of_new_track - prev
        if abs(delta) < 0.05:
            new_direction = "hold"
        elif delta > 0:
            new_direction = "up"
        else:
            new_direction = "down"

        if new_direction == self.state.last_energy_direction:
            self.state.consecutive_same_direction += 1
            self.state.tracks_at_current_level += 1
        else:
            self.state.consecutive_same_direction = 1
            self.state.tracks_at_current_level = 1
            self.state.last_energy_direction = new_direction
