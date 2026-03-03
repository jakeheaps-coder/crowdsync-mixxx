"""Mixxx Bridge: controls Mixxx DJ software from Python via virtual MIDI.

Architecture:
  1. A persistent background process holds a virtual MIDI port open
  2. This bridge writes MIDI commands to /tmp/crowdsync_midi_cmd.json
  3. The background process reads the file and sends MIDI to Mixxx
  4. Mixxx executes the commands via the CrowdSync controller mapping

MIDI CC Map (from crowdsync_controller.js):
  CC 1  = Crossfader (0=left, 64=center, 127=right)
  CC 2  = Deck 1 Volume
  CC 3  = Deck 2 Volume
  CC 4  = Deck 1 EQ Low
  CC 5  = Deck 1 EQ Mid
  CC 6  = Deck 1 EQ High
  CC 7  = Deck 2 EQ Low
  CC 8  = Deck 2 EQ Mid
  CC 9  = Deck 2 EQ High
  CC 10 = Deck 1 Filter
  CC 11 = Deck 2 Filter
  CC 12 = Master Volume

MIDI Notes:
  Note 1 = Deck 1 Play/Pause toggle
  Note 2 = Deck 2 Play/Pause toggle
  Note 3 = Deck 1 Sync
  Note 4 = Deck 2 Sync
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

CMD_FILE = "/tmp/crowdsync_midi_cmd.json"
BRIDGE_SCRIPT = Path(__file__).parent.parent / "scripts" / "midi_bridge.py"

# MIDI message constants
NOTE_ON = 0x90
NOTE_OFF = 0x80
CC = 0xB0


class MixxxBridge:
    """Controls Mixxx via virtual MIDI through a persistent bridge process."""

    LOAD_CMD_FILE = "/tmp/crowdsync_load.json"

    def __init__(self):
        self._bridge_process: Optional[subprocess.Popen] = None
        self._deck_playing: dict[int, bool] = {1: False, 2: False}

    def load_track_file(self, deck: int, filepath: str) -> None:
        """Load a track by file path onto a specific deck.

        Uses our custom CrowdSync IPC added to the Mixxx fork.
        Writes a JSON command to /tmp/crowdsync_load.json which
        Mixxx polls every 100ms and loads via slotLoadToDeck().
        """
        try:
            cmd = {"deck": deck, "path": filepath}
            with open(self.LOAD_CMD_FILE, "w") as f:
                json.dump(cmd, f)
            logger.info(f"Deck {deck}: Loading {Path(filepath).stem[:30]}")
        except Exception as e:
            logger.error(f"Failed to write load command: {e}")

    def start_bridge(self) -> bool:
        """Start the persistent MIDI bridge background process.

        This must be running BEFORE Mixxx launches.
        """
        # Check if bridge is already running
        if self._bridge_process and self._bridge_process.poll() is None:
            logger.info("MIDI bridge already running")
            return True

        try:
            self._bridge_process = subprocess.Popen(
                ["python3", str(BRIDGE_SCRIPT)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            time.sleep(1)
            if self._bridge_process.poll() is not None:
                logger.error("MIDI bridge process died immediately")
                return False
            logger.info(f"MIDI bridge started (PID {self._bridge_process.pid})")
            return True
        except Exception as e:
            logger.error(f"Failed to start MIDI bridge: {e}")
            return False

    def stop_bridge(self) -> None:
        """Stop the MIDI bridge process."""
        if self._bridge_process:
            self._bridge_process.terminate()
            self._bridge_process = None
            logger.info("MIDI bridge stopped")

    def _send(self, messages: list[dict]) -> None:
        """Send MIDI messages via the file-based command queue."""
        try:
            with open(CMD_FILE, "w") as f:
                json.dump(messages, f)
        except Exception as e:
            logger.error(f"Failed to write MIDI command: {e}")

    def _send_cc(self, cc_num: int, value: int, delay: float = 0.05) -> None:
        """Send a single MIDI CC message."""
        self._send([{"msg": [CC, cc_num, max(0, min(127, value))], "delay": delay}])

    def _send_note(self, note: int, velocity: int = 127, delay: float = 0.1) -> None:
        """Send a MIDI Note On message."""
        self._send([{"msg": [NOTE_ON, note, velocity], "delay": delay}])

    # ----- Deck Control -----

    def play(self, deck: int) -> None:
        """Force play ON (not a toggle)."""
        note = 1 if deck == 1 else 2  # Note 1/2 = force play ON
        self._send_note(note)
        self._deck_playing[deck] = True
        logger.info(f"Deck {deck}: Play")

    def pause(self, deck: int) -> None:
        """Force pause (play OFF)."""
        note = 5 if deck == 1 else 6  # Note 5/6 = force pause
        self._send_note(note)
        self._deck_playing[deck] = False
        logger.info(f"Deck {deck}: Pause")

    def keylock(self, deck: int) -> None:
        """Enable keylock (pitch stays same when tempo changes)."""
        note = 7 if deck == 1 else 8
        self._send_note(note)
        logger.info(f"Deck {deck}: Keylock enabled")

    def sync(self, deck: int) -> None:
        """Enable beat sync (with keylock to prevent pitch shift)."""
        # Enable keylock FIRST so pitch doesn't change
        self.keylock(deck)
        import time
        time.sleep(0.1)
        note = 3 if deck == 1 else 4
        self._send_note(note)
        logger.info(f"Deck {deck}: Sync enabled")

    def set_position(self, deck: int, position_normalized: float) -> None:
        """Set playback position (0.0=start, 1.0=end)."""
        cc = 20 if deck == 1 else 21
        self._send_cc(cc, int(position_normalized * 127))

    def load_track_from_library(self, deck: int) -> None:
        """Load the currently selected library track onto a deck."""
        note = 10 if deck == 1 else 11
        self._send_note(note)
        logger.info(f"Deck {deck}: Load selected track")

    def load_and_play(self, deck: int) -> None:
        """Load the currently selected library track and start playing."""
        note = 12 if deck == 1 else 13
        self._send_note(note)
        self._deck_playing[deck] = True
        logger.info(f"Deck {deck}: Load selected and play")

    def library_move_down(self, steps: int = 1) -> None:
        """Navigate down in the library list."""
        for _ in range(steps):
            self._send_note(20, delay=0.05)

    def library_move_up(self, steps: int = 1) -> None:
        """Navigate up in the library list."""
        for _ in range(steps):
            self._send_note(21, delay=0.05)

    def library_select(self) -> None:
        """Select/enter the current library item."""
        self._send_note(22)

    def library_focus_forward(self) -> None:
        """Move focus to the next library panel."""
        self._send_note(23)

    async def load_track_by_position(self, deck: int, library_position: int) -> None:
        """Load a track by navigating to a specific position in the library.

        This navigates Mixxx's library browser to the given position
        and loads the track onto the specified deck.
        """
        # Move to top of library first
        self.library_move_up(200)
        await asyncio.sleep(0.5)

        # Navigate to the target position
        if library_position > 0:
            self.library_move_down(library_position)
            await asyncio.sleep(0.3)

        # Load onto deck
        self.load_and_play(deck)
        logger.info(f"Deck {deck}: Loaded track at library position {library_position}")

    # ----- Mixing -----

    def set_crossfader(self, value: float) -> None:
        """Set crossfader. -1.0=left, 0.0=center, 1.0=right."""
        midi_val = int((value + 1.0) / 2.0 * 127)
        self._send_cc(1, midi_val)

    def set_volume(self, deck: int, value: float) -> None:
        """Set deck volume (0.0 to 1.0)."""
        cc = 2 if deck == 1 else 3
        self._send_cc(cc, int(value * 127))

    def set_master_volume(self, value: float) -> None:
        """Set master volume (0.0 to 1.0)."""
        self._send_cc(12, int(value * 127))

    # ----- EQ -----

    def set_eq_low(self, deck: int, value: float) -> None:
        """Set low EQ. Value is 0.0-1.0 where 1.0 = normal (center).

        Controller JS maps MIDI 0-127 → 0.0-4.0 in Mixxx.
        So 1.0 (normal) = MIDI 32, 0.0 (kill) = MIDI 0, 4.0 (max boost) = MIDI 127.
        """
        cc = 4 if deck == 1 else 7
        midi_val = int(value / 4.0 * 127)
        self._send_cc(cc, midi_val)

    def set_eq_mid(self, deck: int, value: float) -> None:
        """Set mid EQ. Value 0.0-4.0 (1.0 = normal)."""
        cc = 5 if deck == 1 else 8
        midi_val = int(value / 4.0 * 127)
        self._send_cc(cc, midi_val)

    def set_eq_high(self, deck: int, value: float) -> None:
        """Set high EQ. Value 0.0-4.0 (1.0 = normal)."""
        cc = 6 if deck == 1 else 9
        midi_val = int(value / 4.0 * 127)
        self._send_cc(cc, midi_val)

    def set_filter(self, deck: int, value: float) -> None:
        """Set filter (0.0=LP, 0.5=off, 1.0=HP)."""
        cc = 10 if deck == 1 else 11
        self._send_cc(cc, int(value * 127))

    # ----- Transition Helpers -----

    async def blend_transition(
        self,
        from_deck: int,
        to_deck: int,
        duration_sec: float = 10.0,
        steps_per_sec: int = 15,
    ) -> None:
        """Execute a smooth blend transition between two decks via MIDI.

        Phase 1 (0-30%): Incoming bleeds in, bass cut
        Phase 2 (30-70%): Both audible, bass swap at center
        Phase 3 (70-100%): Outgoing fades
        """
        total_steps = max(1, int(duration_sec * steps_per_sec))
        dt = duration_sec / total_steps

        # Kill bass on incoming deck
        self.set_eq_low(to_deck, 0.0)

        # CRITICAL: Start playing the incoming deck FIRST and wait for it to actually start
        self.play(to_deck)
        await asyncio.sleep(0.5)  # Give Mixxx time to start playback
        # Send play again to be sure (sometimes first one doesn't take)
        self.play(to_deck)
        await asyncio.sleep(0.3)

        logger.info(f"Transition: Deck {from_deck} → Deck {to_deck} ({duration_sec:.1f}s)")

        for i in range(total_steps + 1):
            t = i / total_steps

            if t <= 0.3:
                # Phase 1: Bleed-in
                p = t / 0.3
                cf = -1.0 + p * 0.5 if from_deck == 1 else 1.0 - p * 0.5
                self.set_crossfader(cf)
                self.set_eq_low(to_deck, 0.0)

            elif t <= 0.55:
                # Phase 2: Both audible, approaching bass swap
                p = (t - 0.3) / 0.25
                cf = -0.5 + p * 0.5 if from_deck == 1 else 0.5 - p * 0.5
                self.set_crossfader(cf)

            elif t <= 0.6:
                # Bass swap moment
                p = (t - 0.55) / 0.05
                self.set_crossfader(0.0)  # Center
                self.set_eq_low(to_deck, p)
                self.set_eq_low(from_deck, 1.0 - p)

            else:
                # Phase 3: Outgoing fades
                p = (t - 0.6) / 0.4
                cf = p if from_deck == 1 else -p
                self.set_crossfader(cf)

            await asyncio.sleep(dt)

        # Clean up
        self.set_eq_low(from_deck, 1.0)
        self.set_eq_low(to_deck, 1.0)
        cf_final = 1.0 if from_deck == 1 else -1.0
        self.set_crossfader(cf_final)
        self.pause(from_deck)

        logger.info(f"Transition complete → Deck {to_deck}")

    async def hard_cut(self, from_deck: int, to_deck: int) -> None:
        """Quick 2-second cut between decks."""
        self.play(to_deck)
        self.set_eq_low(to_deck, 0.3)

        steps = 30
        for i in range(steps):
            t = i / steps
            s = t * t * (3 - 2 * t)
            cf = (-1.0 + s * 2.0) if from_deck == 1 else (1.0 - s * 2.0)
            self.set_crossfader(cf)
            if t > 0.4:
                self.set_eq_low(to_deck, 0.3 + (t - 0.4) * 1.17)
                self.set_eq_low(from_deck, max(0, 1.0 - (t - 0.4) * 1.67))
            await asyncio.sleep(0.066)

        cf_final = 1.0 if from_deck == 1 else -1.0
        self.set_crossfader(cf_final)
        self.set_eq_low(from_deck, 1.0)
        self.set_eq_low(to_deck, 1.0)
        self.pause(from_deck)

    # ----- State (reads REAL state from Mixxx via file IPC) -----

    STATE_FILE = "/tmp/crowdsync_state.json"

    def read_mixxx_state(self) -> dict:
        """Read actual state from Mixxx (written every 200ms by our fork)."""
        try:
            if not os.path.exists(self.STATE_FILE):
                return {}
            with open(self.STATE_FILE, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}

    def is_deck_playing(self, deck: int) -> bool:
        state = self.read_mixxx_state()
        return state.get(f"deck{deck}", {}).get("playing", False)

    def get_deck_position(self, deck: int) -> float:
        state = self.read_mixxx_state()
        return state.get(f"deck{deck}", {}).get("playposition", 0.0)

    def get_deck_bpm(self, deck: int) -> float:
        state = self.read_mixxx_state()
        return state.get(f"deck{deck}", {}).get("bpm", 0.0)

    def get_deck_duration(self, deck: int) -> float:
        state = self.read_mixxx_state()
        return state.get(f"deck{deck}", {}).get("duration", 0.0)

    def get_real_crossfader(self) -> float:
        return self.read_mixxx_state().get("crossfader", 0.0)

    async def wait_for_play(self, deck: int, timeout: float = 5.0) -> bool:
        """Wait until Mixxx confirms a deck is actually playing."""
        start = asyncio.get_event_loop().time()
        while asyncio.get_event_loop().time() - start < timeout:
            if self.is_deck_playing(deck):
                return True
            self.play(deck)  # Retry play each loop
            await asyncio.sleep(0.3)
        logger.warning(f"Deck {deck}: Play not confirmed after {timeout}s")
        return False

    async def wait_for_load(self, deck: int, timeout: float = 5.0) -> bool:
        """Wait until Mixxx confirms a track is loaded."""
        start = asyncio.get_event_loop().time()
        while asyncio.get_event_loop().time() - start < timeout:
            state = self.read_mixxx_state()
            if state.get(f"deck{deck}", {}).get("track_loaded", False):
                return True
            await asyncio.sleep(0.2)
        logger.warning(f"Deck {deck}: Track not loaded after {timeout}s")
        return False

    def get_state(self) -> dict:
        return self.read_mixxx_state()

    # ----- Gain & Monitoring -----

    def set_pregain(self, deck: int, value: float) -> None:
        """Set pregain (0.0 to 4.0, 1.0 = unity)."""
        cc = 13 if deck == 1 else 14
        self._send_cc(cc, int(value / 4.0 * 127))

    def set_headphone_volume(self, value: float) -> None:
        """Set headphone volume (0.0 to 1.0)."""
        self._send_cc(15, int(value * 127))

    def set_headphone_mix(self, value: float) -> None:
        """Set headphone mix (0.0=cue only, 1.0=main only)."""
        self._send_cc(16, int(value * 127))

    def set_pfl(self, deck: int, on: bool = True) -> None:
        """Toggle pre-fader listen (headphone preview) for a deck."""
        self._send_note(46 if deck == 1 else 47)

    # ----- Rate / Tempo / Pitch -----

    def set_rate(self, deck: int, rate: float) -> None:
        """Set playback rate. -1.0 to +1.0 (0.0 = normal speed)."""
        cc = 30 if deck == 1 else 31
        self._send_cc(cc, int((rate + 1.0) / 2.0 * 127))

    def set_pitch_adjust(self, deck: int, adj: float) -> None:
        """Set pitch adjustment independent of tempo. -1.0 to +1.0."""
        cc = 32 if deck == 1 else 33
        self._send_cc(cc, int((adj + 1.0) / 2.0 * 127))

    def nudge_tempo_up(self, deck: int) -> None:
        """Momentary speed bump (rate_temp_up)."""
        self._send_note(70 if deck == 1 else 71)

    def nudge_tempo_down(self, deck: int) -> None:
        """Momentary slow (rate_temp_down)."""
        self._send_note(72 if deck == 1 else 73)

    # ----- Effects (3 units) -----

    def set_fx_mix(self, unit: int, value: float) -> None:
        """Set effect unit dry/wet mix (0=dry, 1=full wet). Unit 1-3."""
        cc_map = {1: 40, 2: 44, 3: 48}
        self._send_cc(cc_map[unit], int(value * 127))

    def set_fx_super(self, unit: int, value: float) -> None:
        """Set effect unit super knob (meta-parameter). 0.0-1.0."""
        cc_map = {1: 41, 2: 45, 3: 49}
        self._send_cc(cc_map[unit], int(value * 127))

    def set_fx_param(self, unit: int, param: int, value: float) -> None:
        """Set effect parameter. unit=1-3, param=1-2, value=0.0-1.0."""
        base_map = {1: 42, 2: 46, 3: 50}
        cc = base_map[unit] + (param - 1)
        self._send_cc(cc, int(value * 127))

    def enable_fx_on_deck(self, unit: int, deck: int) -> None:
        """Toggle routing a deck through an effect unit."""
        note_map = {(1, 1): 50, (1, 2): 51, (2, 1): 55, (2, 2): 56, (3, 1): 60, (3, 2): 61}
        self._send_note(note_map[(unit, deck)])

    def enable_fx_effect(self, unit: int) -> None:
        """Toggle the effect on/off within a unit."""
        note_map = {1: 52, 2: 57, 3: 62}
        self._send_note(note_map[unit])

    def next_fx_chain(self, unit: int) -> None:
        """Cycle to the next effect in a unit."""
        note_map = {1: 53, 2: 58}
        if unit in note_map:
            self._send_note(note_map[unit])

    def prev_fx_chain(self, unit: int) -> None:
        """Cycle to the previous effect in a unit."""
        note_map = {1: 54, 2: 59}
        if unit in note_map:
            self._send_note(note_map[unit])

    # ----- EQ Kill Switches -----

    def kill_low(self, deck: int) -> None:
        """Toggle instant bass kill."""
        self._send_note(80 if deck == 1 else 83)

    def kill_mid(self, deck: int) -> None:
        """Toggle instant mid kill."""
        self._send_note(81 if deck == 1 else 84)

    def kill_high(self, deck: int) -> None:
        """Toggle instant high kill."""
        self._send_note(82 if deck == 1 else 85)

    # ----- Loops -----

    def beatloop(self, deck: int, beats: int = 4) -> None:
        """Activate a beatloop. beats: 1, 2, 4, 8, 16, 32."""
        base = 90 if deck == 1 else 100
        beat_offset = {1: 0, 2: 1, 4: 2, 8: 3, 16: 4, 32: 5}
        self._send_note(base + beat_offset.get(beats, 2))

    def loop_double(self, deck: int) -> None:
        """Double the loop length."""
        self._send_note(96 if deck == 1 else 106)

    def loop_halve(self, deck: int) -> None:
        """Halve the loop length."""
        self._send_note(97 if deck == 1 else 107)

    def loop_toggle(self, deck: int) -> None:
        """Exit or re-enter the current loop."""
        self._send_note(98 if deck == 1 else 108)

    def loop_set_in(self, deck: int) -> None:
        """Set loop start point at current position."""
        self._send_note(99 if deck == 1 else 109)

    # ----- Beat Jump -----

    def beatjump_forward(self, deck: int) -> None:
        """Jump forward by beatjump_size beats."""
        self._send_note(110 if deck == 1 else 112)

    def beatjump_backward(self, deck: int) -> None:
        """Jump backward by beatjump_size beats."""
        self._send_note(111 if deck == 1 else 113)

    def set_beatjump_size(self, deck: int, beats: float) -> None:
        """Set beat jump size (in beats)."""
        cc = 60 if deck == 1 else 61
        # Map beats to 0-127: log2 scale, 0.5 beats = 0, 256 beats = 127
        import math
        val = int((math.log2(max(0.5, beats)) + 1) / 10 * 127)
        self._send_cc(cc, max(0, min(127, val)))

    # ----- Hot Cues -----

    def hotcue_activate(self, deck: int, cue_num: int) -> None:
        """Activate a hot cue (jump to it, or set it if not set). cue_num: 1-4."""
        base = 114 if deck == 1 else 120
        self._send_note(base + (cue_num - 1))

    def hotcue_clear(self, deck: int, cue_num: int) -> None:
        """Clear a hot cue. cue_num: 1-2."""
        base = 118 if deck == 1 else 124
        self._send_note(base + (cue_num - 1))

    # ----- Deck Modes -----

    def set_quantize(self, deck: int, on: bool = True) -> None:
        """Enable quantize (snaps loops/cues to beat grid)."""
        self._send_note(34 if deck == 1 else 35)

    def set_slip_mode(self, deck: int) -> None:
        """Toggle slip mode (background playback continues during loops/scratches)."""
        self._send_note(36 if deck == 1 else 37)

    def set_reverse(self, deck: int) -> None:
        """Toggle reverse playback."""
        self._send_note(38 if deck == 1 else 39)

    def set_mute(self, deck: int) -> None:
        """Toggle mute on a deck."""
        cc = 70 if deck == 1 else 71
        self._send_cc(cc, 127)  # Toggle via CC

    def cue_set(self, deck: int) -> None:
        """Set cue point at current position."""
        self._send_note(40 if deck == 1 else 41)

    def cue_goto_play(self, deck: int) -> None:
        """Jump to cue point and play."""
        self._send_note(42 if deck == 1 else 43)

    def cue_goto_stop(self, deck: int) -> None:
        """Jump to cue point and stop."""
        self._send_note(44 if deck == 1 else 45)

    # ----- Vinyl / Creative Effects -----

    def brake(self, deck: int) -> None:
        """Vinyl brake effect — decelerates to stop."""
        self._send_note(48 if deck == 1 else 49)
        logger.info(f"Deck {deck}: Brake")

    def spinback(self, deck: int) -> None:
        """Spinback effect — reverse scratch."""
        self._send_note(74 if deck == 1 else 75)
        logger.info(f"Deck {deck}: Spinback")

    def soft_start(self, deck: int) -> None:
        """Soft start — gradual speed-up from stop."""
        self._send_note(76 if deck == 1 else 77)
        logger.info(f"Deck {deck}: Soft start")

    def set_brake_speed(self, deck: int, speed: float) -> None:
        """Set brake speed (0.0=instant, 1.0=slow). Call before brake()."""
        cc = 72 if deck == 1 else 73
        self._send_cc(cc, int(speed * 127))

    # ----- Samplers -----

    def sampler_play(self, num: int) -> None:
        """Play sampler (1 or 2)."""
        self._send_note(126 if num == 1 else 127)

    def set_sampler_volume(self, num: int, volume: float) -> None:
        """Set sampler volume (0.0 to 1.0)."""
        cc = 74 if num == 1 else 75
        self._send_cc(cc, int(volume * 127))

    # ----- Extended State Readers -----

    def get_beat_distance(self, deck: int) -> float:
        """How far to next beat (0.0 = on beat, 0.5 = between beats)."""
        return self.read_mixxx_state().get(f"deck{deck}", {}).get("beat_distance", 0.5)

    def is_loop_active(self, deck: int) -> bool:
        """Check if a loop is currently active."""
        return self.read_mixxx_state().get(f"deck{deck}", {}).get("loop_enabled", False)

    def get_loop_bounds(self, deck: int) -> tuple[float, float]:
        """Get loop start and end positions."""
        d = self.read_mixxx_state().get(f"deck{deck}", {})
        return (d.get("loop_start_position", -1), d.get("loop_end_position", -1))

    def get_fx_mix(self, unit: int) -> float:
        """Get current effect unit dry/wet mix."""
        return self.read_mixxx_state().get(f"fx{unit}_mix", 0.0)

    def is_fx_enabled_on_deck(self, unit: int, deck: int) -> bool:
        """Check if an effect unit is routed to a deck."""
        return bool(self.read_mixxx_state().get(f"fx{unit}_enabled_deck{deck}", 0))

    def get_hotcue_position(self, deck: int, cue_num: int) -> float:
        """Get hot cue position (-1 if not set)."""
        return self.read_mixxx_state().get(f"deck{deck}", {}).get(
            f"hotcue_{cue_num}_position", -1
        )

    def is_quantize_on(self, deck: int) -> bool:
        return bool(self.read_mixxx_state().get(f"deck{deck}", {}).get("quantize", 0))

    def is_slip_on(self, deck: int) -> bool:
        return bool(self.read_mixxx_state().get(f"deck{deck}", {}).get("slip_enabled", 0))
