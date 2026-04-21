"""Spatial audio controller: choreographs sound through 3D space.

Runs a 50Hz update loop that:
1. Interpolates stem positions toward the current preset targets
2. Applies continuous animations (orbits, drifts)
3. Executes one-shot choreography (entrance sweeps, drop explosions, spirals)
4. Responds to crowd energy in real-time (energy breathing)

All communication with Spat Revolution happens via OSC through SpatOSC.
If Spat isn't running, everything degrades gracefully — no crashes, no errors.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass, field
from typing import Optional, Callable

from engine.spatial_osc import SpatOSC
from engine.spatial_presets import (
    SpatialPreset, StemSpatial, PRESETS, STEM_NAMES,
    DECK_A_SOURCES, DECK_B_SOURCES, get_preset, get_source_map,
)

logger = logging.getLogger(__name__)

UPDATE_HZ = 50
UPDATE_DT = 1.0 / UPDATE_HZ


@dataclass
class SourceState:
    """Current interpolated state of a single source."""
    azimuth: float = 0.0
    elevation: float = 0.0
    distance: float = 1.0
    spread: float = 0.3
    early: float = 0.2
    tail: float = 0.2
    gain_db: float = 0.0

    # Targets (what we're interpolating toward)
    target_azimuth: float = 0.0
    target_elevation: float = 0.0
    target_distance: float = 1.0
    target_spread: float = 0.3
    target_early: float = 0.2
    target_tail: float = 0.2

    def set_target(self, stem: StemSpatial) -> None:
        self.target_azimuth = stem.azimuth
        self.target_elevation = stem.elevation
        self.target_distance = stem.distance
        self.target_spread = stem.spread
        self.target_early = stem.early
        self.target_tail = stem.tail

    def snap_to(self, stem: StemSpatial) -> None:
        """Instant jump — no interpolation."""
        self.azimuth = self.target_azimuth = stem.azimuth
        self.elevation = self.target_elevation = stem.elevation
        self.distance = self.target_distance = stem.distance
        self.spread = self.target_spread = stem.spread
        self.early = self.target_early = stem.early
        self.tail = self.target_tail = stem.tail

    def interpolate(self, rate: float) -> None:
        """Move current values toward targets. Rate: 0-1 per tick."""
        self.azimuth = _lerp_angle(self.azimuth, self.target_azimuth, rate)
        self.elevation += (self.target_elevation - self.elevation) * rate
        self.distance += (self.target_distance - self.distance) * rate
        self.spread += (self.target_spread - self.spread) * rate
        self.early += (self.target_early - self.early) * rate
        self.tail += (self.target_tail - self.tail) * rate


@dataclass
class Animation:
    """A time-limited spatial animation applied on top of preset positions."""
    name: str
    sources: list[int]               # Which sources this affects
    duration: float                  # Total duration in seconds
    elapsed: float = 0.0
    callback: Optional[Callable[[float, dict[int, SourceState]], None]] = None

    @property
    def progress(self) -> float:
        return min(1.0, self.elapsed / self.duration) if self.duration > 0 else 1.0

    @property
    def done(self) -> bool:
        return self.elapsed >= self.duration


class SpatialController:
    """Real-time spatial audio choreographer for CrowdSync."""

    def __init__(self, osc: SpatOSC):
        self.osc = osc
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

        # 8 sources: deck A (1-4) + deck B (5-8)
        self._sources: dict[int, SourceState] = {
            i: SourceState() for i in range(1, 9)
        }

        # Current state
        self._current_preset_name: str = "cocktail_hour"
        self._preset: SpatialPreset = get_preset("cocktail_hour")
        self._active_deck: str = "A"
        self._orbit_angle: float = 0.0
        self._animations: list[Animation] = []

        # Energy breathing state
        self._crowd_energy: float = 0.5
        self._energy_breath_phase: float = 0.0

        # Interpolation speed (higher = snappier transitions)
        self._interp_rate: float = 0.03  # ~1.5 seconds to settle

        # Apply initial preset
        self._apply_preset_targets(self._preset, snap=True)

    # --- Public API ---

    def set_preset(self, name: str, transition_sec: float = 3.0) -> None:
        """Smoothly transition to a new spatial preset."""
        preset = get_preset(name)
        with self._lock:
            self._current_preset_name = name
            self._preset = preset
            # Adjust interpolation rate based on desired transition time
            # rate per tick to cover ~95% in transition_sec: rate ≈ 3/(transition_sec * UPDATE_HZ)
            self._interp_rate = 3.0 / (transition_sec * UPDATE_HZ) if transition_sec > 0 else 1.0
            self._apply_preset_targets(preset)

            # Trigger entrance sweep if preset requests it
            if preset.entrance_sweep:
                self.sweep_entrance(duration=8.0)

        logger.info(f"Spatial: → {name} (transition {transition_sec:.1f}s)")

    def set_active_deck(self, deck: str) -> None:
        with self._lock:
            self._active_deck = deck

    def update_crowd_energy(self, energy: float) -> None:
        """Feed current crowd energy for spatial breathing. Called from live_adjustments."""
        self._crowd_energy = max(0.0, min(1.0, energy))

    # --- Lifecycle ---

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._update_loop, daemon=True, name="spatial-controller")
        self._thread.start()
        logger.info("SpatialController started (50Hz)")

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None
        logger.info("SpatialController stopped")

    # --- Transition Choreography ---

    def crossfade_spatial(self, from_deck: str, to_deck: str, duration: float) -> None:
        """Outgoing deck spirals outward + fades. Incoming deck rushes in from behind.

        This is the signature spatial transition — the outgoing track physically
        moves away from the listener while the new track sweeps in.
        """
        from_sources = get_source_map(from_deck)
        to_sources = get_source_map(to_deck)

        def _animate(progress: float, states: dict[int, SourceState]) -> None:
            # Ease function: slow start, fast middle, slow end
            t = _ease_in_out(progress)

            # Outgoing deck: spiral outward (azimuth rotates, distance increases)
            for stem, src_id in from_sources.items():
                if src_id in states:
                    s = states[src_id]
                    # Spiral: azimuth rotates 180°, distance doubles, spread increases
                    s.azimuth = s.target_azimuth + t * 180.0
                    s.distance = s.target_distance + t * 3.0
                    s.spread = min(1.0, s.target_spread + t * 0.5)
                    s.tail = min(1.0, s.target_tail + t * 0.4)  # More reverb as it moves away
                    s.gain_db = -t * 12.0  # Fade out

            # Incoming deck: rush from behind to center
            for stem, src_id in to_sources.items():
                if src_id in states:
                    s = states[src_id]
                    # Start from behind (180°), rush to target position
                    s.azimuth = _lerp_angle(180.0, s.target_azimuth, t)
                    s.distance = s.target_distance + (1.0 - t) * 4.0  # Start far, come close
                    s.spread = s.target_spread * t  # Start narrow, widen
                    s.gain_db = max(-60.0, -30.0 * (1.0 - t))  # Fade in

        all_sources = list(from_sources.values()) + list(to_sources.values())
        self._add_animation("crossfade_spatial", all_sources, duration, _animate)

    def sweep_entrance(self, duration: float = 8.0) -> None:
        """All sources sweep from 180° (entrance) to 0° (center).

        For grand_entrance: sound follows the couple from the door to the dance floor.
        """
        active_sources = get_source_map(self._active_deck)

        def _animate(progress: float, states: dict[int, SourceState]) -> None:
            t = _ease_in_out(progress)
            for stem, src_id in active_sources.items():
                if src_id in states:
                    s = states[src_id]
                    # Sweep from 180° to target azimuth
                    s.azimuth = _lerp_angle(180.0, s.target_azimuth, t)
                    # Also come closer as they approach
                    s.distance = s.target_distance + (1.0 - t) * 2.0

        self._add_animation("sweep_entrance", list(active_sources.values()), duration, _animate)

    def drop_explosion(self, duration: float = 2.0) -> None:
        """On a beat drop: everything snaps to center, then explodes outward.

        Phase 1 (0-20%): All sources collapse to dead center (0°, 0°, 0.3m)
        Phase 2 (20-100%): Explode outward past normal positions with widening spread
        """
        active_sources = get_source_map(self._active_deck)

        def _animate(progress: float, states: dict[int, SourceState]) -> None:
            for stem, src_id in active_sources.items():
                if src_id in states:
                    s = states[src_id]
                    if progress < 0.2:
                        # Collapse to center
                        t = progress / 0.2
                        s.azimuth = _lerp_angle(s.target_azimuth, 0.0, t)
                        s.elevation = s.target_elevation * (1.0 - t)
                        s.distance = s.target_distance * (1.0 - t) + 0.3 * t
                        s.spread = 0.0
                    else:
                        # Explode outward
                        t = (progress - 0.2) / 0.8
                        overshoot = 1.0 + 0.5 * (1.0 - t)  # Start 1.5x, settle to 1x
                        s.azimuth = s.target_azimuth * overshoot
                        s.elevation = s.target_elevation * overshoot
                        s.distance = s.target_distance * overshoot
                        s.spread = min(1.0, s.target_spread * overshoot)

        self._add_animation("drop_explosion", list(active_sources.values()), duration, _animate)

    def breakdown_collapse(self, duration: float = 4.0) -> None:
        """During breakdown: all sources pull to a single tight point with expanding reverb.

        Creates the sensation of sound being sucked into a vortex before the drop.
        """
        active_sources = get_source_map(self._active_deck)

        def _animate(progress: float, states: dict[int, SourceState]) -> None:
            t = _ease_in_out(progress)
            for stem, src_id in active_sources.items():
                if src_id in states:
                    s = states[src_id]
                    # Pull everything to center
                    s.azimuth = _lerp_angle(s.target_azimuth, 0.0, t)
                    s.elevation = s.target_elevation * (1.0 - t * 0.8)
                    s.distance = s.target_distance * (1.0 - t * 0.7) + 0.3 * t
                    s.spread = s.target_spread * (1.0 - t * 0.9)
                    # Reverb expands as sound collapses — eerie contrast
                    s.early = min(1.0, s.target_early + t * 0.4)
                    s.tail = min(1.0, s.target_tail + t * 0.6)

        self._add_animation("breakdown_collapse", list(active_sources.values()), duration, _animate)

    def energy_breathe(self, crowd_energy: float) -> None:
        """Subconscious spatial response to crowd energy.

        Called every ~2 seconds from live_adjustments.tick().
        Doesn't create animations — directly modifies the preset targets
        so the regular interpolation handles the movement.

        High energy: bass wider, drums tighter, faster orbit, closer distance
        Low energy: everything wider, more reverb, further away, slower orbit
        """
        self._crowd_energy = max(0.0, min(1.0, crowd_energy))

    # --- Internal ---

    def _apply_preset_targets(self, preset: SpatialPreset, snap: bool = False) -> None:
        """Set target positions for the active deck's sources from a preset."""
        source_map = get_source_map(self._active_deck)
        for stem_name, src_id in source_map.items():
            stem_spatial = preset.get_stem(stem_name)
            if snap:
                self._sources[src_id].snap_to(stem_spatial)
            else:
                self._sources[src_id].set_target(stem_spatial)

    def _add_animation(self, name: str, sources: list[int], duration: float,
                       callback: Callable) -> None:
        """Add a new animation, removing any existing animation with the same name."""
        with self._lock:
            self._animations = [a for a in self._animations if a.name != name]
            self._animations.append(Animation(
                name=name,
                sources=sources,
                duration=duration,
                callback=callback,
            ))

    def _update_loop(self) -> None:
        """Main 50Hz loop: interpolate, animate, orbit, breathe, send OSC."""
        while self._running:
            start = time.monotonic()

            with self._lock:
                preset = self._preset
                energy = self._crowd_energy

                # 1. Interpolate all sources toward their targets
                for src in self._sources.values():
                    src.interpolate(self._interp_rate)

                # 2. Apply orbit to "other" stems
                if preset.orbit_speed > 0:
                    # Energy modulates orbit speed: 0.5x at low energy, 1.5x at high
                    speed_mult = 0.5 + energy
                    self._orbit_angle += preset.orbit_speed * speed_mult
                    if self._orbit_angle > 360:
                        self._orbit_angle -= 360

                    # Active deck "other" orbits forward
                    active_other = get_source_map(self._active_deck)["other"]
                    if active_other in self._sources:
                        s = self._sources[active_other]
                        s.azimuth = s.target_azimuth + self._orbit_angle

                    # Inactive deck "other" counter-orbits (if playing during transition)
                    inactive_deck = "B" if self._active_deck == "A" else "A"
                    inactive_other = get_source_map(inactive_deck)["other"]
                    if inactive_other in self._sources:
                        s = self._sources[inactive_other]
                        s.azimuth = s.target_azimuth - self._orbit_angle

                # 3. Energy breathing — subtle modulation of spatial parameters
                self._apply_energy_breathing(energy)

                # 4. Execute active animations (they override interpolated positions)
                done_animations = []
                for anim in self._animations:
                    anim.elapsed += UPDATE_DT
                    if anim.callback:
                        anim.callback(anim.progress, self._sources)
                    if anim.done:
                        done_animations.append(anim)

                for anim in done_animations:
                    self._animations.remove(anim)

                # 5. Send OSC updates for all 8 sources
                for src_id, state in self._sources.items():
                    self.osc.set_position(src_id, state.azimuth, state.elevation, state.distance)
                    self.osc.set_spread(src_id, state.spread)
                    self.osc.set_reverb(src_id, state.early, state.tail)
                    if state.gain_db != 0.0:
                        self.osc.set_gain(src_id, state.gain_db)

            # Sleep to maintain 50Hz
            elapsed = time.monotonic() - start
            sleep_time = UPDATE_DT - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)

    def _apply_energy_breathing(self, energy: float) -> None:
        """Subtle spatial modulation based on crowd energy.

        This runs every tick but makes very small adjustments so it's
        subconscious — people feel it but don't notice it.
        """
        # Oscillation phase for subtle breathing effect
        self._energy_breath_phase += 0.02
        if self._energy_breath_phase > 2 * math.pi:
            self._energy_breath_phase -= 2 * math.pi

        breath = math.sin(self._energy_breath_phase) * 0.05  # ±5% oscillation

        active_sources = get_source_map(self._active_deck)

        # Bass: wider at high energy, tighter at low
        bass_src = active_sources.get("bass")
        if bass_src and bass_src in self._sources:
            s = self._sources[bass_src]
            energy_spread_bonus = energy * 0.15  # Up to 15% wider at full energy
            s.spread = min(1.0, s.target_spread + energy_spread_bonus + breath)

        # Drums: tighter/closer at high energy (more punch)
        drums_src = active_sources.get("drums")
        if drums_src and drums_src in self._sources:
            s = self._sources[drums_src]
            s.distance = s.target_distance - energy * 0.2  # Closer at high energy

        # Other (synths): orbit radius modulated by energy
        other_src = active_sources.get("other")
        if other_src and other_src in self._sources:
            s = self._sources[other_src]
            # Distance oscillates slightly with breathing
            s.distance = s.target_distance + breath * 0.5

        # Reverb: less reverb at high energy (cleaner, more direct), more at low
        for stem_name, src_id in active_sources.items():
            if src_id in self._sources:
                s = self._sources[src_id]
                reverb_mod = (1.0 - energy) * 0.15  # Up to 15% more reverb at low energy
                s.tail = min(1.0, s.target_tail + reverb_mod)

    def get_state(self) -> dict:
        """Get current spatial state for UI/debugging."""
        return {
            "preset": self._current_preset_name,
            "active_deck": self._active_deck,
            "orbit_angle": round(self._orbit_angle, 1),
            "crowd_energy": round(self._crowd_energy, 2),
            "animations": [a.name for a in self._animations],
            "sources": {
                src_id: {
                    "azimuth": round(s.azimuth, 1),
                    "elevation": round(s.elevation, 1),
                    "distance": round(s.distance, 2),
                    "spread": round(s.spread, 2),
                }
                for src_id, s in self._sources.items()
            },
        }


# --- Math Helpers ---

def _lerp_angle(a: float, b: float, t: float) -> float:
    """Linearly interpolate between two angles, taking the shortest path."""
    diff = ((b - a + 180) % 360) - 180
    return a + diff * t


def _ease_in_out(t: float) -> float:
    """Smoothstep ease-in-out curve."""
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _ease_out(t: float) -> float:
    """Deceleration curve."""
    return 1.0 - (1.0 - t) ** 2
