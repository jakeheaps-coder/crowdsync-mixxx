"""SoundCloud music source: search and stream via public API.

SoundCloud provides HLS stream URLs for many tracks (no hard DRM).
We decode HLS → PCM via ffmpeg pipe.
Stream URLs are temporary and expire (~5 minutes).
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional

import httpx
import numpy as np

from analyzer.db import TrackRecord
from sources.base import MusicSource

logger = logging.getLogger(__name__)

SC_API_BASE = "https://api-v2.soundcloud.com"


class SoundCloudSource(MusicSource):
    """Search and stream from SoundCloud API."""

    source_name = "soundcloud"

    def __init__(self, client_id: str, sr: int = 44100):
        self.client_id = client_id
        self._sr = sr
        self._http = httpx.AsyncClient(timeout=30.0)

    @property
    def sr(self) -> int:
        return self._sr

    async def search(self, query: str, limit: int = 20) -> list[TrackRecord]:
        """Search SoundCloud for tracks."""
        try:
            resp = await self._http.get(
                f"{SC_API_BASE}/search/tracks",
                params={
                    "q": query,
                    "client_id": self.client_id,
                    "limit": limit,
                    "linked_partitioning": 1,
                },
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            logger.error(f"SoundCloud search failed: {e}")
            return []

        tracks = []
        for item in data.get("collection", []):
            if not item.get("streamable"):
                continue

            # Convert duration from ms to sec
            duration_sec = item.get("duration", 0) / 1000.0

            # Skip very short tracks (< 1 min) and very long ones (> 15 min)
            if duration_sec < 60 or duration_sec > 900:
                continue

            track = TrackRecord(
                title=item.get("title", "Unknown"),
                artist=item.get("user", {}).get("username", "Unknown"),
                source="soundcloud",
                source_id=str(item.get("id")),
                duration_sec=duration_sec,
                artwork_url=item.get("artwork_url"),
                genre=item.get("genre"),
                tags=item.get("tag_list"),
            )
            tracks.append(track)

        return tracks

    async def get_stream_url(self, track: TrackRecord) -> Optional[str]:
        """Get a streaming URL for a SoundCloud track.

        Returns an HLS (m3u8) URL or a progressive MP3 URL.
        URLs expire after ~5 minutes.
        """
        if not track.source_id:
            return None

        # Check cached URL
        if (
            track.stream_url
            and track.stream_url_expires_at
            and track.stream_url_expires_at > time.time()
        ):
            return track.stream_url

        try:
            # Get track details with stream info
            resp = await self._http.get(
                f"{SC_API_BASE}/tracks/{track.source_id}",
                params={"client_id": self.client_id},
            )
            resp.raise_for_status()
            data = resp.json()

            # Find the best transcoding
            transcodings = data.get("media", {}).get("transcodings", [])
            stream_url = None

            # Prefer HLS AAC, fallback to progressive MP3
            for t in transcodings:
                protocol = t.get("format", {}).get("protocol", "")
                mime = t.get("format", {}).get("mime_type", "")

                if "hls" in protocol and "aac" in mime:
                    stream_url = t.get("url")
                    break

            if not stream_url:
                for t in transcodings:
                    if t.get("url"):
                        stream_url = t.get("url")
                        break

            if not stream_url:
                return None

            # Resolve the stream URL (SoundCloud requires an extra request)
            resp = await self._http.get(
                stream_url, params={"client_id": self.client_id}
            )
            resp.raise_for_status()
            resolved = resp.json().get("url")

            if resolved:
                track.stream_url = resolved
                track.stream_url_expires_at = time.time() + 280  # ~5 min, with margin

            return resolved

        except Exception as e:
            logger.error(f"Failed to get stream URL for {track.source_id}: {e}")
            return None

    async def get_audio(self, track: TrackRecord) -> Optional[np.ndarray]:
        """Download and decode a SoundCloud track to PCM audio.

        Uses ffmpeg to decode HLS/MP3 stream → raw PCM float32.
        """
        url = await self.get_stream_url(track)
        if not url:
            logger.warning(f"No stream URL for: {track.artist} - {track.title}")
            return None

        try:
            return await self._decode_stream(url)
        except Exception as e:
            logger.error(f"Failed to decode stream: {e}")
            return None

    async def _decode_stream(self, url: str) -> Optional[np.ndarray]:
        """Decode an audio stream URL to PCM via ffmpeg pipe."""
        cmd = [
            "ffmpeg",
            "-i", url,
            "-f", "f32le",          # Raw float32 little-endian
            "-acodec", "pcm_f32le",
            "-ac", "1",              # Mono
            "-ar", str(self._sr),    # Target sample rate
            "-v", "quiet",
            "pipe:1",               # Output to stdout
        ]

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        stdout, stderr = await proc.communicate()

        if proc.returncode != 0:
            err = stderr.decode(errors="replace")[:200]
            logger.error(f"ffmpeg decode failed: {err}")
            return None

        if not stdout:
            return None

        # Convert bytes to numpy float32 array
        audio = np.frombuffer(stdout, dtype=np.float32)

        if len(audio) < self._sr:  # Less than 1 second
            logger.warning("Decoded audio too short")
            return None

        logger.info(f"Decoded {len(audio) / self._sr:.1f}s of audio from SoundCloud")
        return audio

    async def is_available(self, track: TrackRecord) -> bool:
        """Check if track is streamable."""
        url = await self.get_stream_url(track)
        return url is not None

    async def close(self) -> None:
        await self._http.aclose()
