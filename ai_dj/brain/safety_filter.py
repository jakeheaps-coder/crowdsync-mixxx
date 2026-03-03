"""Safety filter: scores tracks for wedding/event appropriateness.

Filters out:
- Songs with problematic wedding themes (breakup, cheating, death, violence)
- Permanently banned cheesy/cringey songs (YMCA, Macarena, etc.)
- Songs on the do-not-play list

NOTE: Explicit language is ALLOWED. Only thematic issues are filtered.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import yaml

logger = logging.getLogger(__name__)

CONFIG_DIR = Path(__file__).parent.parent / "config"


class SafetyFilter:
    """Scores and filters tracks for wedding appropriateness."""

    def __init__(self):
        self._inappropriate: dict[str, dict] = {}  # key: "title|artist" → {reason, category}
        self._cringe: set[str] = set()  # Lowercase title matches
        self._cringe_patterns: list[str] = []  # Substring matches
        self._dnp: set[int] = set()  # Track IDs on do-not-play list
        self._dnp_titles: set[str] = set()  # Title matches for DNP

    def load_config(self) -> None:
        """Load inappropriate songs and cringe blocklist from config files."""
        # Load inappropriate songs
        inapp_path = CONFIG_DIR / "inappropriate_songs.yaml"
        if inapp_path.exists():
            with open(inapp_path) as f:
                data = yaml.safe_load(f) or {}

            for category in ["breakup_songs", "violence_references", "death_references"]:
                for song in data.get(category, []):
                    key = f"{song['title'].lower()}|{song.get('artist', '*').lower()}"
                    self._inappropriate[key] = {
                        "reason": song.get("reason", ""),
                        "category": category,
                    }

            logger.info(f"Loaded {len(self._inappropriate)} inappropriate songs")

        # Load cringe blocklist
        cringe_path = CONFIG_DIR / "cringe_blocklist.yaml"
        if cringe_path.exists():
            with open(cringe_path) as f:
                data = yaml.safe_load(f) or {}

            for song in data.get("blocked_songs", []):
                self._cringe.add(song["title"].lower())

            self._cringe_patterns = [
                p.lower() for p in data.get("blocked_patterns", [])
            ]

            logger.info(f"Loaded {len(self._cringe)} cringe-blocked songs, {len(self._cringe_patterns)} patterns")

    def add_dnp(self, track_id: Optional[int] = None, title: Optional[str] = None) -> None:
        """Add a track to the do-not-play list."""
        if track_id:
            self._dnp.add(track_id)
        if title:
            self._dnp_titles.add(title.lower())

    def remove_dnp(self, track_id: Optional[int] = None, title: Optional[str] = None) -> None:
        """Remove a track from the do-not-play list."""
        if track_id:
            self._dnp.discard(track_id)
        if title:
            self._dnp_titles.discard(title.lower())

    def score(
        self,
        track_id: Optional[int] = None,
        title: str = "",
        artist: str = "",
    ) -> tuple[float, list[str]]:
        """Score a track for wedding safety.

        Returns (score, reasons) where:
        - 1.0 = perfectly safe
        - 0.5 = marginal (flagged but playable)
        - 0.0 = blocked (DNP or hard-blocked)

        Explicit language is NOT penalized — only thematic issues.
        """
        reasons = []
        title_lower = title.lower()
        artist_lower = artist.lower()

        # DNP check (hard block)
        if track_id and track_id in self._dnp:
            return 0.0, ["Do-not-play list"]
        if title_lower in self._dnp_titles:
            return 0.0, ["Do-not-play list (by title)"]

        # Cringe check (hard block)
        if title_lower in self._cringe:
            return 0.0, [f"Cringe-blocked: '{title}'"]
        for pattern in self._cringe_patterns:
            if pattern in title_lower:
                return 0.0, [f"Cringe-blocked: matches pattern '{pattern}'"]

        # Inappropriate thematic check (soft penalty)
        score = 1.0
        key_exact = f"{title_lower}|{artist_lower}"
        key_wildcard = f"{title_lower}|*"

        for key in [key_exact, key_wildcard]:
            if key in self._inappropriate:
                info = self._inappropriate[key]
                reasons.append(f"Wedding-inappropriate: {info['reason']} ({info['category']})")
                score = 0.2  # Heavy penalty but not hard-blocked

        # Check title-only matches (less precise)
        for ikey, info in self._inappropriate.items():
            ititle = ikey.split("|")[0]
            if ititle == title_lower and key_exact not in self._inappropriate:
                reasons.append(f"Possible match: {info['reason']}")
                score = min(score, 0.4)

        if not reasons:
            reasons.append("Safe")

        return score, reasons

    def is_blocked(self, track_id: Optional[int] = None, title: str = "", artist: str = "") -> bool:
        """Quick check: is this track hard-blocked?"""
        s, _ = self.score(track_id, title, artist)
        return s == 0.0
