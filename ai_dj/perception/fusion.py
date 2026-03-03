"""Perception fusion: combines all crowd signals into a unified energy score.

Fuses local fast signals (optical flow, audio RMS) with Gemini reasoning layer.
Outputs a single crowd_energy_score (0-100) plus mood and event data.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class CrowdState:
    """Fused crowd perception state."""
    energy: float = 50.0           # 0-100 fused score
    energy_visual: float = 50.0    # From optical flow
    energy_audio: float = 50.0     # From crowd mic RMS
    energy_gemini: float = 50.0    # From Gemini Live reasoning
    mood: str = "neutral"          # From Gemini (only source of mood)
    events: list[str] = field(default_factory=list)  # e.g., ["cheering", "hands_up"]
    gemini_genre_suggestion: Optional[str] = None
    gemini_energy_trajectory: Optional[str] = None  # "up" | "down" | "hold"
    brightness: float = 50.0       # Spectral brightness from crowd audio
    crowd_age_estimate: str = "late_20s"  # From Gemini vision
    crowd_age_confidence: float = 0.0
    floor_count: int = 0
    last_updated: float = field(default_factory=time.time)


class PerceptionFusion:
    """Fuses all perception signals into a single crowd state."""

    def __init__(
        self,
        weight_visual: float = 0.35,
        weight_audio: float = 0.35,
        weight_gemini: float = 0.30,
    ):
        self.w_vis = weight_visual
        self.w_aud = weight_audio
        self.w_gem = weight_gemini
        self.state = CrowdState()
        self._gemini_last_update: float = 0.0

    def update_visual(self, energy_visual: float) -> None:
        """Update with latest optical flow energy (0-100)."""
        self.state.energy_visual = energy_visual
        self._recompute()

    def update_audio(self, energy_audio: float, brightness: float = 50.0) -> None:
        """Update with latest crowd audio energy (0-100)."""
        self.state.energy_audio = energy_audio
        self.state.brightness = brightness
        self._recompute()

    def update_gemini(
        self,
        energy: float,
        mood: str = "neutral",
        events: list[str] | None = None,
        genre_suggestion: str | None = None,
        energy_trajectory: str | None = None,
        age_estimate: str | None = None,
        age_confidence: float | None = None,
        floor_count: int | None = None,
    ) -> None:
        """Update with latest Gemini Live reasoning output."""
        self.state.energy_gemini = energy
        self.state.mood = mood
        if age_estimate:
            self.state.crowd_age_estimate = age_estimate
        if age_confidence is not None:
            self.state.crowd_age_confidence = age_confidence
        if floor_count is not None:
            self.state.floor_count = floor_count
        if events:
            self.state.events = events
        if genre_suggestion:
            self.state.gemini_genre_suggestion = genre_suggestion
        if energy_trajectory:
            self.state.gemini_energy_trajectory = energy_trajectory
        self._gemini_last_update = time.time()
        self._recompute()

    def update_classifier(self, events: list[str]) -> None:
        """Update with SenseVoice-Small crowd event classification."""
        # Merge with existing events (Gemini events take priority)
        existing_gemini_events = [e for e in self.state.events if e.startswith("gemini:")]
        classifier_events = [f"audio:{e}" for e in events]
        self.state.events = existing_gemini_events + classifier_events

    def get_state(self) -> CrowdState:
        """Get current fused crowd state."""
        return self.state

    def _recompute(self) -> None:
        """Recompute the fused energy score."""
        # If Gemini hasn't updated recently, reduce its weight
        gemini_age = time.time() - self._gemini_last_update
        effective_gem_weight = self.w_gem
        if gemini_age > 30:
            # Gemini data is stale — reduce weight, redistribute to local
            staleness = min(1.0, (gemini_age - 30) / 60)
            effective_gem_weight = self.w_gem * (1 - staleness)

        # Normalize weights
        total = self.w_vis + self.w_aud + effective_gem_weight
        if total > 0:
            w_vis = self.w_vis / total
            w_aud = self.w_aud / total
            w_gem = effective_gem_weight / total
        else:
            w_vis = w_aud = 0.5
            w_gem = 0.0

        self.state.energy = round(
            w_vis * self.state.energy_visual
            + w_aud * self.state.energy_audio
            + w_gem * self.state.energy_gemini,
            1,
        )
        self.state.last_updated = time.time()
