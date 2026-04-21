"""FastAPI server: HTTP + WebSocket + FastRTC for the CrowdSync AI DJ.

Endpoints:
- REST: library search, presets, controls, system state
- WebSocket: real-time state push to UI (deck info, crowd energy, set timeline)
- FastRTC: camera + crowd mic streaming from browser
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from analyzer.db import TrackDB
from brain.energy_curve import EnergyCurveManager
from brain.event_timeline import EventTimeline
from brain.generation_rotation import EraRotation
from brain.request_queue import RequestQueue
from brain.rescue_tracks import RescueTrackSystem
from brain.safety_filter import SafetyFilter
from brain.track_selector import TrackSelector
from engine.mixer import DJMixer
from engine.transition import TransitionEngine, TransitionConfig
from perception.fusion import PerceptionFusion
from perception.gemini_live import GeminiLiveSession, GeminiLiveFallback
from perception.fastrtc_handler import CrowdPerceptionHandler
from engine.spatial_osc import SpatOSC
from engine.spatial_controller import SpatialController

load_dotenv()
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(name)s | %(levelname)s | %(message)s")


# --- Global State ---
class AppState:
    """Application state container."""
    db: TrackDB
    mixer: DJMixer
    transition_engine: TransitionEngine
    energy_manager: EnergyCurveManager
    timeline: EventTimeline
    safety: SafetyFilter
    era_rotation: EraRotation
    request_queue: RequestQueue
    rescue: RescueTrackSystem
    track_selector: TrackSelector
    perception: CrowdPerceptionHandler
    fusion: PerceptionFusion
    gemini: GeminiLiveSession | GeminiLiveFallback
    spatial_osc: Optional[SpatOSC] = None
    spatial: Optional[SpatialController] = None
    ws_clients: list[WebSocket] = []


state = AppState()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown."""
    # Initialize database
    state.db = TrackDB()
    await state.db.init()
    logger.info("Database initialized")

    # Initialize mixer
    state.mixer = DJMixer(sr=44100, buffer_size=512)
    state.transition_engine = TransitionEngine(state.mixer)

    # Initialize wedding brain
    state.timeline = EventTimeline()
    state.timeline.load_template()

    state.safety = SafetyFilter()
    state.safety.load_config()

    state.era_rotation = EraRotation()
    state.era_rotation.load_config()

    state.energy_manager = EnergyCurveManager()

    state.rescue = RescueTrackSystem(state.db)
    await state.rescue.init()

    state.request_queue = RequestQueue(state.safety)

    state.track_selector = TrackSelector(
        db=state.db,
        energy_manager=state.energy_manager,
        timeline=state.timeline,
        safety=state.safety,
        era_rotation=state.era_rotation,
        request_queue=state.request_queue,
        rescue=state.rescue,
    )

    logger.info(
        f"Wedding brain initialized: {len(state.timeline.phases)} phases, "
        f"{state.rescue.available_count} rescue tracks"
    )

    # Initialize perception
    state.fusion = PerceptionFusion()

    gemini_key = os.getenv("GEMINI_API_KEY")
    if gemini_key:
        state.gemini = GeminiLiveSession(
            api_key=gemini_key,
            on_update=lambda data: _handle_gemini_update(data),
        )
        logger.info("Gemini Live API enabled")
    else:
        state.gemini = GeminiLiveFallback()
        logger.info("Gemini Live API disabled (no API key)")

    state.perception = CrowdPerceptionHandler(
        gemini=state.gemini,
        fusion=state.fusion,
    )

    # Initialize spatial audio (graceful — works even without Spat Revolution)
    state.spatial_osc = SpatOSC(
        host=os.getenv("SPAT_OSC_HOST", "127.0.0.1"),
        port=int(os.getenv("SPAT_OSC_PORT", "9000")),
    )
    state.spatial = SpatialController(state.spatial_osc)
    state.spatial.start()
    logger.info("Spatial audio controller started")

    state.ws_clients = []

    # Start WebSocket state broadcast loop
    broadcast_task = asyncio.create_task(_broadcast_loop())

    logger.info("CrowdSync Wedding DJ server started")

    yield

    # Shutdown
    broadcast_task.cancel()
    if state.spatial:
        state.spatial.stop()
    state.mixer.stop()
    await state.gemini.stop()
    logger.info("CrowdSync server stopped")


app = FastAPI(title="CrowdSync AI DJ", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- REST Endpoints ---

@app.get("/api/state")
async def get_state():
    """Get full system state including timeline."""
    constraints = state.timeline.get_constraints()
    return {
        "mixer": state.mixer.get_state(),
        "perception": state.perception.get_state(),
        "energy": state.energy_manager.get_target(constraints),
        "timeline": state.timeline.get_state(),
        "era_rotation": state.era_rotation.get_state(),
        "requests_pending": state.request_queue.get_pending_count(),
        "rescue_available": state.rescue.available_count,
        "is_transitioning": state.transition_engine.is_transitioning,
    }


# --- Event / Timeline Endpoints ---

@app.get("/api/event/timeline")
async def get_timeline():
    """Get full event timeline with current phase highlighted."""
    return state.timeline.get_state()


@app.post("/api/event/start")
async def start_event():
    """Start the event timeline from the first phase."""
    phase = state.timeline.start()
    state.mixer.set_phase_volume(phase.volume_db)
    if state.spatial:
        state.spatial.set_preset(phase.name)
    return {"status": "started", "phase": phase.name}


@app.post("/api/event/phase/{name}")
async def advance_to_phase(name: str):
    """Jump to a specific event phase."""
    phase = state.timeline.jump_to(name)
    if not phase:
        return {"error": f"Phase not found: {name}"}
    state.mixer.set_phase_volume(phase.volume_db)
    if state.spatial:
        state.spatial.set_preset(phase.name)
    return {"phase": phase.name, "volume_db": phase.volume_db}


@app.post("/api/event/advance")
async def advance_phase():
    """Advance to the next event phase."""
    phase = state.timeline.advance()
    if not phase:
        return {"status": "event_complete"}
    state.mixer.set_phase_volume(phase.volume_db)
    if state.spatial:
        state.spatial.set_preset(phase.name)
    return {"phase": phase.name, "volume_db": phase.volume_db}


@app.post("/api/special-moment")
async def set_special_song(phase_name: str, track_id: int):
    """Assign a song to a special moment (first dance, parent dances, last dance)."""
    track = await state.db.get_track(track_id)
    if not track:
        return {"error": "Track not found"}
    state.timeline.set_special_song(phase_name, track_id, f"{track.artist} - {track.title}")
    return {"phase": phase_name, "song": f"{track.artist} - {track.title}"}


# --- Must-Play / Do-Not-Play ---

@app.post("/api/must-play/{track_id}")
async def add_must_play(track_id: int):
    """Add a track to the must-play list."""
    track = await state.db.get_track(track_id)
    if not track:
        return {"error": "Track not found"}
    state.track_selector.set_must_play(
        state.track_selector._must_play_ids + [track_id]
    )
    return {"must_play_added": f"{track.artist} - {track.title}"}


@app.post("/api/do-not-play/{track_id}")
async def add_dnp(track_id: int):
    """Add a track to the do-not-play list."""
    track = await state.db.get_track(track_id)
    if not track:
        return {"error": "Track not found"}
    state.safety.add_dnp(track_id=track_id, title=track.title)
    return {"dnp_added": f"{track.artist} - {track.title}"}


# --- Song Requests ---

@app.post("/api/request")
async def submit_request(title: str, artist: str = "", requester: str = "Guest"):
    """Submit a song request from a guest."""
    phase = state.timeline.current_phase
    req = state.request_queue.submit(
        title=title,
        artist=artist,
        requester=requester,
        current_phase=phase.name if phase else "",
    )
    return {
        "id": req.id,
        "status": req.status,
        "rejection_reason": req.rejection_reason,
    }


@app.get("/api/requests")
async def get_requests():
    """View all song requests with their status."""
    return {"requests": state.request_queue.get_all()}


# --- MC / Announcements ---

@app.post("/api/mc/announce")
async def mc_announce():
    """Pause music for an MC announcement."""
    state.mixer.set_phase_volume(0)
    return {"status": "music_paused_for_announcement"}


@app.post("/api/mc/resume")
async def mc_resume():
    """Resume music after an MC announcement."""
    phase = state.timeline.current_phase
    if phase:
        state.mixer.set_phase_volume(phase.volume_db)
    else:
        state.mixer.set_phase_volume(85)
    return {"status": "music_resumed"}


# --- Energy Nudge ---

@app.post("/api/nudge/{direction}")
async def nudge_energy(direction: str):
    """Nudge energy up or down."""
    if direction == "up":
        state.energy_manager.nudge_energy(1.0)
    elif direction == "down":
        state.energy_manager.nudge_energy(-1.0)
    constraints = state.timeline.get_constraints()
    return {"target": state.energy_manager.get_target(constraints)}


@app.post("/api/skip")
async def skip_track():
    """Skip to next track immediately."""
    # Cancel any in-progress transition
    state.transition_engine.cancel()
    # Force a track selection
    return {"status": "skip_requested"}


@app.post("/api/mixer/start")
async def start_mixer():
    """Start audio output."""
    state.mixer.start()
    return {"status": "started"}


@app.post("/api/mixer/stop")
async def stop_mixer():
    """Stop audio output."""
    state.mixer.stop()
    return {"status": "stopped"}


@app.post("/api/mixer/pause")
async def pause_mixer():
    """Pause/unpause everything — stops auto-DJ loop from interfering."""
    if not getattr(state, '_paused', False):
        # PAUSE: pause both decks and set global flag
        state._paused = True
        state.mixer.deck_a.pause()
        state.mixer.deck_b.pause()
        # Cancel auto-DJ so it doesn't restart things
        if hasattr(state, '_autodj_task') and state._autodj_task and not state._autodj_task.done():
            state._autodj_task.cancel()
            state._autodj_task = None
        return {"status": "paused"}
    else:
        # UNPAUSE: resume active deck
        state._paused = False
        active = state.mixer.get_active_deck()
        active.play()
        return {"status": "resumed"}


@app.get("/api/search")
async def search_tracks(q: str, limit: int = 20):
    """Search tracks across all sources."""
    results = await state.db.search(query=q, limit=limit)
    return {
        "results": [
            {
                "id": t.id,
                "title": t.title,
                "artist": t.artist,
                "source": t.source,
                "bpm": t.bpm,
                "key": t.key,
                "energy": t.energy,
                "duration_sec": t.duration_sec,
            }
            for t in results
        ]
    }


@app.get("/api/library")
async def get_library(limit: int = 50):
    """Get all analyzed tracks in the library."""
    results = await state.db.search(limit=limit)
    return {
        "tracks": [
            {
                "id": t.id,
                "title": t.title,
                "artist": t.artist,
                "source": t.source,
                "bpm": t.bpm,
                "key": t.key,
                "energy": t.energy,
                "loudness_lufs": t.loudness_lufs,
                "duration_sec": t.duration_sec,
                "file_path": t.file_path,
            }
            for t in results
        ],
        "total": len(results),
    }


@app.post("/api/play/{track_id}")
async def play_track(track_id: int):
    """Load a track into the active deck and start playing."""
    import librosa
    from engine.normalize import compute_gain_db

    track = await state.db.get_track(track_id)
    if not track:
        return {"error": "Track not found"}, 404

    if not track.file_path:
        return {"error": "Track has no local file"}, 400

    # Load audio
    y, sr = librosa.load(track.file_path, sr=44100, mono=True)

    # Compute gain normalization
    gain_db = compute_gain_db(track.loudness_lufs or -14.0) if track.loudness_lufs else 0.0

    # Load into active deck
    deck = state.mixer.get_active_deck()
    deck.load(
        audio=y,
        gain_db=gain_db,
        track_id=track.id,
        title=track.title,
        artist=track.artist,
        bpm=track.bpm or 120.0,
        key=track.key or "",
    )

    # Start mixer if not running
    if not state.mixer._running:
        state.mixer.start()

    # Start playing
    deck.play()

    return {
        "status": "playing",
        "deck": deck.name,
        "track": {"title": track.title, "artist": track.artist, "bpm": track.bpm},
    }


@app.post("/api/autodj/start")
async def start_autodj():
    """Start the autonomous DJ loop."""
    if hasattr(state, '_autodj_task') and state._autodj_task and not state._autodj_task.done():
        return {"status": "already_running"}

    state._autodj_task = asyncio.create_task(_autodj_loop())
    return {"status": "started"}


@app.post("/api/autodj/stop")
async def stop_autodj():
    """Stop the autonomous DJ loop."""
    if hasattr(state, '_autodj_task') and state._autodj_task:
        state._autodj_task.cancel()
        state._autodj_task = None
    return {"status": "stopped"}


async def _autodj_loop():
    """Phase-aware autonomous wedding DJ loop."""
    logger.info("Wedding Auto-DJ loop started")

    if not state.mixer._running:
        state.mixer.start()

    # Start the event timeline if not already started
    if not state.timeline._started:
        state.timeline.start()

    # Load first track
    tracks = await state.db.search(limit=20)
    if not tracks:
        logger.error("No tracks in library — cannot start auto-DJ")
        return

    await _load_and_play(tracks[0], "A")
    state.mixer.crossfader = 0.0

    try:
        while True:
            # Check for phase auto-advance
            if state.timeline.should_auto_advance():
                new_phase = state.timeline.advance()
                if new_phase:
                    logger.info(f"Auto-advancing to phase: {new_phase.name}")
                    state.mixer.set_phase_volume(new_phase.volume_db)
                    if state.spatial:
                        state.spatial.set_preset(new_phase.name)

                    # If music_off phase (toasts), pause playback
                    if new_phase.is_music_off:
                        state.mixer.set_phase_volume(0)
                        while not state.timeline.should_auto_advance():
                            await asyncio.sleep(1.0)
                        continue

                    # If special moment, handle separately
                    if new_phase.is_special_moment and new_phase.designated_track_id:
                        track = await state.db.get_track(new_phase.designated_track_id)
                        if track:
                            # Clean stop current, play FULL designated song
                            inactive = state.mixer.get_inactive_deck()
                            await _load_and_play(track, inactive.name, full_track=True)
                            config = TransitionConfig(technique="clean_stop", duration_bars=0, bpm=120)
                            await state.transition_engine.execute(config)
                            # Wait for song to finish
                            while state.mixer.get_active_deck().state.value == "playing":
                                await asyncio.sleep(1.0)
                        continue
                else:
                    logger.info("Event timeline complete")
                    break

            active_deck = state.mixer.get_active_deck()

            # Monitor playback: wait for mix-out OR crowd bailout
            # A real DJ pulls a track early if the crowd isn't vibing
            energy_at_start = state.fusion.get_state().energy
            seconds_played = 0
            bail_early = False

            while active_deck.remaining_sec > 12 and active_deck.state.value == "playing":
                await asyncio.sleep(1.0)
                seconds_played += 1

                # Update crowd state
                crowd = state.fusion.get_state()
                crowd_energy_norm = crowd.energy / 100.0
                state.energy_manager.update_crowd(
                    crowd_energy=crowd_energy_norm,
                    crowd_mood=crowd.mood,
                )

                # Feed crowd energy to spatial controller for breathing effects
                if state.spatial:
                    state.spatial.update_crowd_energy(crowd_energy_norm)

                # Update era rotation with Gemini age detection
                if crowd.crowd_age_confidence > 0.3:
                    state.era_rotation.update_crowd_age(
                        crowd.crowd_age_estimate, crowd.crowd_age_confidence
                    )

                # CROWD-REACTIVE BAILOUT: If energy drops significantly while
                # this track is playing, the crowd isn't feeling it — move on.
                # Only check after the track has had 20 seconds to land.
                if seconds_played >= 20:
                    current_energy = crowd.energy
                    energy_drop = energy_at_start - current_energy

                    if energy_drop > 12:
                        # Energy dropped >12 points — crowd lost interest
                        logger.info(
                            f"Crowd bailout: energy dropped {energy_drop:.0f} points "
                            f"({energy_at_start:.0f} → {current_energy:.0f}) — switching tracks"
                        )
                        bail_early = True
                        break

                    # Also bail if Gemini says mood is "bored" or "leaving"
                    if crowd.mood in ("bored", "leaving"):
                        logger.info(f"Crowd bailout: Gemini reports mood='{crowd.mood}' — switching tracks")
                        bail_early = True
                        break

            if active_deck.state.value != "playing":
                await asyncio.sleep(0.5)
                if state.mixer.get_active_deck().state.value != "playing":
                    tracks = await state.db.search(limit=20)
                    if tracks:
                        await _load_and_play(tracks[0], state.mixer.active_deck)
                continue

            # Phase-aware track selection
            try:
                decisions = await state.track_selector.select_next(
                    active_deck_to_record(active_deck)
                )
            except Exception as e:
                logger.error(f"Track selection FAILED: {e}")
                import traceback
                traceback.print_exc()
                # Fallback: just pick any track from the DB
                tracks = await state.db.search(limit=20)
                if tracks:
                    from brain.rules_engine import TransitionDecision
                    decisions = [TransitionDecision(
                        next_track=tracks[0],
                        score=0.5,
                        technique="blend",
                        transition_bars=8,
                        cue_point_sec=0,
                        tempo_adjust=0,
                        key_compatible=True,
                        reasons=["Fallback — selector error"],
                    )]
                else:
                    decisions = []

            if not decisions:
                logger.warning("No suitable next track found")
                await asyncio.sleep(5)
                continue

            best = decisions[0]
            next_track = best.next_track
            inactive = state.mixer.get_inactive_deck()

            # Load the incoming track — it starts playing immediately but the
            # crossfader is still on the outgoing deck, so it's inaudible.
            # The transition's bleed-in phase will make it gradually audible.
            await _load_and_play(next_track, inactive.name)

            # Use "blend" as the default technique — it has proper overlap.
            # Only use specialized techniques when they're specifically appropriate.
            technique = best.technique
            if technique not in ("clean_stop", "crash_in"):
                technique = "blend"  # Default to blend for proper mixing

            config = TransitionConfig(
                technique=technique,
                duration_bars=max(best.transition_bars, 8),  # At least 8 bars for a real blend
                bpm=active_deck.bpm,
            )
            logger.info(
                f"Wedding DJ: {next_track.artist} - {next_track.title} "
                f"({best.technique}, {best.transition_bars} bars, "
                f"phase={state.timeline.current_phase.name if state.timeline.current_phase else '?'})"
            )

            # Spatial choreography: animate the transition in 3D space
            if state.spatial:
                active = state.mixer.active_deck
                target = inactive.name
                state.spatial.crossfade_spatial(active, target, config.duration_sec)

            await state.transition_engine.execute(config)

            # Update spatial controller with new active deck
            if state.spatial:
                state.spatial.set_active_deck(inactive.name)

            # Record play with era tracking
            state.track_selector.record_played(
                next_track.id or 0,
                genre=next_track.genre or "",
            )
            state.energy_manager.record_transition(next_track.energy or 0.5)

    except asyncio.CancelledError:
        logger.info("Wedding Auto-DJ loop stopped")


async def _load_and_play(track, deck_name: str, full_track: bool = False):
    """Load a track with dynamic cue points based on the track's energy structure.

    The system analyzes WHERE the energy peaks in each track and cues directly
    to the best part. A track with a 20-second intro gets cued at 20s.
    A track that bangs from the start gets cued at 0s. A track with a 50-second
    build gets cued at 50s. It's all based on the actual audio, not a fixed offset.

    The mix-out point is also dynamic — set where the track's energy naturally
    drops off. Some tracks get 45 seconds of play, others get 2 minutes.

    During playback, the auto-DJ loop monitors crowd energy and can bail
    early if the crowd isn't feeling it (see _autodj_loop).

    Args:
        full_track: True for special moments (first dance) — play the whole song.
    """
    import librosa
    from engine.normalize import compute_gain_db
    from analyzer.cue_points import compute_cue_points

    if not track.file_path:
        return

    try:
        y, _ = librosa.load(track.file_path, sr=44100, mono=True)
    except Exception as e:
        logger.error(f"Failed to load track: {e}")
        return

    gain_db = compute_gain_db(track.loudness_lufs or -14.0) if track.loudness_lufs else 0.0

    if full_track:
        cue_in, mix_out = 0.0, 0.0
    else:
        result = compute_cue_points(y, sr=44100)
        cue_in = result["cue_in_sec"]
        mix_out = result["mix_out_sec"]

    deck = state.mixer.get_deck(deck_name)
    deck.load(
        audio=y,
        gain_db=gain_db,
        track_id=track.id,
        title=track.title,
        artist=track.artist,
        bpm=track.bpm or 120.0,
        key=track.key or "",
        cue_in_sec=cue_in,
        mix_out_sec=mix_out,
    )

    # Load stems if available — enables stem-based transitions
    stems_dir = _find_stems_dir(track)
    if stems_dir:
        try:
            from pathlib import Path as P
            sd = P(stems_dir)
            for stem in ["vocals", "drums", "bass", "other"]:
                sp = sd / f"{stem}.wav"
                if sp.exists():
                    sa, _ = librosa.load(str(sp), sr=44100, mono=True)
                    setattr(deck, f"stem_{stem}", sa.astype(np.float32))
            deck.has_stems = True
            logger.info(f"  Stems loaded for {track.title[:40]}")
        except Exception as e:
            logger.debug(f"  Stems not loaded: {e}")

    deck.play()


def _find_stems_dir(track) -> str | None:
    """Find stems directory for a track."""
    from pathlib import Path as P
    if hasattr(track, "stems_dir") and track.stems_dir and P(track.stems_dir).exists():
        return track.stems_dir
    if track.file_path:
        sd = P.home() / "Music" / "DJ" / "stems" / "htdemucs" / P(track.file_path).stem
        if sd.exists():
            return str(sd)
    return None


def active_deck_to_record(deck):
    """Convert active deck state to a TrackRecord for the selector."""
    from analyzer.db import TrackRecord
    return TrackRecord(
        id=deck.track_id,
        title=deck.title,
        artist=deck.artist,
        bpm=deck.bpm,
        key=deck.key,
        energy=0.5,  # Approximate
    )


@app.get("/api/spatial/state")
async def get_spatial_state():
    """Get current spatial audio state."""
    if not state.spatial:
        return {"enabled": False}
    return {"enabled": True, **state.spatial.get_state()}


@app.post("/api/spatial/preset/{name}")
async def set_spatial_preset(name: str, transition_sec: float = 3.0):
    """Manually set a spatial preset."""
    if not state.spatial:
        return {"error": "Spatial not enabled"}
    state.spatial.set_preset(name, transition_sec)
    return {"preset": name, "transition_sec": transition_sec}


@app.post("/api/spatial/drop")
async def trigger_drop_explosion():
    """Trigger a drop explosion spatial effect."""
    if not state.spatial:
        return {"error": "Spatial not enabled"}
    state.spatial.drop_explosion()
    return {"status": "drop_explosion_triggered"}


@app.post("/api/spatial/breakdown")
async def trigger_breakdown():
    """Trigger a breakdown collapse spatial effect."""
    if not state.spatial:
        return {"error": "Spatial not enabled"}
    state.spatial.breakdown_collapse()
    return {"status": "breakdown_collapse_triggered"}


@app.get("/api/audio/devices")
async def get_audio_devices():
    """List audio devices."""
    from engine.audio_router import check_audio_setup
    return check_audio_setup()


# --- WebSocket ---

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    """Real-time state updates for the UI."""
    await ws.accept()
    state.ws_clients.append(ws)
    logger.info(f"WebSocket client connected ({len(state.ws_clients)} total)")

    try:
        while True:
            # Receive messages from UI (control commands)
            data = await ws.receive_text()
            try:
                msg = json.loads(data)
                await _handle_ws_message(msg)
            except json.JSONDecodeError:
                pass
    except WebSocketDisconnect:
        state.ws_clients.remove(ws)
        logger.info(f"WebSocket client disconnected ({len(state.ws_clients)} total)")


async def _handle_ws_message(msg: dict) -> None:
    """Handle a WebSocket message from the UI."""
    action = msg.get("action")

    if action == "set_preset":
        state.energy_manager.set_preset(msg.get("preset", "warm_up"))
    elif action == "nudge_up":
        state.energy_manager.nudge_energy(1.0)
    elif action == "nudge_down":
        state.energy_manager.nudge_energy(-1.0)
    elif action == "skip":
        state.transition_engine.cancel()
    elif action == "crossfader":
        state.mixer.crossfader = float(msg.get("value", 0.5))
    elif action == "volume":
        deck = msg.get("deck", "A")
        vol = float(msg.get("value", 1.0))
        state.mixer.get_deck(deck).volume = vol
    elif action == "spatial_preset":
        if state.spatial:
            state.spatial.set_preset(msg.get("preset", "open_dancing"))
    elif action == "spatial_drop":
        if state.spatial:
            state.spatial.drop_explosion()
    elif action == "spatial_breakdown":
        if state.spatial:
            state.spatial.breakdown_collapse()


async def _broadcast_loop():
    """Broadcast state to all WebSocket clients at ~10Hz."""
    while True:
        if state.ws_clients:
            constraints = state.timeline.get_constraints()
            payload = json.dumps({
                "type": "state",
                "mixer": state.mixer.get_state(),
                "perception": state.perception.get_state(),
                "energy": state.energy_manager.get_target(constraints),
                "timeline": state.timeline.get_state(),
                "is_transitioning": state.transition_engine.is_transitioning,
                "spatial": state.spatial.get_state() if state.spatial else None,
            })

            disconnected = []
            for ws in state.ws_clients:
                try:
                    await ws.send_text(payload)
                except Exception:
                    disconnected.append(ws)

            for ws in disconnected:
                state.ws_clients.remove(ws)

        await asyncio.sleep(0.1)  # 10 Hz


def _handle_gemini_update(data: dict) -> None:
    """Handle Gemini Live API update — wire into energy manager + era rotation."""
    state.energy_manager.update_crowd(
        crowd_energy=state.fusion.state.energy / 100.0,
        crowd_mood=data.get("mood", "neutral"),
        gemini_energy=data.get("energy"),
        gemini_genre=data.get("genre_suggestion"),
    )

    # Update era rotation with crowd age from Gemini vision
    age = data.get("age_estimate")
    confidence = data.get("age_confidence", 0.0)
    if age and confidence > 0.3:
        state.era_rotation.update_crowd_age(age, confidence)

    # Update fusion with floor count
    floor_count = data.get("floor_count_estimate")
    if floor_count is not None:
        state.fusion.state.floor_count = floor_count


# --- Entry Point ---

def main():
    import uvicorn
    uvicorn.run(
        "api.server:app",
        host=os.getenv("API_HOST", "0.0.0.0"),
        port=int(os.getenv("API_PORT", "8000")),
        reload=False,  # Don't reload — it kills the audio stream
        log_level="info",
    )


if __name__ == "__main__":
    main()
