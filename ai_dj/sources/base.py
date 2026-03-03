"""Abstract base class for music source adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

import numpy as np

from analyzer.db import TrackRecord


class MusicSource(ABC):
    """Base class for all music source adapters."""

    source_name: str = "unknown"

    @abstractmethod
    async def search(self, query: str, limit: int = 20) -> list[TrackRecord]:
        """Search for tracks.

        Returns TrackRecords with at least title, artist, and source_id populated.
        Audio analysis fields may be empty (filled after buffering).
        """
        ...

    @abstractmethod
    async def get_audio(self, track: TrackRecord) -> Optional[np.ndarray]:
        """Get audio data for a track as a numpy array.

        Returns mono float32 audio at the source's sample rate, or None on failure.
        """
        ...

    @abstractmethod
    async def is_available(self, track: TrackRecord) -> bool:
        """Check if a track is available from this source."""
        ...

    @property
    def sr(self) -> int:
        """Sample rate this source provides audio at."""
        return 44100
