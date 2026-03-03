"""Transition engine: executes DJ transitions between decks.

The key to sounding like a real DJ and not a playlist:
1. OVERLAP — both tracks must be audible together for a real blend
2. The incoming track starts playing BEFORE the crossfader moves
3. Bass management — only one bass at a time during the overlap
4. The outgoing track fades WHILE the incoming is already established

Transition structure (blend/bass_swap):
  Phase 1 "Bleed-in" (0-30%):  Incoming track quietly appears under the mix.
                                 Crowd starts hearing new hi-hats/melody.
  Phase 2 "The Blend" (30-70%): Both tracks clearly audible together. THIS IS THE MIX.
                                 Bass swap happens here if using bass_swap technique.
  Phase 3 "Handoff"  (70-100%): Outgoing fades. Incoming is now the main track.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from engine.mixer import DJMixer

logger = logging.getLogger(__name__)


@dataclass
class TransitionConfig:
    technique: str = "blend"
    duration_bars: int = 16
    bpm: float = 120.0

    @property
    def duration_sec(self) -> float:
        if self.duration_bars <= 0:
            return 0.0
        return self.duration_bars * 4 * (60.0 / self.bpm)

    @property
    def total_steps(self) -> int:
        return max(1, int(self.duration_sec * 30))


class TransitionEngine:
    def __init__(self, mixer: DJMixer):
        self.mixer = mixer
        self._transitioning = False
        self._cancel = False

    @property
    def is_transitioning(self) -> bool:
        return self._transitioning

    async def execute(self, config: TransitionConfig) -> None:
        if self._transitioning:
            return

        self._transitioning = True
        self._cancel = False
        active = self.mixer.active_deck
        target = "B" if active == "A" else "A"

        logger.info(
            f"Transition: {config.technique} | {config.duration_bars} bars "
            f"@ {config.bpm:.0f} BPM ({config.duration_sec:.1f}s) | "
            f"Deck {active} → {target}"
        )

        try:
            method = {
                "bass_swap": self._bass_swap_blend,
                "hard_cut": self._hard_cut,
                "crash_in": self._crash_in,
                "clean_stop": self._clean_stop,
                "slow_fade": self._slow_fade,
            }.get(config.technique, self._blend)

            await method(config, active, target)
            self.mixer.active_deck = target
            logger.info(f"Transition complete → Deck {target}")
        except asyncio.CancelledError:
            logger.info("Transition cancelled")
        finally:
            self._transitioning = False
            self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    async def _blend(self, config: TransitionConfig, from_d: str, to_d: str) -> None:
        """Smooth blend — stem-aware when stems are available.

        WITH STEMS (sounds like a real DJ):
          Phase 1: Outgoing vocals start fading, incoming drums bleed in
          Phase 2: Outgoing is just instrumentals, incoming vocals appear
          Phase 3: Outgoing fades completely, incoming at full

        WITHOUT STEMS (fallback):
          Phase 1: Bleed-in — incoming appears quietly
          Phase 2: Both tracks audible, bass managed
          Phase 3: Handoff — outgoing fades
        """
        steps = config.total_steps
        dt = config.duration_sec / steps
        d_from = self.mixer.get_deck(from_d)
        d_to = self.mixer.get_deck(to_d)
        start_cf = 0.0 if from_d == "A" else 1.0
        end_cf = 1.0 if from_d == "A" else 0.0
        sign = 1.0 if from_d == "A" else -1.0

        use_stems = d_from.has_stems or d_to.has_stems

        if use_stems:
            logger.info("  Using STEM-based blend")

        # Initialize stem volumes for stem transitions
        if d_to.has_stems:
            d_to.stem_vocal_vol = 0.0    # Incoming vocals start silent
            d_to.stem_drums_vol = 0.0    # Incoming drums start silent
            d_to.stem_bass_vol = 0.0     # Incoming bass starts silent
            d_to.stem_other_vol = 0.0    # Incoming other starts silent

        d_to.eq_low = 0.2 if not use_stems else 1.0  # Don't need EQ hack with stems

        for i in range(steps + 1):
            if self._cancel:
                self._reset_stems(d_from, d_to)
                return
            t = i / steps

            if use_stems:
                # STEM-BASED TRANSITION
                if t <= 0.2:
                    # Phase 1: Incoming drums bleed in under outgoing mix
                    p = t / 0.2
                    self.mixer.crossfader = start_cf + sign * p * 0.15
                    if d_to.has_stems:
                        d_to.stem_drums_vol = p * 0.6    # Drums bleed in
                        d_to.stem_other_vol = p * 0.3    # Instrumentals bleed in
                    if d_from.has_stems:
                        d_from.stem_vocal_vol = 1.0 - p * 0.3  # Outgoing vocals start fading

                elif t <= 0.5:
                    # Phase 2: Outgoing vocals fade, incoming groove establishes
                    p = (t - 0.2) / 0.3
                    self.mixer.crossfader = start_cf + sign * (0.15 + p * 0.35)
                    if d_to.has_stems:
                        d_to.stem_drums_vol = 0.6 + p * 0.4   # Drums at full
                        d_to.stem_bass_vol = p * 0.8           # Bass comes in
                        d_to.stem_other_vol = 0.3 + p * 0.5   # Instrumentals grow
                        d_to.stem_vocal_vol = 0.0              # Vocals still silent
                    if d_from.has_stems:
                        d_from.stem_vocal_vol = max(0, 0.7 - p * 0.7)  # Vocals fade out
                        d_from.stem_bass_vol = 1.0 - p * 0.8  # Outgoing bass fades

                elif t <= 0.7:
                    # Phase 3: Incoming vocals appear — THE MAGIC MOMENT
                    p = (t - 0.5) / 0.2
                    self.mixer.crossfader = start_cf + sign * (0.5 + p * 0.25)
                    if d_to.has_stems:
                        d_to.stem_vocal_vol = p           # Incoming vocals appear!
                        d_to.stem_drums_vol = 1.0
                        d_to.stem_bass_vol = 0.8 + p * 0.2
                        d_to.stem_other_vol = 0.8 + p * 0.2
                    if d_from.has_stems:
                        d_from.stem_vocal_vol = 0.0       # Outgoing vocals gone
                        d_from.stem_drums_vol = 1.0 - p * 0.5  # Outgoing drums fade

                else:
                    # Phase 4: Outgoing disappears completely
                    p = (t - 0.7) / 0.3
                    self.mixer.crossfader = start_cf + sign * (0.75 + p * 0.25)
                    if d_from.has_stems:
                        d_from.stem_drums_vol = max(0, 0.5 - p * 0.5)
                        d_from.stem_bass_vol = max(0, 0.2 - p * 0.2)
                        d_from.stem_other_vol = max(0, 1.0 - p)
                    if d_to.has_stems:
                        d_to.stem_vocal_vol = 1.0
                        d_to.stem_drums_vol = 1.0
                        d_to.stem_bass_vol = 1.0
                        d_to.stem_other_vol = 1.0

            else:
                # NON-STEM FALLBACK (EQ-based blend)
                if t <= 0.3:
                    p = t / 0.3
                    self.mixer.crossfader = start_cf + sign * p * 0.2
                    d_to.eq_low = 0.2
                elif t <= 0.7:
                    p = (t - 0.3) / 0.4
                    self.mixer.crossfader = start_cf + sign * (0.2 + p * 0.6)
                    d_to.eq_low = 0.2 + p * 0.8
                    d_from.eq_low = 1.0 - p * 0.7
                else:
                    p = (t - 0.7) / 0.3
                    cf_at_70 = start_cf + sign * 0.8
                    self.mixer.crossfader = cf_at_70 + (end_cf - cf_at_70) * p
                    d_from.eq_low = max(0.0, 0.3 - p * 0.3)

            await asyncio.sleep(dt)

        self.mixer.crossfader = end_cf
        self._reset_stems(d_from, d_to)

    def _reset_stems(self, d_from, d_to):
        """Reset all stem volumes and EQ to defaults."""
        for d in (d_from, d_to):
            d.eq_low = 1.0
            d.eq_mid = 1.0
            d.eq_high = 1.0
            d.stem_vocal_vol = 1.0
            d.stem_drums_vol = 1.0
            d.stem_bass_vol = 1.0
            d.stem_other_vol = 1.0

    async def _bass_swap_blend(self, config: TransitionConfig, from_d: str, to_d: str) -> None:
        """Bass swap with bleed-in. The classic pro technique.

        Same 3-phase structure as blend but with a harder bass swap at the center.
        The bass swap moment is THE moment — incoming bass drops in while outgoing bass cuts.
        """
        steps = config.total_steps
        dt = config.duration_sec / steps
        d_from = self.mixer.get_deck(from_d)
        d_to = self.mixer.get_deck(to_d)
        start_cf = 0.0 if from_d == "A" else 1.0
        end_cf = 1.0 if from_d == "A" else 0.0
        sign = 1.0 if from_d == "A" else -1.0

        d_to.eq_low = 0.0  # Full bass kill on incoming

        for i in range(steps + 1):
            if self._cancel:
                d_from.eq_low = 1.0
                d_to.eq_low = 1.0
                return
            t = i / steps

            if t <= 0.25:
                # Bleed-in: incoming quietly, no bass
                p = t / 0.25
                self.mixer.crossfader = start_cf + sign * p * 0.2

            elif t <= 0.45:
                # Build to center, still no incoming bass
                p = (t - 0.25) / 0.2
                self.mixer.crossfader = start_cf + sign * (0.2 + p * 0.3)

            elif t <= 0.55:
                # THE BASS SWAP — quick 10% of the transition
                p = (t - 0.45) / 0.1
                self.mixer.crossfader = start_cf + sign * 0.5
                d_to.eq_low = p             # 0→1 incoming bass drops
                d_from.eq_low = 1.0 - p     # 1→0 outgoing bass cuts

            else:
                # Outgoing fades away
                p = (t - 0.55) / 0.45
                cf_mid = start_cf + sign * 0.5
                self.mixer.crossfader = cf_mid + (end_cf - cf_mid) * p

            await asyncio.sleep(dt)

        self.mixer.crossfader = end_cf
        d_from.eq_low = 1.0
        d_to.eq_low = 1.0

    async def _hard_cut(self, config: TransitionConfig, from_d: str, to_d: str) -> None:
        """Quick cut for genre jumps. 2-second overlap with S-curve crossfade."""
        d_from = self.mixer.get_deck(from_d)
        d_to = self.mixer.get_deck(to_d)
        start_cf = 0.0 if from_d == "A" else 1.0
        end_cf = 1.0 if from_d == "A" else 0.0

        d_to.eq_low = 0.3

        for i in range(60):  # 2 seconds at 30Hz
            if self._cancel:
                d_to.eq_low = 1.0
                return
            t = i / 60
            s = t * t * (3 - 2 * t)  # Smoothstep
            self.mixer.crossfader = start_cf + (end_cf - start_cf) * s
            if t > 0.4:
                d_to.eq_low = 0.3 + (t - 0.4) * 1.17
                d_from.eq_low = max(0, 1.0 - (t - 0.4) * 1.67)
            await asyncio.sleep(0.033)

        self.mixer.crossfader = end_cf
        d_from.eq_low = 1.0
        d_to.eq_low = 1.0

    async def _crash_in(self, config: TransitionConfig, from_d: str, to_d: str) -> None:
        """Instant slam into the next track. 0.3-second snap."""
        end_cf = 1.0 if from_d == "A" else 0.0
        start_cf = 0.0 if from_d == "A" else 1.0
        for i in range(10):
            self.mixer.crossfader = start_cf + (end_cf - start_cf) * (i / 10)
            await asyncio.sleep(0.03)
        self.mixer.crossfader = end_cf

    async def _clean_stop(self, config: TransitionConfig, from_d: str, to_d: str) -> None:
        """Graceful end → silence → clean start. For special moments."""
        d_from = self.mixer.get_deck(from_d)
        vol = d_from.volume

        for i in range(60):
            if self._cancel:
                d_from.volume = vol
                return
            d_from.volume = vol * (1.0 - i / 60)
            await asyncio.sleep(0.033)

        d_from.volume = 0.0
        d_from.stop()
        await asyncio.sleep(2.0)
        self.mixer.crossfader = 1.0 if from_d == "A" else 0.0
        d_from.volume = vol

    async def _slow_fade(self, config: TransitionConfig, from_d: str, to_d: str) -> None:
        """Gentle overlap for energy dips. S-curve with long center dwell."""
        steps = config.total_steps
        dt = config.duration_sec / steps
        d_from = self.mixer.get_deck(from_d)
        d_to = self.mixer.get_deck(to_d)
        start_cf = 0.0 if from_d == "A" else 1.0
        end_cf = 1.0 if from_d == "A" else 0.0

        d_to.eq_low = 0.5

        for i in range(steps + 1):
            if self._cancel:
                d_to.eq_low = 1.0
                return
            t = i / steps
            s = t * t * (3 - 2 * t)
            self.mixer.crossfader = start_cf + (end_cf - start_cf) * s
            d_to.eq_low = 0.5 + t * 0.5
            if t > 0.6:
                d_from.eq_low = max(0, 1.0 - (t - 0.6) * 2.5)
            await asyncio.sleep(dt)

        d_from.eq_low = 1.0
        d_to.eq_low = 1.0
