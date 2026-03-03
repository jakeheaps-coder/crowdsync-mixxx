"""Local file music source: loads audio from disk."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import librosa
import numpy as np

from analyzer.db import TrackRecord, TrackDB
from sources.base import MusicSource

logger = logging.getLogger(__name__)

AUDIO_EXTENSIONS = {".mp3", ".flac", ".wav", ".aiff", ".aif", ".ogg", ".m4a", ".wma"}


class LocalSource(MusicSource):
    """Load and search local audio files."""

    source_name = "local"

    def __init__(self, library_path: str | Path, db: TrackDB, sr: int = 44100):
        self.library_path = Path(library_path).expanduser()
        self.db = db
        self._sr = sr

    @property
    def sr(self) -> int:
        return self._sr

    async def search(self, query: str, limit: int = 20) -> list[TrackRecord]:
        """Search local library in the database."""
        return await self.db.search(query=query, source="local", limit=limit)

    async def get_audio(self, track: TrackRecord) -> Optional[np.ndarray]:
        """Load audio from a local file."""
        if not track.file_path:
            return None

        path = Path(track.file_path)
        if not path.exists():
            logger.warning(f"File not found: {path}")
            return None

        try:
            y, _ = librosa.load(str(path), sr=self._sr, mono=True)
            return y.astype(np.float32)
        except Exception as e:
            logger.error(f"Failed to load {path}: {e}")
            return None

    async def is_available(self, track: TrackRecord) -> bool:
        if not track.file_path:
            return False
        return Path(track.file_path).exists()

    async def scan_library(self) -> int:
        """Scan the local library directory and add new files to the database.

        Returns the number of new files found.
        """
        if not self.library_path.exists():
            logger.warning(f"Library path does not exist: {self.library_path}")
            return 0

        count = 0
        for path in self.library_path.rglob("*"):
            if path.suffix.lower() not in AUDIO_EXTENSIONS:
                continue
            if not path.is_file():
                continue

            # Check if already in DB
            existing = await self.db.search(query=None, source="local", limit=1)
            # More precise check by file path
            from analyzer.db import TrackRecord as TR
            import aiosqlite
            async with aiosqlite.connect(self.db.db_path) as conn:
                cursor = await conn.execute(
                    "SELECT id FROM tracks WHERE file_path = ?", (str(path),)
                )
                row = await cursor.fetchone()
                if row:
                    continue

            # Extract basic metadata from filename
            title = path.stem
            artist = path.parent.name if path.parent != self.library_path else "Unknown"

            # Try to get ID3 tags
            try:
                import mutagen
                tags = mutagen.File(str(path), easy=True)
                if tags:
                    title = tags.get("title", [title])[0]
                    artist = tags.get("artist", [artist])[0]
            except Exception:
                pass  # mutagen not installed or file has no tags

            record = TrackRecord(
                title=title,
                artist=artist,
                source="local",
                file_path=str(path),
            )
            await self.db.upsert_track(record)
            count += 1
            logger.debug(f"Added: {artist} - {title}")

        logger.info(f"Library scan complete: {count} new files found")
        return count
