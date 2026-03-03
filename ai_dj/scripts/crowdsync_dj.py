#!/usr/bin/env python3
"""CrowdSync AI DJ — Main brain loop that controls Mixxx.

This is the autonomous DJ that:
1. Selects tracks using the wedding brain (energy, era, genre, safety)
2. Loads them onto Mixxx decks via our custom IPC
3. Cues to the best section (dynamic cue points)
4. Transitions between decks using 12 DJ techniques
5. Makes real-time EQ/filter adjustments during playback
6. Handles wedding phases, requests, and rescue tracks

Usage:
    # First start the MIDI bridge, then Mixxx, then this:
    python scripts/crowdsync_dj.py
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from analyzer.cue_points import compute_cue_points
from analyzer.db import TrackDB, TrackRecord
from brain.dj_techniques import TransitionEngine
from brain.energy_curve import EnergyCurveManager
from brain.event_timeline import EventTimeline
from brain.generation_rotation import EraRotation
from brain.live_adjustments import LiveDJAdjustments, TempoFlowManager
from brain.request_queue import RequestQueue
from brain.rescue_tracks import RescueTrackSystem
from brain.rules_engine import select_next_track
from brain.safety_filter import SafetyFilter
from brain.track_selector import TrackSelector
from brain.transition_strategy import TransitionContext, TransitionStrategy
from engine.mixxx_bridge import MixxxBridge

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(name)s | %(levelname)s | %(message)s")
logger = logging.getLogger("crowdsync")

CMD_FILE = "/tmp/crowdsync_cmd.json"


def read_command() -> str | None:
    """Read and consume a command from /tmp/crowdsync_cmd.json.

    Commands: "pause", "resume", "skip", "stop"
    Write with: echo '{"cmd":"pause"}' > /tmp/crowdsync_cmd.json
    """
    try:
        if not os.path.exists(CMD_FILE):
            return None
        with open(CMD_FILE, "r") as f:
            data = json.load(f)
        os.remove(CMD_FILE)  # Consume it
        return data.get("cmd")
    except (json.JSONDecodeError, OSError):
        return None


async def main():
    # Initialize brain modules
    db = TrackDB()
    await db.init()

    timeline = EventTimeline()
    timeline.load_template()

    safety = SafetyFilter()
    safety.load_config()

    era = EraRotation()
    era.load_config()

    energy = EnergyCurveManager()
    rescue = RescueTrackSystem(db)
    await rescue.init()
    request_queue = RequestQueue(safety)

    selector = TrackSelector(
        db=db, energy_manager=energy, timeline=timeline,
        safety=safety, era_rotation=era,
        request_queue=request_queue, rescue=rescue,
    )

    bridge = MixxxBridge()

    # Initialize DJ intelligence modules
    techniques = TransitionEngine()
    strategy = TransitionStrategy()
    live_dj = LiveDJAdjustments()
    tempo_flow = TempoFlowManager()
    technique_history: list[str] = []

    # Get all tracks with files
    all_tracks = await db.search(limit=200)
    playable = [t for t in all_tracks if t.file_path and t.bpm and t.bpm > 0]
    logger.info(f"Library: {len(playable)} playable tracks")

    if len(playable) < 2:
        logger.error("Need at least 2 playable tracks")
        return

    # Start event at open dancing
    timeline.start()
    timeline.jump_to("open_dancing")

    # Pick first track
    random.shuffle(playable)
    track_a = playable[0]

    import librosa

    # Load track A and wait for Mixxx to confirm
    logger.info(f"Loading Deck 1: {track_a.artist} - {track_a.title}")
    bridge.load_track_file(1, track_a.file_path)
    loaded = await bridge.wait_for_load(1, timeout=5.0)
    if not loaded:
        logger.error("Failed to load track A!")
        return

    # Compute cue points for track A
    y_a, _ = librosa.load(track_a.file_path, sr=44100, mono=True)
    cue_a = compute_cue_points(y_a, sr=44100)
    duration_a = bridge.get_deck_duration(1) or (len(y_a) / 44100)

    # Cue Deck 1 to the best section
    cue_in_norm = cue_a["cue_in_sec"] / duration_a
    bridge.set_position(1, cue_in_norm)
    await asyncio.sleep(0.3)

    # Start playing and CONFIRM it started
    bridge.set_crossfader(-1.0)
    bridge.set_master_volume(0.8)
    playing = await bridge.wait_for_play(1, timeout=3.0)
    if not playing:
        logger.error("Deck 1 didn't start playing!")
        return

    # Wait 3 seconds for Mixxx to finish analyzing BPM/key
    await asyncio.sleep(3)
    actual_bpm = bridge.get_deck_bpm(1)
    if actual_bpm == 0:
        actual_bpm = track_a.bpm or 120
        logger.info(f"  Mixxx BPM not ready, using DB: {actual_bpm:.0f}")
    logger.info(f"PLAYING: {track_a.artist} - {track_a.title} (cue={cue_a['cue_in_sec']:.0f}s, play={cue_a['play_duration_sec']:.0f}s, bpm={actual_bpm:.0f})")
    tempo_flow.record_bpm(actual_bpm)

    active_deck = 1
    current_track = track_a
    current_cue = cue_a
    recently_played = [track_a.id]
    selector.record_played(track_a.id or 0, genre=track_a.genre or "")
    next_track_ready = False
    next_track = None
    next_cue = None
    chosen_technique = "bass_swap_blend"
    chosen_duration = 10.0
    seconds_playing = 0

    paused = False

    logger.info("CONTROLS: echo '{\"cmd\":\"pause\"}' > /tmp/crowdsync_cmd.json")
    logger.info("          cmd = pause | resume | skip | stop")
    logger.info(f"DJ TECHNIQUES: {', '.join(techniques.list_techniques())}")

    try:
        while True:
            # ===== CONTINUOUS MONITORING LOOP — polls every second =====
            await asyncio.sleep(1)
            seconds_playing += 1

            # ===== CHECK FOR COMMANDS =====
            cmd = read_command()
            if cmd == "stop":
                logger.info("STOP command received — shutting down")
                bridge.pause(1)
                bridge.pause(2)
                return
            elif cmd == "pause":
                logger.info("PAUSED — both decks stopped")
                bridge.pause(1)
                bridge.pause(2)
                paused = True
                continue
            elif cmd == "resume":
                if paused:
                    logger.info("RESUMED — restarting active deck")
                    bridge.play(active_deck)
                    paused = False
                continue
            elif cmd == "skip":
                logger.info("SKIP command — forcing transition now")
                if next_track_ready:
                    pass  # Fall through to transition logic below
                else:
                    logger.info("  No next track ready — will prepare and transition")
                    next_track_ready = False

            if paused:
                if seconds_playing % 10 == 0:
                    logger.info("  [PAUSED] Waiting for resume command...")
                continue

            # Read REAL state from Mixxx
            state = bridge.read_mixxx_state()
            active_state = state.get(f"deck{active_deck}", {})
            position = active_state.get("playposition", 0)
            duration = active_state.get("duration", 0)
            playing = active_state.get("playing", False)
            current_bpm = active_state.get("bpm", 0)

            # Calculate position in seconds and remaining
            position_sec = position * duration if duration > 0 else 0
            mix_out_sec = current_cue["mix_out_sec"] if current_cue else duration
            remaining_sec = mix_out_sec - position_sec

            # ===== HEALTH CHECK: Is the active deck still playing? =====
            if not playing and seconds_playing > 3:
                logger.warning(f"Deck {active_deck} stopped unexpectedly! Restarting...")
                bridge.play(active_deck)
                await asyncio.sleep(0.5)
                continue

            # ===== LIVE DJ ADJUSTMENTS — every 2 seconds =====
            if seconds_playing % 2 == 0:
                try:
                    result = await live_dj.tick(
                        bridge=bridge,
                        active_deck=active_deck,
                        position_sec=position_sec,
                        remaining_sec=remaining_sec,
                        section_type=None,  # TODO: wire section detection
                        crowd_energy=0.6,   # TODO: wire crowd perception
                    )
                    if result == "bail_early" and not next_track_ready:
                        logger.warning("BAIL EARLY — crowd energy too low, forcing transition")
                        # Force next track preparation by pretending we're close to mix-out
                        remaining_sec = 20
                except Exception as e:
                    logger.debug(f"Live adjustment tick error: {e}")

            # ===== PREPARE NEXT TRACK when 25 seconds from mix-out =====
            if not next_track_ready and remaining_sec < 25 and remaining_sec > 10:
                inactive_deck = 2 if active_deck == 1 else 1

                # Select next track
                try:
                    decisions = await selector.select_next(current_track)
                except Exception as e:
                    logger.error(f"Track selection failed: {e}")
                    decisions = []

                if not decisions:
                    # Fallback: random from playable, excluding recent + loaded
                    loaded_paths = set()
                    state = bridge.read_mixxx_state()
                    for d in [1, 2]:
                        fp = state.get(f"deck{d}", {}).get("file_path", "")
                        if fp:
                            loaded_paths.add(fp)
                    candidates = [
                        t for t in playable
                        if t.id not in recently_played[-20:]
                        and (not t.file_path or t.file_path not in loaded_paths)
                    ]
                    if candidates:
                        next_track = random.choice(candidates)
                    else:
                        continue
                else:
                    next_track = decisions[0].next_track

                # Load and wait for confirmation
                logger.info(f"PREPARING: {next_track.artist} - {next_track.title} on Deck {inactive_deck}")
                bridge.load_track_file(inactive_deck, next_track.file_path)
                loaded = await bridge.wait_for_load(inactive_deck, timeout=5.0)
                if not loaded:
                    logger.error(f"Failed to load on Deck {inactive_deck}")
                    next_track = None
                    continue

                # Compute cue points
                y_next, _ = librosa.load(next_track.file_path, sr=44100, mono=True)
                next_cue = compute_cue_points(y_next, sr=44100)
                next_duration = bridge.get_deck_duration(inactive_deck) or (len(y_next) / 44100)

                # Cue to best section
                cue_norm = next_cue["cue_in_sec"] / next_duration
                bridge.set_position(inactive_deck, cue_norm)

                # Wait for BPM analysis
                await asyncio.sleep(2)
                next_bpm = bridge.get_deck_bpm(inactive_deck) or (next_track.bpm or 120)
                current_bpm_now = bridge.get_deck_bpm(active_deck) or current_bpm
                logger.info(f"  Mixxx BPMs: current={current_bpm_now:.0f}, next={next_bpm:.0f}")

                # BPM diff (accounting for half/double time)
                bpm_diff = abs(current_bpm_now - next_bpm) / max(current_bpm_now, 1)
                bpm_diff_half = abs(current_bpm_now - next_bpm * 2) / max(current_bpm_now, 1)
                bpm_diff_dbl = abs(current_bpm_now - next_bpm / 2) / max(current_bpm_now, 1)
                bpm_diff_pct = min(bpm_diff, bpm_diff_half, bpm_diff_dbl)

                # Sync if BPMs are close enough
                if bpm_diff_pct < 0.08:
                    bridge.keylock(inactive_deck)
                    await asyncio.sleep(0.1)
                    bridge.sync(inactive_deck)
                elif bpm_diff_pct < 0.20:
                    bridge.keylock(inactive_deck)

                # ===== TRANSITION STRATEGY — choose technique =====
                constraints = timeline.get_constraints()
                phase = constraints.get("phase", "open_dancing")
                # Map phase to strategy phases
                if phase in ("cocktail_hour", "dinner"):
                    strat_phase = "background"
                elif phase in ("open_dancing",):
                    wave = constraints.get("wave", "")
                    if "build" in str(wave):
                        strat_phase = "peak"
                    elif "cool" in str(wave):
                        strat_phase = "cooldown"
                    else:
                        strat_phase = "peak"
                else:
                    strat_phase = "warmup"

                # Determine energy direction
                target = energy.get_target(constraints)
                current_nrg = current_track.energy or 0.5
                next_nrg = next_track.energy or 0.5
                if next_nrg > current_nrg + 0.1:
                    nrg_dir = "building"
                elif next_nrg < current_nrg - 0.1:
                    nrg_dir = "dropping"
                else:
                    nrg_dir = "holding"

                # Count tracks since last dramatic
                from brain.transition_strategy import classify_technique
                dramatic_count = 0
                for t in reversed(technique_history):
                    if classify_technique(t) == "dramatic":
                        break
                    dramatic_count += 1

                ctx = TransitionContext(
                    current_bpm=current_bpm_now,
                    next_bpm=next_bpm,
                    bpm_diff_pct=bpm_diff_pct,
                    current_key=active_state.get("key", ""),
                    next_key="",  # TODO: read from next deck state
                    key_compatible=True,  # TODO: check Camelot
                    current_energy=current_nrg,
                    next_energy=next_nrg,
                    energy_direction=nrg_dir,
                    current_genre=current_track.genre or "pop",
                    next_genre=next_track.genre or "pop",
                    genre_same=(current_track.genre or "") == (next_track.genre or ""),
                    phase=strat_phase,
                    current_has_vocals=getattr(current_track, "has_vocals", True),
                    next_has_vocals=getattr(next_track, "has_vocals", True),
                    recent_techniques=technique_history[-5:],
                    tracks_since_last_dramatic=dramatic_count,
                )

                chosen_technique, chosen_duration = strategy.choose_technique(ctx)
                logger.info(f"  TECHNIQUE: {chosen_technique} ({chosen_duration:.1f}s) "
                            f"[genre={ctx.current_genre}→{ctx.next_genre}, energy={nrg_dir}, phase={strat_phase}]")

                next_track_ready = True

            # ===== TRANSITION when close to mix-out (or track ending) =====
            should_transition = (
                next_track_ready
                and (remaining_sec < 8 or position > 0.95)
            )

            if should_transition:
                inactive_deck = 2 if active_deck == 1 else 1
                logger.info(f"TRANSITION [{chosen_technique}]: "
                            f"{current_track.title[:25]} → {next_track.title[:25]}")

                # Execute the chosen DJ technique
                try:
                    await techniques.execute(
                        chosen_technique, bridge,
                        from_deck=active_deck, to_deck=inactive_deck,
                        duration=chosen_duration,
                    )
                except Exception as e:
                    logger.error(f"Technique {chosen_technique} failed: {e}, falling back to hard cut")
                    # Emergency fallback
                    bridge.play(inactive_deck)
                    await asyncio.sleep(0.5)
                    cf = 1.0 if inactive_deck == 2 else -1.0
                    bridge.set_crossfader(cf)
                    bridge.pause(active_deck)

                technique_history.append(chosen_technique)
                if len(technique_history) > 20:
                    technique_history.pop(0)

                # Verify transition succeeded
                if not bridge.is_deck_playing(inactive_deck):
                    logger.warning("Incoming deck not playing — retrying")
                    await bridge.wait_for_play(inactive_deck, timeout=3.0)

                # Fix crossfader if needed
                actual_cf = bridge.get_real_crossfader()
                expected_cf = 1.0 if inactive_deck == 2 else -1.0
                if abs(actual_cf - expected_cf) > 0.3:
                    bridge.set_crossfader(expected_cf)

                # Update state
                recently_played.append(next_track.id)
                if len(recently_played) > 50:
                    recently_played.pop(0)
                selector.record_played(next_track.id or 0, genre=next_track.genre or "")
                energy.record_transition(next_track.energy or 0.5)

                active_deck = inactive_deck
                current_track = next_track
                current_cue = next_cue
                next_track_ready = False
                next_track = None
                seconds_playing = 0

                actual_bpm = bridge.get_deck_bpm(active_deck)
                tempo_flow.record_bpm(actual_bpm)
                logger.info(f"NOW PLAYING: {current_track.artist} - {current_track.title} "
                            f"(BPM: {actual_bpm:.0f}, technique_history: {technique_history[-3:]})")

                # Reset live DJ adjustments for new track
                live_dj.reset()

            # ===== LOG status every 15 seconds =====
            if seconds_playing % 15 == 0 and seconds_playing > 0:
                logger.info(
                    f"  [{current_track.title[:20]}] pos={position_sec:.0f}s "
                    f"rem={remaining_sec:.0f}s bpm={current_bpm:.0f} "
                    f"next_ready={next_track_ready} "
                    f"last_technique={technique_history[-1] if technique_history else 'none'}"
                )

    except KeyboardInterrupt:
        logger.info("CrowdSync DJ stopped")
        bridge.pause(1)
        bridge.pause(2)


if __name__ == "__main__":
    asyncio.run(main())
