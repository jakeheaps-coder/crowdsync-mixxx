"""Cross-source track matching: find the same track across different sources.

Given a track from one source (e.g., Spotify), find it on another source
(e.g., SoundCloud or local library). Matches by ISRC, then title+artist.

Priority: local > SoundCloud > Spotify capture (quality and reliability order).
"""

from __future__ import annotations

import logging
from typing import Optional

from analyzer.db import TrackDB, TrackRecord
from sources.soundcloud import SoundCloudSource

logger = logging.getLogger(__name__)


class TrackMatcher:
    """Find the same track across multiple sources."""

    def __init__(self, db: TrackDB, soundcloud: Optional[SoundCloudSource] = None):
        self.db = db
        self.soundcloud = soundcloud

    async def find_best_source(self, track: TrackRecord) -> Optional[TrackRecord]:
        """Find the best available version of a track across all sources.

        Priority: local > SoundCloud > original source

        Returns a TrackRecord from the best source, or None if not found anywhere.
        """
        # 1. Check local library (by ISRC or title+artist)
        local = await self._find_local(track)
        if local:
            logger.info(f"Found local: {track.artist} - {track.title}")
            return local

        # 2. Check SoundCloud (by title+artist search)
        if self.soundcloud:
            sc = await self._find_soundcloud(track)
            if sc:
                logger.info(f"Found on SoundCloud: {track.artist} - {track.title}")
                return sc

        # 3. Fall back to original source
        logger.info(f"Using original source ({track.source}): {track.artist} - {track.title}")
        return track

    async def _find_local(self, track: TrackRecord) -> Optional[TrackRecord]:
        """Search local library by ISRC then title+artist."""
        if track.isrc:
            result = await self.db.find_by_isrc(track.isrc)
            if result and result.source == "local":
                return result

        result = await self.db.find_by_title_artist(track.title, track.artist)
        if result and result.source == "local":
            return result

        return None

    async def _find_soundcloud(self, track: TrackRecord) -> Optional[TrackRecord]:
        """Search SoundCloud for a matching track."""
        if not self.soundcloud:
            return None

        query = f"{track.artist} {track.title}"
        results = await self.soundcloud.search(query, limit=5)

        if not results:
            return None

        # Find best match by title+artist similarity
        best = None
        best_score = 0.0

        for r in results:
            score = _fuzzy_match(track.title, r.title) * 0.6 + \
                    _fuzzy_match(track.artist, r.artist) * 0.4
            if score > best_score and score > 0.5:
                best_score = score
                best = r

        return best


def _fuzzy_match(a: str, b: str) -> float:
    """Simple fuzzy string match score (0-1).

    Case-insensitive, checks if words from a appear in b.
    """
    if not a or not b:
        return 0.0

    a_words = set(a.lower().split())
    b_words = set(b.lower().split())

    if not a_words:
        return 0.0

    # What fraction of words in a appear in b?
    matches = a_words & b_words
    return len(matches) / len(a_words)
