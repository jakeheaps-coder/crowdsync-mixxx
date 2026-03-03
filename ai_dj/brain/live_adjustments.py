"""CrowdSync Live DJ Adjustments — real-time adjustments during playback.

A real DJ doesn't just play tracks and transition. They make subtle
adjustments throughout: EQ sweetening, filter builds before transitions,
section-aware mixing, and crowd energy response.
"""

from __future__ import annotations

import logging
from engine.mixxx_bridge import MixxxBridge

logger = logging.getLogger(__name__)


class LiveDJAdjustments:
    """Real-time playback adjustments called every ~2 seconds during playback.

    Handles:
      - Pre-transition filter builds (subtle LP close to build anticipation)
      - Section-aware EQ (breakdown = airy, drop = full, verse = vocal clarity)
      - Crowd energy bail-out (trigger early transition if floor is dying)
      - Cleanup before transitions (reset EQ + filter for clean handoff)
      - FX safety (kill any orphaned effects)
    """

    def __init__(self) -> None:
        self._last_section_type: str | None = None
        self._filter_building: bool = False
        self._filter_value: float = 0.5      # 0.5 = filter off (center) in Mixxx

    async def tick(
        self,
        bridge: MixxxBridge,
        active_deck: int,
        position_sec: float,
        remaining_sec: float,
        section_type: str | None,
        crowd_energy: float,
    ) -> str | None:
        """Called every ~2 seconds during playback.

        Args:
            bridge: The MixxxBridge instance for sending MIDI commands.
            active_deck: Which deck (1 or 2) is currently the main output.
            position_sec: Current playback position in seconds.
            remaining_sec: Seconds remaining in the track.
            section_type: Current musical section — "intro", "verse", "chorus",
                          "breakdown", "drop", "outro", or None/unknown.
            crowd_energy: Current crowd energy reading (0.0 - 1.0).

        Returns:
            None normally. Returns "bail_early" to signal the brain should
            trigger an early transition to a rescue/higher-energy track.
        """
        # ------------------------------------------------------------------
        # 5. FX SAFETY — kill orphaned effects every tick
        # ------------------------------------------------------------------
        self._fx_safety(bridge)

        # ------------------------------------------------------------------
        # 4. CLEANUP before transition (remaining <= 8s)
        # ------------------------------------------------------------------
        if remaining_sec <= 8.0:
            self._cleanup_for_transition(bridge, active_deck)
            return None

        # ------------------------------------------------------------------
        # 3. CROWD ENERGY RESPONSE
        # ------------------------------------------------------------------
        if crowd_energy < 0.3 and remaining_sec > 30.0:
            logger.info(
                f"Crowd energy critically low ({crowd_energy:.2f}) with "
                f"{remaining_sec:.0f}s remaining — signaling bail_early"
            )
            # Reset any filter build before bailing
            self._reset_filter(bridge, active_deck)
            return "bail_early"

        # ------------------------------------------------------------------
        # 1. PRE-TRANSITION FILTER BUILD (20s > remaining > 8s)
        # ------------------------------------------------------------------
        if 8.0 < remaining_sec <= 20.0:
            self._apply_filter_build(bridge, active_deck, remaining_sec)
        else:
            # Outside the filter build window — make sure we're clean
            if self._filter_building:
                self._reset_filter(bridge, active_deck)

        # ------------------------------------------------------------------
        # 2. SECTION-AWARE EQ
        # ------------------------------------------------------------------
        self._apply_section_eq(bridge, active_deck, section_type)

        return None

    # ------------------------------------------------------------------
    # 1. Pre-transition filter build
    # ------------------------------------------------------------------

    def _apply_filter_build(
        self,
        bridge: MixxxBridge,
        deck: int,
        remaining_sec: float,
    ) -> None:
        """Gradually close LP filter: 0.5 -> 0.35 over 12 seconds.

        The audience feels rising anticipation but can't pinpoint why.
        The filter starts closing at 20s remaining and reaches its lowest
        point at 8s remaining (when cleanup takes over).
        """
        self._filter_building = True

        # Map remaining 20s->8s onto progress 0.0->1.0
        progress = 1.0 - (remaining_sec - 8.0) / 12.0
        progress = max(0.0, min(1.0, progress))

        # Interpolate filter from 0.5 (off) down to 0.35 (subtle LP)
        target_filter = 0.5 - (progress * 0.15)
        self._filter_value = target_filter

        bridge.set_filter(deck, target_filter)
        logger.debug(
            f"Filter build: deck {deck} filter={target_filter:.3f} "
            f"(remaining={remaining_sec:.1f}s, progress={progress:.2f})"
        )

    def _reset_filter(self, bridge: MixxxBridge, deck: int) -> None:
        """Reset filter to center (off) position."""
        if self._filter_building or self._filter_value != 0.5:
            bridge.set_filter(deck, 0.5)
            self._filter_value = 0.5
            self._filter_building = False
            logger.debug(f"Filter reset: deck {deck} -> 0.5")

    # ------------------------------------------------------------------
    # 2. Section-aware EQ
    # ------------------------------------------------------------------

    def _apply_section_eq(
        self,
        bridge: MixxxBridge,
        deck: int,
        section_type: str | None,
    ) -> None:
        """Apply subtle EQ adjustments based on current musical section.

        Only sends commands when the section actually changes to avoid
        flooding the MIDI bridge with redundant messages.
        """
        # No changes for unknown, intro, or outro sections
        if section_type in (None, "intro", "outro", "unknown", ""):
            # If we were previously adjusting, reset to flat
            if self._last_section_type not in (None, "intro", "outro", "unknown", ""):
                self._set_flat_eq(bridge, deck)
                logger.debug(f"Section EQ: deck {deck} -> flat (section: {section_type})")
            self._last_section_type = section_type
            return

        # Only send EQ commands when section changes
        if section_type == self._last_section_type:
            return

        self._last_section_type = section_type

        if section_type == "breakdown":
            # Airy feel: pull bass back, open up highs
            bridge.set_eq_low(deck, 0.7)
            bridge.set_eq_mid(deck, 1.0)
            bridge.set_eq_high(deck, 1.3)
            logger.debug(f"Section EQ: deck {deck} -> breakdown (bass=0.7, high=1.3)")

        elif section_type == "drop":
            # Full impact: let everything hit at unity
            bridge.set_eq_low(deck, 1.0)
            bridge.set_eq_mid(deck, 1.0)
            bridge.set_eq_high(deck, 1.0)
            logger.debug(f"Section EQ: deck {deck} -> drop (full)")

        elif section_type == "verse":
            # Vocal clarity: slight mid boost
            bridge.set_eq_low(deck, 1.0)
            bridge.set_eq_mid(deck, 1.15)
            bridge.set_eq_high(deck, 1.0)
            logger.debug(f"Section EQ: deck {deck} -> verse (mid=1.15)")

        elif section_type == "chorus":
            # Let the production shine: flat EQ
            bridge.set_eq_low(deck, 1.0)
            bridge.set_eq_mid(deck, 1.0)
            bridge.set_eq_high(deck, 1.0)
            logger.debug(f"Section EQ: deck {deck} -> chorus (flat)")

        else:
            # Unknown section name — reset to flat
            self._set_flat_eq(bridge, deck)
            logger.debug(f"Section EQ: deck {deck} -> flat (unknown section: {section_type})")

    def _set_flat_eq(self, bridge: MixxxBridge, deck: int) -> None:
        """Set all EQ bands to unity (1.0)."""
        bridge.set_eq_low(deck, 1.0)
        bridge.set_eq_mid(deck, 1.0)
        bridge.set_eq_high(deck, 1.0)

    # ------------------------------------------------------------------
    # 4. Cleanup before transition
    # ------------------------------------------------------------------

    def _cleanup_for_transition(self, bridge: MixxxBridge, deck: int) -> None:
        """Reset ALL EQ and filter on the active deck.

        Called when remaining <= 8s. Gives the transition engine a
        clean slate so its EQ/filter moves start from a known state.
        """
        bridge.set_eq_low(deck, 1.0)
        bridge.set_eq_mid(deck, 1.0)
        bridge.set_eq_high(deck, 1.0)
        bridge.set_filter(deck, 0.5)

        # Reset internal state
        self._filter_building = False
        self._filter_value = 0.5
        self._last_section_type = None

        logger.debug(f"Pre-transition cleanup: deck {deck} -> EQ flat, filter center")

    # ------------------------------------------------------------------
    # 5. FX safety
    # ------------------------------------------------------------------

    def reset(self) -> None:
        """Reset internal state for a new track."""
        self._last_section_type = None
        self._filter_building = False
        self._filter_value = 0.5

    def _fx_safety(self, bridge: MixxxBridge) -> None:
        """Kill any orphaned FX that might be left over from a previous transition.

        Checks all 3 FX units. If the dry/wet mix is > 0 and no
        transition is actively happening, reset to 0 (fully dry).
        """
        for unit in (1, 2, 3):
            current_mix = bridge.get_fx_mix(unit)
            if current_mix > 0.01:
                bridge.set_fx_mix(unit, 0.0)
                logger.debug(f"FX safety: unit {unit} mix was {current_mix:.2f} — reset to 0")


class TempoFlowManager:
    """Plans BPM progression across the set.

    Tracks BPM history and enforces musically sensible tempo curves:
    gradual climbs during warmup, controlled peaks, smooth cooldowns,
    and prevents jarring BPM jumps.
    """

    def __init__(self) -> None:
        self._bpm_history: list[float] = []
        self._direction: str = "up"         # "up", "down", "hold"
        self._consecutive_same: int = 0

    def get_target_bpm_range(
        self,
        current_bpm: float,
        phase: str,
        energy_direction: str,
    ) -> tuple[float, float]:
        """Get an acceptable BPM range for the next track.

        Args:
            current_bpm: BPM of the currently playing track.
            phase: Set phase — "warmup", "peak", "cooldown", "background".
            energy_direction: "building", "holding", or "dropping".

        Returns:
            (min_bpm, max_bpm) tuple the next track should fall within.
        """
        # Determine raw range based on phase + energy direction
        if phase == "warmup":
            raw_low, raw_high = 110.0, 120.0
            # Trend upward +2-3 per track
            if self._bpm_history:
                last = self._bpm_history[-1]
                raw_low = max(raw_low, last + 1.0)
                raw_high = max(raw_high, last + 4.0)

        elif phase == "peak" and energy_direction == "building":
            # Bias upward — wider range above current
            raw_low = current_bpm - 5.0
            raw_high = current_bpm + 8.0

        elif phase == "peak" and energy_direction == "holding":
            # Stay close to current
            raw_low = current_bpm - 3.0
            raw_high = current_bpm + 3.0

        elif phase == "peak":
            # Peak but dropping energy — allow some downward movement
            raw_low = current_bpm - 6.0
            raw_high = current_bpm + 4.0

        elif phase == "cooldown":
            # Trend downward
            raw_low = current_bpm - 8.0
            raw_high = current_bpm - 2.0

        elif phase == "background":
            raw_low, raw_high = 90.0, 115.0

        else:
            # Unknown phase — moderate range around current
            raw_low = current_bpm - 5.0
            raw_high = current_bpm + 5.0

        # ------------------------------------------------------------------
        # Direction fatigue: after 4 tracks trending the same way, hold
        # ------------------------------------------------------------------
        if self._consecutive_same >= 4:
            raw_low = current_bpm - 2.0
            raw_high = current_bpm + 2.0
            logger.debug(
                f"TempoFlow: {self._consecutive_same} tracks in '{self._direction}' "
                f"direction — forcing hold at ~{current_bpm:.0f} BPM"
            )

        # ------------------------------------------------------------------
        # Safety clamp: never allow >15 BPM jump from current
        # ------------------------------------------------------------------
        absolute_low = current_bpm - 15.0
        absolute_high = current_bpm + 15.0
        final_low = max(raw_low, absolute_low, 70.0)     # Floor at 70 BPM
        final_high = min(raw_high, absolute_high, 180.0)  # Ceiling at 180 BPM

        # Ensure min < max
        if final_low >= final_high:
            midpoint = (final_low + final_high) / 2.0
            final_low = midpoint - 2.0
            final_high = midpoint + 2.0

        logger.debug(
            f"TempoFlow: phase={phase} dir={energy_direction} "
            f"current={current_bpm:.0f} -> range=({final_low:.0f}, {final_high:.0f})"
        )

        return (round(final_low, 1), round(final_high, 1))

    def record_bpm(self, bpm: float) -> None:
        """Record the BPM of a track that was just selected/played.

        Updates direction tracking and consecutive-same counters.
        """
        if self._bpm_history:
            last = self._bpm_history[-1]
            delta = bpm - last

            if delta > 1.5:
                new_direction = "up"
            elif delta < -1.5:
                new_direction = "down"
            else:
                new_direction = "hold"

            if new_direction == self._direction:
                self._consecutive_same += 1
            else:
                self._direction = new_direction
                self._consecutive_same = 1
        else:
            self._consecutive_same = 1

        self._bpm_history.append(bpm)

        # Keep history bounded
        if len(self._bpm_history) > 50:
            self._bpm_history.pop(0)

    @property
    def history(self) -> list[float]:
        """Read-only view of BPM history."""
        return list(self._bpm_history)

    @property
    def current_direction(self) -> str:
        """Current BPM trend direction."""
        return self._direction

    @property
    def consecutive_same_direction(self) -> int:
        """How many tracks the BPM has trended in the same direction."""
        return self._consecutive_same
