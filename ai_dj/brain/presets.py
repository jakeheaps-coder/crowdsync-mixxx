"""DJ presets: mood/genre configurations that control the AI's mixing decisions."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class DJPreset:
    name: str
    bpm_range: tuple[float, float]
    energy_range: tuple[float, float]
    genres: list[str] = field(default_factory=list)
    transition_bars: int = 16
    description: str = ""


# Default presets
PRESETS: dict[str, DJPreset] = {
    "chill": DJPreset(
        name="Chill",
        bpm_range=(90, 115),
        energy_range=(0.2, 0.45),
        genres=["lounge", "downtempo", "jazz", "soul", "ambient"],
        transition_bars=32,
        description="Low-energy, smooth vibes. Long transitions.",
    ),
    "warm_up": DJPreset(
        name="Warm Up",
        bpm_range=(110, 125),
        energy_range=(0.4, 0.6),
        genres=["deep house", "indie", "r&b", "disco", "nu-disco"],
        transition_bars=16,
        description="Getting the floor moving. Medium energy.",
    ),
    "build": DJPreset(
        name="Build",
        bpm_range=(120, 130),
        energy_range=(0.55, 0.75),
        genres=["house", "pop", "funk", "afrobeats", "garage"],
        transition_bars=16,
        description="Building energy. Dance-floor filling.",
    ),
    "peak": DJPreset(
        name="Peak",
        bpm_range=(125, 140),
        energy_range=(0.7, 0.95),
        genres=["tech house", "hip-hop", "edm", "dancehall", "drum and bass"],
        transition_bars=8,
        description="Maximum energy. Bangers only. Quick transitions.",
    ),
    "cooldown": DJPreset(
        name="Cooldown",
        bpm_range=(100, 120),
        energy_range=(0.3, 0.55),
        genres=["deep house", "ambient", "soul", "acoustic", "chillout"],
        transition_bars=32,
        description="Bringing it down. Wind-down vibes.",
    ),
}


def get_preset(name: str) -> DJPreset | None:
    return PRESETS.get(name.lower())


def list_presets() -> list[str]:
    return list(PRESETS.keys())
