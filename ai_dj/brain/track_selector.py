"""Phase-aware track selector for wedding/event DJ sets.

Orchestrates search across the library, feeds candidates through the
wedding rules engine, and handles special moments, requests, and rescue tracks.

Key behaviors per phase:
- background phases (cocktail, dinner): low-energy, genre-filtered
- special_moment (first dance, parent dances): play designated song, no AI mixing
- open_dancing: full wedding brain — era rotation, genre cycling, wave energy, requests, rescue
- music_off (toasts): return nothing
"""

from __future__ import annotations

import logging
from typing import Optional

from analyzer.db import TrackDB, TrackRecord
from brain.energy_curve import EnergyCurveManager
from brain.event_timeline import EventTimeline
from brain.generation_rotation import EraRotation
from brain.request_queue import RequestQueue
from brain.rescue_tracks import RescueTrackSystem
from brain.rules_engine import TransitionDecision, select_next_track
from brain.safety_filter import SafetyFilter

logger = logging.getLogger(__name__)


class TrackSelector:
    """Phase-aware track selection for wedding/event DJ sets."""

    def __init__(
        self,
        db: TrackDB,
        energy_manager: EnergyCurveManager,
        timeline: EventTimeline,
        safety: SafetyFilter,
        era_rotation: EraRotation,
        request_queue: RequestQueue,
        rescue: RescueTrackSystem,
    ):
        self.db = db
        self.energy = energy_manager
        self.timeline = timeline
        self.safety = safety
        self.era = era_rotation
        self.requests = request_queue
        self.rescue = rescue
        self._recently_played: list[int] = []
        self._must_play_ids: list[int] = []
        self._max_history = 50

    def set_must_play(self, track_ids: list[int]) -> None:
        """Set the must-play list."""
        self._must_play_ids = list(track_ids)

    async def select_next(
        self,
        current_track: TrackRecord,
        override_query: Optional[str] = None,
    ) -> list[TransitionDecision]:
        """Select the next track based on current phase and context.

        Handles all phase types: background, special moments, open dancing, music off.
        """
        # Always exclude the currently playing track
        if current_track.id and current_track.id not in self._recently_played:
            self._recently_played.append(current_track.id)

        constraints = self.timeline.get_constraints()
        phase = constraints.get("phase", "open_dancing")

        # --- MUSIC OFF (toasts) ---
        if constraints.get("is_music_off"):
            logger.info(f"Phase '{phase}': music off")
            return []

        # --- SPECIAL MOMENT (first dance, parent dances, last dance) ---
        if constraints.get("is_special_moment"):
            return await self._handle_special_moment(constraints)

        # --- BACKGROUND (cocktail, dinner) ---
        if constraints.get("is_background"):
            return await self._handle_background(current_track, constraints, override_query)

        # --- OPEN DANCING (the main event) ---
        return await self._handle_open_dancing(current_track, constraints, override_query)

    async def _handle_special_moment(self, constraints: dict) -> list[TransitionDecision]:
        """Handle special moment phases — play the designated song cleanly."""
        phase = self.timeline.current_phase
        if not phase or not phase.designated_track_id:
            logger.warning(f"Special moment '{constraints['phase']}' has no designated song")
            return []

        track = await self.db.get_track(phase.designated_track_id)
        if not track:
            logger.error(f"Designated track {phase.designated_track_id} not found")
            return []

        logger.info(f"Special moment: {track.artist} - {track.title}")
        return [TransitionDecision(
            next_track=track,
            score=1.0,
            technique="clean_stop",
            transition_bars=0,
            cue_point_sec=0.0,
            tempo_adjust=0.0,
            key_compatible=True,
            reasons=["Special moment — designated song"],
        )]

    async def _handle_background(
        self,
        current_track: TrackRecord,
        constraints: dict,
        override_query: Optional[str],
    ) -> list[TransitionDecision]:
        """Handle background phases (cocktail, dinner) — low energy, genre-filtered."""
        target = self.energy.get_target(constraints)

        candidates = await self.db.search(
            query=override_query,
            bpm_range=constraints.get("bpm_range"),
            energy_range=target.get("energy_range"),
            genre=constraints.get("genres", [None])[0] if constraints.get("genres") else None,
            exclude_ids=self._recently_played,
            limit=30,
        )

        if not candidates:
            # Widen search
            candidates = await self.db.search(
                exclude_ids=self._recently_played,
                limit=30,
            )

        if not candidates:
            return []

        decisions = select_next_track(
            current_track=current_track,
            candidates=candidates,
            target=target,
            safety=self.safety,
            era_rotation=self.era,
            recently_played_ids=self._recently_played,
            max_results=3,
        )
        return decisions

    async def _handle_open_dancing(
        self,
        current_track: TrackRecord,
        constraints: dict,
        override_query: Optional[str],
    ) -> list[TransitionDecision]:
        """Handle open dancing — full wedding DJ brain."""
        target = self.energy.get_target(constraints)

        logger.info(
            f"Selecting | wave={constraints.get('wave')} "
            f"energy={target['target_energy']:.2f} "
            f"bpm={target['bpm_range']} "
            f"crowd={target['crowd_energy']:.2f} "
            f"mood={target['crowd_mood']}"
        )

        # --- CHECK RESCUE MODE ---
        self.rescue.record_energy(target["crowd_energy"] * 100)
        if self.rescue.should_rescue():
            rescue_track = await self.rescue.get_rescue_track()
            if rescue_track:
                return [TransitionDecision(
                    next_track=rescue_track,
                    score=1.0,
                    technique="crash_in",
                    transition_bars=0,
                    cue_point_sec=0.0,
                    tempo_adjust=0.0,
                    key_compatible=True,
                    reasons=["RESCUE: Floor dying — deploying crowd-pleaser"],
                )]

        # --- CHECK SONG REQUESTS ---
        request = self.requests.get_next(
            current_phase=constraints.get("phase", ""),
            current_energy=target["target_energy"],
            current_genres=target.get("genres", []),
        )
        if request and request.track_id:
            req_track = await self.db.get_track(request.track_id)
            if req_track:
                self.requests.mark_played(request.id)
                logger.info(f"Playing request: {req_track.artist} - {req_track.title}")
                return [TransitionDecision(
                    next_track=req_track,
                    score=0.9,
                    technique="bass_swap",
                    transition_bars=16,
                    cue_point_sec=0.0,
                    tempo_adjust=0.0,
                    key_compatible=True,
                    reasons=[f"Guest request from {request.requester}"],
                )]

        # --- CHECK MUST-PLAYS ---
        unplayed_musts = [mid for mid in self._must_play_ids if mid not in self._recently_played]

        # --- SEARCH LIBRARY ---
        candidates = await self.db.search(
            query=override_query,
            bpm_range=target.get("bpm_range"),
            energy_range=target.get("energy_range"),
            exclude_ids=self._recently_played,
            limit=50,
        )

        # Widen if needed
        if len(candidates) < 10:
            wider_bpm = (
                target["bpm_range"][0] - 15,
                target["bpm_range"][1] + 15,
            )
            more = await self.db.search(
                bpm_range=wider_bpm,
                exclude_ids=self._recently_played + [c.id for c in candidates if c.id],
                limit=30,
            )
            candidates.extend(more)

        if not candidates:
            logger.warning("No candidates found")
            return []

        # --- SCORE THROUGH WEDDING RULES ENGINE ---
        decisions = select_next_track(
            current_track=current_track,
            candidates=candidates,
            target=target,
            safety=self.safety,
            era_rotation=self.era,
            recently_played_ids=self._recently_played,
            must_play_ids=unplayed_musts,
            max_results=5,
        )

        if decisions:
            top = decisions[0]
            logger.info(
                f"Top pick: {top.next_track.artist} - {top.next_track.title} "
                f"(score={top.score}, technique={top.technique}, "
                f"reasons={top.reasons})"
            )

        return decisions

    def record_played(self, track_id: int, genre: str = "", year: int | None = None) -> None:
        """Record that a track was played — updates all tracking systems."""
        self._recently_played.append(track_id)
        if len(self._recently_played) > self._max_history:
            self._recently_played.pop(0)

        # Update era rotation tracking
        self.era.record_played(year, genre)

        # Exit rescue mode if we were rescuing
        if self.rescue.is_rescuing:
            self.rescue.exit_rescue_mode()

    def clear_history(self) -> None:
        """Clear for new event."""
        self._recently_played.clear()
        self._must_play_ids.clear()
