"""CrowdSync DJ Techniques — 12 transition techniques + EQ/filter/FX primitives.

Each technique is a fully-implemented async method that orchestrates
MIDI commands over time to create professional DJ transitions.
"""

from __future__ import annotations
import asyncio
import logging
from engine.mixxx_bridge import MixxxBridge

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Utility: crossfader math
# ---------------------------------------------------------------------------

def _cf_start(from_deck: int) -> float:
    """Crossfader position fully on the *from* deck."""
    return -1.0 if from_deck == 1 else 1.0


def _cf_end(from_deck: int) -> float:
    """Crossfader position fully on the *to* deck."""
    return 1.0 if from_deck == 1 else -1.0


def _lerp(a: float, b: float, t: float) -> float:
    """Linear interpolation clamped to [0,1] progress."""
    t = max(0.0, min(1.0, t))
    return a + (b - a) * t


# ---------------------------------------------------------------------------
# Cleanup helper — called at the end of every transition
# ---------------------------------------------------------------------------

async def _cleanup(bridge: MixxxBridge, from_deck: int, to_deck: int) -> None:
    """Reset all EQ, filter, FX, and pause the outgoing deck."""
    await asyncio.sleep(0.2)
    bridge.set_eq_low(from_deck, 1.0)
    bridge.set_eq_mid(from_deck, 1.0)
    bridge.set_eq_high(from_deck, 1.0)
    bridge.set_eq_low(to_deck, 1.0)
    bridge.set_eq_mid(to_deck, 1.0)
    bridge.set_eq_high(to_deck, 1.0)
    bridge.set_filter(from_deck, 0.5)
    bridge.set_filter(to_deck, 0.5)
    bridge.set_fx_mix(1, 0.0)
    bridge.set_fx_mix(2, 0.0)
    bridge.pause(from_deck)


# ---------------------------------------------------------------------------
# Start helper — play the incoming deck with a retry
# ---------------------------------------------------------------------------

async def _start_incoming(bridge: MixxxBridge, deck: int) -> None:
    bridge.play(deck)
    await asyncio.sleep(0.5)
    bridge.play(deck)  # retry for reliability


# ===================================================================
# EQ Primitives
# ===================================================================

class EQPrimitives:
    """Reusable EQ building blocks — all async static methods."""

    @staticmethod
    async def kill_bass(bridge: MixxxBridge, deck: int) -> None:
        bridge.set_eq_low(deck, 0.0)

    @staticmethod
    async def restore_bass(bridge: MixxxBridge, deck: int) -> None:
        bridge.set_eq_low(deck, 1.0)

    @staticmethod
    async def bass_swap(
        bridge: MixxxBridge,
        from_deck: int,
        to_deck: int,
        duration: float = 1.0,
    ) -> None:
        """Simultaneous bass from_deck 1→0 and to_deck 0→1 over *duration*."""
        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps
        for i in range(total_steps + 1):
            t = i / total_steps
            bridge.set_eq_low(from_deck, _lerp(1.0, 0.0, t))
            bridge.set_eq_low(to_deck, _lerp(0.0, 1.0, t))
            await asyncio.sleep(interval)

    @staticmethod
    async def mid_scoop(
        bridge: MixxxBridge, deck: int, amount: float = 0.3
    ) -> None:
        bridge.set_eq_mid(deck, amount)

    @staticmethod
    async def restore_mids(bridge: MixxxBridge, deck: int) -> None:
        bridge.set_eq_mid(deck, 1.0)

    @staticmethod
    async def hi_hat_swap(
        bridge: MixxxBridge,
        from_deck: int,
        to_deck: int,
        duration: float = 1.0,
    ) -> None:
        """Swap highs between decks over *duration*."""
        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps
        for i in range(total_steps + 1):
            t = i / total_steps
            bridge.set_eq_high(from_deck, _lerp(1.0, 0.0, t))
            bridge.set_eq_high(to_deck, _lerp(0.0, 1.0, t))
            await asyncio.sleep(interval)

    @staticmethod
    async def tension_eq(bridge: MixxxBridge, deck: int) -> None:
        """Kill bass, boost highs → weightless feel."""
        bridge.set_eq_low(deck, 0.0)
        bridge.set_eq_high(deck, 1.5)

    @staticmethod
    async def release_eq(bridge: MixxxBridge, deck: int) -> None:
        """Restore all EQ to 1.0 → the drop."""
        bridge.set_eq_low(deck, 1.0)
        bridge.set_eq_mid(deck, 1.0)
        bridge.set_eq_high(deck, 1.0)


# ===================================================================
# Filter Primitives
# ===================================================================

class FilterPrimitives:
    """Reusable filter building blocks."""

    @staticmethod
    async def lp_sweep_out(
        bridge: MixxxBridge, deck: int, duration: float = 4.0
    ) -> None:
        """Filter 0.5→0.0  (muffle the track)."""
        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps
        for i in range(total_steps + 1):
            t = i / total_steps
            bridge.set_filter(deck, _lerp(0.5, 0.0, t))
            await asyncio.sleep(interval)

    @staticmethod
    async def lp_sweep_in(
        bridge: MixxxBridge, deck: int, duration: float = 4.0
    ) -> None:
        """Filter 0.0→0.5  (reveal the track from LP)."""
        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps
        for i in range(total_steps + 1):
            t = i / total_steps
            bridge.set_filter(deck, _lerp(0.0, 0.5, t))
            await asyncio.sleep(interval)

    @staticmethod
    async def hp_sweep_in(
        bridge: MixxxBridge, deck: int, duration: float = 4.0
    ) -> None:
        """Filter 0.5→1.0  (thin out the track with HP)."""
        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps
        for i in range(total_steps + 1):
            t = i / total_steps
            bridge.set_filter(deck, _lerp(0.5, 1.0, t))
            await asyncio.sleep(interval)

    @staticmethod
    async def filter_reset(bridge: MixxxBridge, deck: int) -> None:
        bridge.set_filter(deck, 0.5)


# ===================================================================
# FX Primitives
# ===================================================================

class FXPrimitives:
    """Reusable FX building blocks."""

    @staticmethod
    async def echo_build(
        bridge: MixxxBridge, unit: int, deck: int, duration: float = 3.0
    ) -> None:
        """Enable echo on *deck* via FX *unit*, ramp mix 0→0.7."""
        bridge.enable_fx_on_deck(unit, deck)
        bridge.enable_fx_effect(unit)
        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps
        for i in range(total_steps + 1):
            t = i / total_steps
            bridge.set_fx_mix(unit, _lerp(0.0, 0.7, t))
            await asyncio.sleep(interval)

    @staticmethod
    async def reverb_wash_out(
        bridge: MixxxBridge, unit: int, deck: int, duration: float = 3.0
    ) -> None:
        """Enable reverb, ramp mix 0→0.9, kill bass for wash-out."""
        bridge.enable_fx_on_deck(unit, deck)
        bridge.enable_fx_effect(unit)
        bridge.set_eq_low(deck, 0.0)
        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps
        for i in range(total_steps + 1):
            t = i / total_steps
            bridge.set_fx_mix(unit, _lerp(0.0, 0.9, t))
            await asyncio.sleep(interval)

    @staticmethod
    async def fx_reset(bridge: MixxxBridge, unit: int, deck: int) -> None:
        """Disable FX on *deck*, set mix to dry."""
        bridge.enable_fx_on_deck(unit, deck)  # toggle off
        bridge.set_fx_mix(unit, 0.0)


# ===================================================================
# TransitionEngine — 12 techniques
# ===================================================================

class TransitionEngine:
    """Twelve fully-implemented DJ transition techniques.

    Every method:
      1. Starts the incoming deck.
      2. Executes the transition curve (steps_per_sec=15).
      3. Resets all EQ / filter / FX on BOTH decks.
      4. Pauses the outgoing deck.
      5. Logs the transition.
    """

    # ------------------------------------------------------------------
    # 1. bass_swap_blend — the standard DJ blend
    # ------------------------------------------------------------------

    async def bass_swap_blend(
        self,
        bridge: MixxxBridge,
        from_deck: int,
        to_deck: int,
        duration: float = 10.0,
    ) -> None:
        """Kill incoming bass → crossfader blend → bass swap at 50% → fade out."""
        logger.info(
            "bass_swap_blend: deck %d → deck %d over %.1fs",
            from_deck, to_deck, duration,
        )
        await _start_incoming(bridge, to_deck)

        # Prep: incoming bass killed, volume up, crossfader on from_deck
        bridge.set_eq_low(to_deck, 0.0)
        bridge.set_volume(to_deck, 1.0)
        cf_start = _cf_start(from_deck)
        cf_end = _cf_end(from_deck)
        bridge.set_crossfader(cf_start)

        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps

        for i in range(total_steps + 1):
            t = i / total_steps

            # Crossfader travels full range
            bridge.set_crossfader(_lerp(cf_start, cf_end, t))

            # Bass swap centred at 50%
            if t < 0.45:
                # Bass still on from_deck
                pass
            elif t < 0.55:
                swap_t = (t - 0.45) / 0.10
                bridge.set_eq_low(from_deck, _lerp(1.0, 0.0, swap_t))
                bridge.set_eq_low(to_deck, _lerp(0.0, 1.0, swap_t))
            else:
                bridge.set_eq_low(from_deck, 0.0)
                bridge.set_eq_low(to_deck, 1.0)

            await asyncio.sleep(interval)

        await _cleanup(bridge, from_deck, to_deck)
        logger.info("bass_swap_blend complete")

    # ------------------------------------------------------------------
    # 2. filter_sweep_transition
    # ------------------------------------------------------------------

    async def filter_sweep_transition(
        self,
        bridge: MixxxBridge,
        from_deck: int,
        to_deck: int,
        duration: float = 12.0,
    ) -> None:
        """Incoming LP filter opens while outgoing closes.  Volume-blend based."""
        logger.info(
            "filter_sweep_transition: deck %d → deck %d over %.1fs",
            from_deck, to_deck, duration,
        )
        await _start_incoming(bridge, to_deck)

        # Prep: incoming starts LP-closed (0.0), volume off
        bridge.set_filter(to_deck, 0.0)
        bridge.set_volume(to_deck, 0.0)
        bridge.set_volume(from_deck, 1.0)
        # Keep crossfader centre so both decks audible through volume
        bridge.set_crossfader(0.0)

        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps

        for i in range(total_steps + 1):
            t = i / total_steps

            # Incoming filter opens 0.0 → 0.5 (neutral)
            bridge.set_filter(to_deck, _lerp(0.0, 0.5, t))
            # Outgoing filter closes 0.5 → 0.0
            bridge.set_filter(from_deck, _lerp(0.5, 0.0, t))

            # Volume blend
            bridge.set_volume(to_deck, _lerp(0.0, 1.0, t))
            bridge.set_volume(from_deck, _lerp(1.0, 0.0, t))

            await asyncio.sleep(interval)

        # Ensure outgoing is silent
        bridge.set_volume(from_deck, 0.0)
        bridge.set_volume(to_deck, 1.0)

        await _cleanup(bridge, from_deck, to_deck)
        logger.info("filter_sweep_transition complete")

    # ------------------------------------------------------------------
    # 3. echo_fade
    # ------------------------------------------------------------------

    async def echo_fade(
        self,
        bridge: MixxxBridge,
        from_deck: int,
        to_deck: int,
        duration: float = 7.0,
    ) -> None:
        """Echo builds on outgoing, incoming slips in under echoes, then cut."""
        logger.info(
            "echo_fade: deck %d → deck %d over %.1fs",
            from_deck, to_deck, duration,
        )
        await _start_incoming(bridge, to_deck)

        # Prep
        cf_start = _cf_start(from_deck)
        cf_end = _cf_end(from_deck)
        bridge.set_crossfader(cf_start)
        bridge.set_volume(to_deck, 1.0)

        # Enable echo on outgoing (FX unit 1)
        bridge.enable_fx_on_deck(1, from_deck)
        bridge.enable_fx_effect(1)

        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps

        for i in range(total_steps + 1):
            t = i / total_steps

            # Echo wet ramp on outgoing 0 → 0.7 over first 60%
            if t <= 0.6:
                echo_t = t / 0.6
                bridge.set_fx_mix(1, _lerp(0.0, 0.7, echo_t))

            # Crossfader starts moving at 30%, finishes at 85%
            if t >= 0.3:
                cf_t = (t - 0.3) / 0.55
                cf_t = min(1.0, cf_t)
                bridge.set_crossfader(_lerp(cf_start, cf_end, cf_t))

            # Outgoing volume fades over last 40%
            if t >= 0.6:
                vol_t = (t - 0.6) / 0.4
                bridge.set_volume(from_deck, _lerp(1.0, 0.0, vol_t))

            await asyncio.sleep(interval)

        # Snap crossfader to incoming
        bridge.set_crossfader(cf_end)
        bridge.set_volume(from_deck, 0.0)

        await _cleanup(bridge, from_deck, to_deck)
        logger.info("echo_fade complete")

    # ------------------------------------------------------------------
    # 4. hard_cut_on_beat — instant, no duration
    # ------------------------------------------------------------------

    async def hard_cut_on_beat(
        self,
        bridge: MixxxBridge,
        from_deck: int,
        to_deck: int,
        duration: float = 0.0,  # ignored
    ) -> None:
        """Wait for the beat, then SNAP the crossfader. Zero mixing."""
        logger.info(
            "hard_cut_on_beat: deck %d → deck %d (instant)",
            from_deck, to_deck,
        )
        await _start_incoming(bridge, to_deck)
        bridge.set_volume(to_deck, 1.0)

        cf_end = _cf_end(from_deck)

        # Poll beat_distance until we are very close to a beat
        max_polls = 200  # safety: ~3.3 s at 60 Hz
        for _ in range(max_polls):
            dist = bridge.get_beat_distance(from_deck)
            if dist < 0.05:
                break
            await asyncio.sleep(1 / 60)

        # SNAP
        bridge.set_crossfader(cf_end)

        await _cleanup(bridge, from_deck, to_deck)
        logger.info("hard_cut_on_beat complete")

    # ------------------------------------------------------------------
    # 5. brake_cut
    # ------------------------------------------------------------------

    async def brake_cut(
        self,
        bridge: MixxxBridge,
        from_deck: int,
        to_deck: int,
        duration: float = 3.0,
    ) -> None:
        """Vinyl brake on outgoing while incoming fades in."""
        logger.info(
            "brake_cut: deck %d → deck %d over %.1fs",
            from_deck, to_deck, duration,
        )
        await _start_incoming(bridge, to_deck)

        cf_start = _cf_start(from_deck)
        cf_end = _cf_end(from_deck)
        bridge.set_crossfader(cf_start)
        bridge.set_volume(to_deck, 1.0)

        # Trigger brake on outgoing
        bridge.brake(from_deck)

        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps

        for i in range(total_steps + 1):
            t = i / total_steps

            # Crossfader moves to incoming
            bridge.set_crossfader(_lerp(cf_start, cf_end, t))

            # Outgoing volume fades in sync with brake deceleration
            bridge.set_volume(from_deck, _lerp(1.0, 0.0, t))

            await asyncio.sleep(interval)

        bridge.set_crossfader(cf_end)

        await _cleanup(bridge, from_deck, to_deck)
        logger.info("brake_cut complete")

    # ------------------------------------------------------------------
    # 6. spinback_drop — maximum energy
    # ------------------------------------------------------------------

    async def spinback_drop(
        self,
        bridge: MixxxBridge,
        from_deck: int,
        to_deck: int,
        duration: float = 2.0,
    ) -> None:
        """Reverse spinback on outgoing, snap to incoming.  Max energy."""
        logger.info(
            "spinback_drop: deck %d → deck %d over %.1fs",
            from_deck, to_deck, duration,
        )
        await _start_incoming(bridge, to_deck)

        cf_end = _cf_end(from_deck)
        bridge.set_volume(to_deck, 1.0)

        # Trigger spinback
        bridge.spinback(from_deck)

        # Let the spinback play for most of the duration, then snap
        await asyncio.sleep(duration * 0.7)

        bridge.set_crossfader(cf_end)
        bridge.set_volume(from_deck, 0.0)

        # Wait for the tail
        await asyncio.sleep(duration * 0.3)

        await _cleanup(bridge, from_deck, to_deck)
        logger.info("spinback_drop complete")

    # ------------------------------------------------------------------
    # 7. gradual_frequency_blend
    # ------------------------------------------------------------------

    async def gradual_frequency_blend(
        self,
        bridge: MixxxBridge,
        from_deck: int,
        to_deck: int,
        duration: float = 16.0,
    ) -> None:
        """Incoming enters with all EQ at 0.  Highs → mids → bass swap → fade."""
        logger.info(
            "gradual_frequency_blend: deck %d → deck %d over %.1fs",
            from_deck, to_deck, duration,
        )
        await _start_incoming(bridge, to_deck)

        # Prep: incoming all EQ zeroed, volume up, crossfader centre
        bridge.set_eq_low(to_deck, 0.0)
        bridge.set_eq_mid(to_deck, 0.0)
        bridge.set_eq_high(to_deck, 0.0)
        bridge.set_volume(to_deck, 1.0)
        bridge.set_crossfader(0.0)

        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps

        for i in range(total_steps + 1):
            t = i / total_steps

            # Phase 1 (0-25%): highs 0→1
            if t <= 0.25:
                ht = t / 0.25
                bridge.set_eq_high(to_deck, _lerp(0.0, 1.0, ht))

            # Phase 2 (20-45%): mids 0→1
            if 0.20 <= t <= 0.45:
                mt = (t - 0.20) / 0.25
                bridge.set_eq_mid(to_deck, _lerp(0.0, 1.0, mt))

            # Phase 3 (35-60%): bass swap
            if 0.35 <= t <= 0.60:
                bt = (t - 0.35) / 0.25
                bridge.set_eq_low(from_deck, _lerp(1.0, 0.0, bt))
                bridge.set_eq_low(to_deck, _lerp(0.0, 1.0, bt))

            # Phase 4 (60-100%): fade outgoing volume
            if t >= 0.60:
                ft = (t - 0.60) / 0.40
                bridge.set_volume(from_deck, _lerp(1.0, 0.0, ft))

            await asyncio.sleep(interval)

        # Ensure final state
        bridge.set_eq_high(to_deck, 1.0)
        bridge.set_eq_mid(to_deck, 1.0)
        bridge.set_eq_low(to_deck, 1.0)
        bridge.set_eq_low(from_deck, 0.0)
        bridge.set_volume(from_deck, 0.0)

        await _cleanup(bridge, from_deck, to_deck)
        logger.info("gradual_frequency_blend complete")

    # ------------------------------------------------------------------
    # 8. mid_scoop_vocal_blend
    # ------------------------------------------------------------------

    async def mid_scoop_vocal_blend(
        self,
        bridge: MixxxBridge,
        from_deck: int,
        to_deck: int,
        duration: float = 12.0,
    ) -> None:
        """Incoming mids scooped → bass swap at 50% → raise mids → fade out."""
        logger.info(
            "mid_scoop_vocal_blend: deck %d → deck %d over %.1fs",
            from_deck, to_deck, duration,
        )
        await _start_incoming(bridge, to_deck)

        # Prep
        bridge.set_eq_mid(to_deck, 0.3)
        bridge.set_eq_low(to_deck, 0.0)
        bridge.set_volume(to_deck, 1.0)
        cf_start = _cf_start(from_deck)
        cf_end = _cf_end(from_deck)
        bridge.set_crossfader(cf_start)

        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps

        for i in range(total_steps + 1):
            t = i / total_steps

            # Crossfader blend over entire range
            bridge.set_crossfader(_lerp(cf_start, cf_end, t))

            # Phase 1 (0-50%): gradual volume blend
            if t < 0.50:
                pass  # crossfader handles the blend

            # Phase 2 (45-55%): bass swap
            if 0.45 <= t <= 0.55:
                bt = (t - 0.45) / 0.10
                bridge.set_eq_low(from_deck, _lerp(1.0, 0.0, bt))
                bridge.set_eq_low(to_deck, _lerp(0.0, 1.0, bt))

            # Phase 3 (55-80%): raise incoming mids from 0.3 → 1.0
            if 0.55 <= t <= 0.80:
                mt = (t - 0.55) / 0.25
                bridge.set_eq_mid(to_deck, _lerp(0.3, 1.0, mt))
                # Scoop outgoing mids simultaneously
                bridge.set_eq_mid(from_deck, _lerp(1.0, 0.3, mt))

            # Phase 4 (80-100%): outgoing volume dies
            if t >= 0.80:
                ft = (t - 0.80) / 0.20
                bridge.set_volume(from_deck, _lerp(1.0, 0.0, ft))

            await asyncio.sleep(interval)

        bridge.set_volume(from_deck, 0.0)

        await _cleanup(bridge, from_deck, to_deck)
        logger.info("mid_scoop_vocal_blend complete")

    # ------------------------------------------------------------------
    # 9. loop_extend_transition
    # ------------------------------------------------------------------

    async def loop_extend_transition(
        self,
        bridge: MixxxBridge,
        from_deck: int,
        to_deck: int,
        duration: float = 14.0,
    ) -> None:
        """8-beat loop on outgoing → blend incoming → bass swap → exit loop → fade."""
        logger.info(
            "loop_extend_transition: deck %d → deck %d over %.1fs",
            from_deck, to_deck, duration,
        )
        await _start_incoming(bridge, to_deck)

        # Engage 8-beat loop on outgoing
        bridge.beatloop(from_deck, 8)

        # Prep incoming
        bridge.set_eq_low(to_deck, 0.0)
        bridge.set_volume(to_deck, 1.0)
        cf_start = _cf_start(from_deck)
        cf_end = _cf_end(from_deck)
        bridge.set_crossfader(cf_start)

        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps

        loop_exited = False

        for i in range(total_steps + 1):
            t = i / total_steps

            # Crossfader blend
            bridge.set_crossfader(_lerp(cf_start, cf_end, t))

            # Phase 1 (0-40%): incoming blends in under the loop
            # — crossfader handles it

            # Phase 2 (40-60%): bass swap
            if 0.40 <= t <= 0.60:
                bt = (t - 0.40) / 0.20
                bridge.set_eq_low(from_deck, _lerp(1.0, 0.0, bt))
                bridge.set_eq_low(to_deck, _lerp(0.0, 1.0, bt))

            # Phase 3 (65%): exit the loop
            if t >= 0.65 and not loop_exited:
                bridge.loop_toggle(from_deck)
                loop_exited = True

            # Phase 4 (65-100%): fade outgoing
            if t >= 0.65:
                ft = (t - 0.65) / 0.35
                bridge.set_volume(from_deck, _lerp(1.0, 0.0, ft))

            await asyncio.sleep(interval)

        bridge.set_volume(from_deck, 0.0)

        await _cleanup(bridge, from_deck, to_deck)
        logger.info("loop_extend_transition complete")

    # ------------------------------------------------------------------
    # 10. reverb_wash
    # ------------------------------------------------------------------

    async def reverb_wash(
        self,
        bridge: MixxxBridge,
        from_deck: int,
        to_deck: int,
        duration: float = 5.0,
    ) -> None:
        """Reverb drenches outgoing, kill bass, then cut clean to incoming."""
        logger.info(
            "reverb_wash: deck %d → deck %d over %.1fs",
            from_deck, to_deck, duration,
        )
        await _start_incoming(bridge, to_deck)

        cf_start = _cf_start(from_deck)
        cf_end = _cf_end(from_deck)
        bridge.set_crossfader(cf_start)
        bridge.set_volume(to_deck, 1.0)

        # Enable reverb on outgoing
        bridge.enable_fx_on_deck(1, from_deck)
        bridge.enable_fx_effect(1)

        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps

        for i in range(total_steps + 1):
            t = i / total_steps

            # Reverb ramp 0 → 0.9 over first 60%
            if t <= 0.60:
                rt = t / 0.60
                bridge.set_fx_mix(1, _lerp(0.0, 0.9, rt))

            # Kill outgoing bass at 20%
            if t >= 0.20:
                bridge.set_eq_low(from_deck, 0.0)

            # Crossfader snap at 70%
            if t >= 0.70:
                bridge.set_crossfader(cf_end)
                # Fade outgoing volume over remaining 30%
                ft = (t - 0.70) / 0.30
                bridge.set_volume(from_deck, _lerp(1.0, 0.0, ft))

            await asyncio.sleep(interval)

        bridge.set_volume(from_deck, 0.0)
        bridge.set_crossfader(cf_end)

        await _cleanup(bridge, from_deck, to_deck)
        logger.info("reverb_wash complete")

    # ------------------------------------------------------------------
    # 11. tension_drop
    # ------------------------------------------------------------------

    async def tension_drop(
        self,
        bridge: MixxxBridge,
        from_deck: int,
        to_deck: int,
        duration: float = 9.0,
    ) -> None:
        """TENSION phase → THE DROP.  Kill bass + HP sweep, then snap in."""
        logger.info(
            "tension_drop: deck %d → deck %d over %.1fs",
            from_deck, to_deck, duration,
        )
        await _start_incoming(bridge, to_deck)

        cf_start = _cf_start(from_deck)
        cf_end = _cf_end(from_deck)
        bridge.set_crossfader(cf_start)
        bridge.set_volume(to_deck, 1.0)

        # Incoming starts silent behind crossfader
        bridge.set_eq_low(to_deck, 0.0)

        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps

        dropped = False

        for i in range(total_steps + 1):
            t = i / total_steps

            # ── TENSION PHASE (0-60%) ──
            if t < 0.60:
                tension_t = t / 0.60

                # Kill outgoing bass progressively
                bridge.set_eq_low(from_deck, _lerp(1.0, 0.0, tension_t))
                # Boost outgoing highs
                bridge.set_eq_high(from_deck, _lerp(1.0, 1.5, tension_t))
                # HP filter sweep on outgoing
                bridge.set_filter(from_deck, _lerp(0.5, 0.85, tension_t))

            # ── THE DROP (at 60%) ──
            if t >= 0.60 and not dropped:
                dropped = True
                # SNAP crossfader to incoming
                bridge.set_crossfader(cf_end)
                # Incoming at full: restore bass
                bridge.set_eq_low(to_deck, 1.0)
                bridge.set_eq_mid(to_deck, 1.0)
                bridge.set_eq_high(to_deck, 1.0)
                bridge.set_filter(to_deck, 0.5)
                # Kill outgoing
                bridge.set_volume(from_deck, 0.0)

            # ── POST-DROP (60-100%): outgoing stays dead ──
            if t >= 0.60:
                bridge.set_volume(from_deck, 0.0)

            await asyncio.sleep(interval)

        await _cleanup(bridge, from_deck, to_deck)
        logger.info("tension_drop complete")

    # ------------------------------------------------------------------
    # 12. hi_hat_swap_blend
    # ------------------------------------------------------------------

    async def hi_hat_swap_blend(
        self,
        bridge: MixxxBridge,
        from_deck: int,
        to_deck: int,
        duration: float = 10.0,
    ) -> None:
        """Swap highs first → bass → mids → fade outgoing."""
        logger.info(
            "hi_hat_swap_blend: deck %d → deck %d over %.1fs",
            from_deck, to_deck, duration,
        )
        await _start_incoming(bridge, to_deck)

        # Prep incoming with all EQ zeroed
        bridge.set_eq_low(to_deck, 0.0)
        bridge.set_eq_mid(to_deck, 0.0)
        bridge.set_eq_high(to_deck, 0.0)
        bridge.set_volume(to_deck, 1.0)
        cf_start = _cf_start(from_deck)
        cf_end = _cf_end(from_deck)
        bridge.set_crossfader(cf_start)

        steps_per_sec = 15
        total_steps = max(1, int(duration * steps_per_sec))
        interval = duration / total_steps

        for i in range(total_steps + 1):
            t = i / total_steps

            # Crossfader travels full range
            bridge.set_crossfader(_lerp(cf_start, cf_end, t))

            # Phase 1 (0-30%): highs swap
            if t <= 0.30:
                ht = t / 0.30
                bridge.set_eq_high(from_deck, _lerp(1.0, 0.0, ht))
                bridge.set_eq_high(to_deck, _lerp(0.0, 1.0, ht))

            # Phase 2 (30-60%): bass swap
            if 0.30 <= t <= 0.60:
                bt = (t - 0.30) / 0.30
                bridge.set_eq_low(from_deck, _lerp(1.0, 0.0, bt))
                bridge.set_eq_low(to_deck, _lerp(0.0, 1.0, bt))

            # Phase 3 (60-80%): mids swap
            if 0.60 <= t <= 0.80:
                mt = (t - 0.60) / 0.20
                bridge.set_eq_mid(from_deck, _lerp(1.0, 0.0, mt))
                bridge.set_eq_mid(to_deck, _lerp(0.0, 1.0, mt))

            # Phase 4 (80-100%): fade outgoing
            if t >= 0.80:
                ft = (t - 0.80) / 0.20
                bridge.set_volume(from_deck, _lerp(1.0, 0.0, ft))

            await asyncio.sleep(interval)

        # Ensure incoming is fully restored
        bridge.set_eq_high(to_deck, 1.0)
        bridge.set_eq_mid(to_deck, 1.0)
        bridge.set_eq_low(to_deck, 1.0)
        bridge.set_volume(from_deck, 0.0)

        await _cleanup(bridge, from_deck, to_deck)
        logger.info("hi_hat_swap_blend complete")

    # ------------------------------------------------------------------
    # execute() — convenience dispatcher
    # ------------------------------------------------------------------

    TECHNIQUES = [
        "bass_swap_blend", "filter_sweep_transition", "echo_fade",
        "hard_cut_on_beat", "brake_cut", "spinback_drop",
        "gradual_frequency_blend", "mid_scoop_vocal_blend",
        "loop_extend_transition", "reverb_wash", "tension_drop",
        "hi_hat_swap_blend",
    ]

    def list_techniques(self) -> list[str]:
        """Return all available technique names."""
        return list(self.TECHNIQUES)

    async def execute(
        self,
        technique_name: str,
        bridge: MixxxBridge,
        from_deck: int,
        to_deck: int,
        duration: float | None = None,
    ) -> None:
        """Execute a named technique by string lookup."""
        fn = getattr(self, technique_name)
        if duration is not None:
            await fn(bridge, from_deck, to_deck, duration=duration)
        else:
            await fn(bridge, from_deck, to_deck)
