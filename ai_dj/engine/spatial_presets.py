"""Spatial audio presets for each wedding phase.

Each preset defines where stems (vocals, drums, bass, other) sit in 3D space
and how they behave (orbit speed, reverb, spread). The SpatialController
interpolates between presets when phases change.

Source mapping (matches Spat Revolution session):
  Deck A: sources 1-4 (vocals, drums, bass, other)
  Deck B: sources 5-8 (vocals, drums, bass, other)

AED coordinates: (azimuth°, elevation°, distance_m)
  azimuth: 0=front, 90=right, -90=left, ±180=behind
  elevation: 0=ear level, positive=above, negative=below
  distance: meters from center (0=center)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class StemSpatial:
    """Spatial configuration for a single stem."""
    azimuth: float = 0.0
    elevation: float = 0.0
    distance: float = 1.0
    spread: float = 0.3
    early: float = 0.2      # Early reflections send
    tail: float = 0.2       # Late reverb send

    @property
    def aed(self) -> tuple[float, float, float]:
        return (self.azimuth, self.elevation, self.distance)


@dataclass
class SpatialPreset:
    """Full spatial configuration for a wedding phase."""
    name: str
    vocals: StemSpatial
    drums: StemSpatial
    bass: StemSpatial
    other: StemSpatial
    orbit_speed: float = 0.0       # Degrees per update tick for "other" stem
    orbit_radius: float = 0.0      # Additional distance oscillation
    entrance_sweep: bool = False   # Special: sweep all from 180° to 0°
    description: str = ""

    def get_stem(self, stem_name: str) -> StemSpatial:
        return getattr(self, stem_name)

    @property
    def stems(self) -> dict[str, StemSpatial]:
        return {
            "vocals": self.vocals,
            "drums": self.drums,
            "bass": self.bass,
            "other": self.other,
        }


# --- Source Index Mapping ---

# Deck A stems → Spat Revolution source indices
DECK_A_SOURCES = {"vocals": 1, "drums": 2, "bass": 3, "other": 4}
# Deck B stems → Spat Revolution source indices
DECK_B_SOURCES = {"vocals": 5, "drums": 6, "bass": 7, "other": 8}

STEM_NAMES = ["vocals", "drums", "bass", "other"]

def get_source_map(deck: str) -> dict[str, int]:
    """Get stem→source mapping for a deck."""
    return DECK_A_SOURCES if deck == "A" else DECK_B_SOURCES


# --- Presets ---

PRESETS: dict[str, SpatialPreset] = {
    "cocktail_hour": SpatialPreset(
        name="cocktail_hour",
        description="Ambient, wide, background — sound fills room gently",
        vocals=StemSpatial(azimuth=0, elevation=0, distance=3.0, spread=0.6, early=0.4, tail=0.5),
        drums=StemSpatial(azimuth=0, elevation=-5, distance=3.0, spread=0.5, early=0.3, tail=0.4),
        bass=StemSpatial(azimuth=0, elevation=-10, distance=3.5, spread=0.7, early=0.2, tail=0.3),
        other=StemSpatial(azimuth=90, elevation=5, distance=4.0, spread=0.8, early=0.5, tail=0.6),
        orbit_speed=0.7,   # Degrees per tick — very slow ambient drift
    ),

    "grand_entrance": SpatialPreset(
        name="grand_entrance",
        description="Sweep from entrance to center — dynamic, celebratory",
        vocals=StemSpatial(azimuth=180, elevation=0, distance=4.0, spread=0.3, early=0.2, tail=0.3),
        drums=StemSpatial(azimuth=180, elevation=-5, distance=3.5, spread=0.3, early=0.2, tail=0.2),
        bass=StemSpatial(azimuth=0, elevation=-15, distance=2.0, spread=0.8, early=0.1, tail=0.2),
        other=StemSpatial(azimuth=180, elevation=10, distance=4.0, spread=0.5, early=0.3, tail=0.4),
        orbit_speed=0.0,
        entrance_sweep=True,  # All sources sweep 180° → 0° over ~8 seconds
    ),

    "first_dance": SpatialPreset(
        name="first_dance",
        description="Intimate wrap — sound close to the couple, minimal spread",
        vocals=StemSpatial(azimuth=0, elevation=0, distance=0.8, spread=0.2, early=0.3, tail=0.4),
        drums=StemSpatial(azimuth=0, elevation=-5, distance=1.0, spread=0.2, early=0.2, tail=0.3),
        bass=StemSpatial(azimuth=0, elevation=-10, distance=1.2, spread=0.3, early=0.1, tail=0.2),
        other=StemSpatial(azimuth=0, elevation=5, distance=1.5, spread=0.4, early=0.4, tail=0.5),
        orbit_speed=0.0,  # No movement — still and intimate
    ),

    "parent_dances": SpatialPreset(
        name="parent_dances",
        description="Warm, emotional — slightly wider than first dance",
        vocals=StemSpatial(azimuth=0, elevation=0, distance=1.0, spread=0.25, early=0.35, tail=0.45),
        drums=StemSpatial(azimuth=0, elevation=-5, distance=1.2, spread=0.25, early=0.2, tail=0.3),
        bass=StemSpatial(azimuth=0, elevation=-10, distance=1.5, spread=0.35, early=0.15, tail=0.25),
        other=StemSpatial(azimuth=15, elevation=5, distance=1.8, spread=0.45, early=0.4, tail=0.5),
        orbit_speed=0.3,  # Gentle drift
    ),

    "dinner": SpatialPreset(
        name="dinner",
        description="Background, very wide and distant — conversation-friendly",
        vocals=StemSpatial(azimuth=0, elevation=5, distance=4.0, spread=0.7, early=0.5, tail=0.6),
        drums=StemSpatial(azimuth=0, elevation=0, distance=4.5, spread=0.6, early=0.4, tail=0.5),
        bass=StemSpatial(azimuth=0, elevation=-5, distance=4.0, spread=0.8, early=0.3, tail=0.4),
        other=StemSpatial(azimuth=90, elevation=10, distance=5.0, spread=0.9, early=0.6, tail=0.7),
        orbit_speed=0.3,  # Barely perceptible drift
    ),

    "toasts": SpatialPreset(
        name="toasts",
        description="Music off — no spatial needed",
        vocals=StemSpatial(distance=5.0, spread=0.0),
        drums=StemSpatial(distance=5.0, spread=0.0),
        bass=StemSpatial(distance=5.0, spread=0.0),
        other=StemSpatial(distance=5.0, spread=0.0),
        orbit_speed=0.0,
    ),

    "cake_cutting": SpatialPreset(
        name="cake_cutting",
        description="Focused and fun — sound gathers around the cake area",
        vocals=StemSpatial(azimuth=0, elevation=0, distance=1.5, spread=0.3, early=0.2, tail=0.3),
        drums=StemSpatial(azimuth=0, elevation=-5, distance=1.8, spread=0.3, early=0.15, tail=0.2),
        bass=StemSpatial(azimuth=0, elevation=-10, distance=2.0, spread=0.5, early=0.1, tail=0.15),
        other=StemSpatial(azimuth=30, elevation=5, distance=2.5, spread=0.5, early=0.3, tail=0.4),
        orbit_speed=1.5,
    ),

    "bouquet_garter": SpatialPreset(
        name="bouquet_garter",
        description="Playful, medium energy — sound moves around the crowd",
        vocals=StemSpatial(azimuth=0, elevation=0, distance=1.5, spread=0.3, early=0.2, tail=0.25),
        drums=StemSpatial(azimuth=0, elevation=-5, distance=1.5, spread=0.3, early=0.15, tail=0.2),
        bass=StemSpatial(azimuth=0, elevation=-12, distance=2.0, spread=0.6, early=0.1, tail=0.15),
        other=StemSpatial(azimuth=60, elevation=5, distance=2.5, spread=0.5, early=0.3, tail=0.35),
        orbit_speed=3.0,  # Faster orbit — playful energy
    ),

    "open_dancing": SpatialPreset(
        name="open_dancing",
        description="Full energy — vocals centered, synths orbit, bass fills room",
        vocals=StemSpatial(azimuth=0, elevation=0, distance=1.0, spread=0.15, early=0.1, tail=0.15),
        drums=StemSpatial(azimuth=0, elevation=-5, distance=1.2, spread=0.25, early=0.1, tail=0.1),
        bass=StemSpatial(azimuth=0, elevation=-15, distance=2.0, spread=0.9, early=0.05, tail=0.1),
        other=StemSpatial(azimuth=45, elevation=5, distance=2.5, spread=0.5, early=0.2, tail=0.3),
        orbit_speed=2.5,  # Moderate orbit for synths/pads
    ),

    "open_dancing_peak": SpatialPreset(
        name="open_dancing_peak",
        description="MAXIMUM — bass fills entire room, drums punch from center",
        vocals=StemSpatial(azimuth=0, elevation=0, distance=0.8, spread=0.1, early=0.05, tail=0.1),
        drums=StemSpatial(azimuth=0, elevation=-5, distance=0.8, spread=0.15, early=0.05, tail=0.05),
        bass=StemSpatial(azimuth=0, elevation=-20, distance=3.0, spread=1.0, early=0.0, tail=0.05),
        other=StemSpatial(azimuth=60, elevation=10, distance=3.0, spread=0.7, early=0.15, tail=0.25),
        orbit_speed=4.0,  # Fast orbit during peak
    ),

    "last_dance": SpatialPreset(
        name="last_dance",
        description="Emotional + powerful — intimate start, can expand",
        vocals=StemSpatial(azimuth=0, elevation=0, distance=0.8, spread=0.15, early=0.3, tail=0.5),
        drums=StemSpatial(azimuth=0, elevation=-5, distance=1.0, spread=0.2, early=0.2, tail=0.3),
        bass=StemSpatial(azimuth=0, elevation=-10, distance=1.5, spread=0.5, early=0.1, tail=0.2),
        other=StemSpatial(azimuth=0, elevation=10, distance=2.0, spread=0.6, early=0.4, tail=0.6),
        orbit_speed=1.5,
    ),

    "send_off": SpatialPreset(
        name="send_off",
        description="Wide, celebratory, fading outward — sparkler exit energy",
        vocals=StemSpatial(azimuth=0, elevation=0, distance=2.0, spread=0.5, early=0.4, tail=0.5),
        drums=StemSpatial(azimuth=0, elevation=-5, distance=2.5, spread=0.4, early=0.3, tail=0.4),
        bass=StemSpatial(azimuth=0, elevation=-10, distance=3.0, spread=0.7, early=0.2, tail=0.3),
        other=StemSpatial(azimuth=45, elevation=10, distance=3.5, spread=0.8, early=0.5, tail=0.6),
        orbit_speed=2.0,
    ),
}


def get_preset(name: str) -> SpatialPreset:
    """Get a preset by phase name. Falls back to open_dancing if not found."""
    return PRESETS.get(name, PRESETS["open_dancing"])
