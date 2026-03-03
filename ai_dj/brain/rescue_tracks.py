"""Rescue track system: emergency floor-fillers for when the dance floor dies.

Pre-tagged crowd-pleasers that are guaranteed to get people moving.
No cheesy songs — these are universally cool bangers.

Triggers when crowd energy drops >15 points across 2 consecutive songs.
"""

from __future__ import annotations

import logging
import time
from typing import Optional

from analyzer.db import TrackDB, TrackRecord

logger = logging.getLogger(__name__)

# Default rescue track titles — the AI will match these against the library
RESCUE_TRACKS = [
    # Modern bangers
    {"title": "Uptown Funk", "artist": "Bruno Mars"},
    {"title": "Levitating", "artist": "Dua Lipa"},
    {"title": "Blinding Lights", "artist": "The Weeknd"},
    {"title": "Don't Start Now", "artist": "Dua Lipa"},
    {"title": "Savage", "artist": "Megan Thee Stallion"},
    {"title": "good 4 u", "artist": "Olivia Rodrigo"},
    {"title": "As It Was", "artist": "Harry Styles"},
    {"title": "Kiss Me More", "artist": "Doja Cat"},
    {"title": "Watermelon Sugar", "artist": "Harry Styles"},
    {"title": "Industry Baby", "artist": "Lil Nas X"},
    # Slightly older certified bangers
    {"title": "Yeah!", "artist": "Usher"},
    {"title": "Crazy in Love", "artist": "Beyonce"},
    {"title": "Mr. Brightside", "artist": "The Killers"},
    {"title": "Get Lucky", "artist": "Daft Punk"},
    {"title": "Lose Yourself to Dance", "artist": "Daft Punk"},
    {"title": "Can't Feel My Face", "artist": "The Weeknd"},
    {"title": "Shut Up and Dance", "artist": "Walk the Moon"},
    {"title": "Party in the U.S.A.", "artist": "Miley Cyrus"},
    # Timeless
    {"title": "September", "artist": "Earth Wind & Fire"},
    {"title": "Superstition", "artist": "Stevie Wonder"},
]


class RescueTrackSystem:
    """Detects floor-dying situations and deploys emergency crowd-pleasers."""

    def __init__(self, db: TrackDB):
        self.db = db
        self._rescue_ids: list[int] = []
        self._used_rescue_ids: set[int] = set()
        self._energy_history: list[float] = []
        self._in_rescue_mode: bool = False
        self._last_rescue_time: float = 0.0

    async def init(self) -> None:
        """Find rescue tracks in the library and tag them."""
        self._rescue_ids = []

        for rt in RESCUE_TRACKS:
            match = await self.db.find_by_title_artist(rt["title"], rt["artist"])
            if match and match.id:
                self._rescue_ids.append(match.id)

        logger.info(f"Found {len(self._rescue_ids)}/{len(RESCUE_TRACKS)} rescue tracks in library")

    def record_energy(self, energy: float) -> None:
        """Record crowd energy for trend detection."""
        self._energy_history.append(energy)
        if len(self._energy_history) > 20:
            self._energy_history.pop(0)

    def should_rescue(self) -> bool:
        """Check if the floor is dying and needs a rescue track.

        Triggers when energy drops >15 points across 2 readings.
        Cooldown: won't trigger again within 5 minutes.
        """
        if len(self._energy_history) < 3:
            return False

        # Cooldown
        if time.time() - self._last_rescue_time < 300:  # 5 min
            return False

        # Check for energy drop
        recent = self._energy_history[-3:]
        drop = recent[0] - recent[-1]

        if drop > 15:
            logger.warning(f"Floor dying! Energy dropped {drop:.0f} points: {recent}")
            return True

        return False

    async def get_rescue_track(self) -> Optional[TrackRecord]:
        """Get the best available rescue track."""
        for track_id in self._rescue_ids:
            if track_id in self._used_rescue_ids:
                continue

            track = await self.db.get_track(track_id)
            if track:
                self._used_rescue_ids.add(track_id)
                self._in_rescue_mode = True
                self._last_rescue_time = time.time()
                logger.info(f"RESCUE: Deploying '{track.artist} - {track.title}'")
                return track

        logger.warning("No unused rescue tracks available")
        return None

    def exit_rescue_mode(self) -> None:
        """Called after the rescue track finishes — resume normal operation."""
        self._in_rescue_mode = False

    @property
    def is_rescuing(self) -> bool:
        return self._in_rescue_mode

    @property
    def available_count(self) -> int:
        return len(self._rescue_ids) - len(self._used_rescue_ids)

    def reset(self) -> None:
        """Reset for a new event."""
        self._used_rescue_ids.clear()
        self._energy_history.clear()
        self._in_rescue_mode = False
        self._last_rescue_time = 0.0
