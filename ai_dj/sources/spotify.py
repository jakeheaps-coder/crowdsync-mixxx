"""Spotify discovery source: search, recommendations, and playback control.

Uses Spotify Web API for metadata and Spotify Connect API for playback control.
Does NOT provide raw audio (DRM) — audio capture is handled by spotify_capture.py
via BlackHole virtual audio routing.
"""

from __future__ import annotations

import base64
import logging
import time
from typing import Optional

import httpx

from analyzer.db import TrackRecord
from sources.base import MusicSource

logger = logging.getLogger(__name__)

SPOTIFY_AUTH_URL = "https://accounts.spotify.com/api/token"
SPOTIFY_API_BASE = "https://api.spotify.com/v1"


class SpotifySource(MusicSource):
    """Spotify for discovery, recommendations, and playback control.

    NOTE: This source cannot provide raw audio (DRM).
    Use SpotifyCapture for audio via BlackHole.
    get_audio() always returns None — use this source for search/metadata only.
    """

    source_name = "spotify"

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str = "http://localhost:8888/callback",
    ):
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self._http = httpx.AsyncClient(timeout=30.0)
        self._token: Optional[str] = None
        self._token_expires: float = 0.0
        self._user_token: Optional[str] = None  # For Connect API (requires user auth)

    async def _ensure_token(self) -> str:
        """Get or refresh a client credentials token (for search/metadata)."""
        if self._token and time.time() < self._token_expires:
            return self._token

        auth = base64.b64encode(
            f"{self.client_id}:{self.client_secret}".encode()
        ).decode()

        resp = await self._http.post(
            SPOTIFY_AUTH_URL,
            headers={"Authorization": f"Basic {auth}"},
            data={"grant_type": "client_credentials"},
        )
        resp.raise_for_status()
        data = resp.json()

        self._token = data["access_token"]
        self._token_expires = time.time() + data.get("expires_in", 3600) - 60
        return self._token

    async def _api_get(self, path: str, params: Optional[dict] = None) -> dict:
        """Make an authenticated GET request to Spotify API."""
        token = await self._ensure_token()
        resp = await self._http.get(
            f"{SPOTIFY_API_BASE}{path}",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
        )
        resp.raise_for_status()
        return resp.json()

    async def search(self, query: str, limit: int = 20) -> list[TrackRecord]:
        """Search Spotify catalog."""
        try:
            data = await self._api_get("/search", {
                "q": query,
                "type": "track",
                "limit": min(limit, 50),
            })
        except Exception as e:
            logger.error(f"Spotify search failed: {e}")
            return []

        tracks = []
        for item in data.get("tracks", {}).get("items", []):
            duration_sec = item.get("duration_ms", 0) / 1000.0

            # Skip very short tracks
            if duration_sec < 60:
                continue

            artists = ", ".join(a["name"] for a in item.get("artists", []))
            album = item.get("album", {})
            images = album.get("images", [])
            artwork = images[0]["url"] if images else None

            # Get ISRC from external_ids
            isrc = item.get("external_ids", {}).get("isrc")

            track = TrackRecord(
                title=item.get("name", "Unknown"),
                artist=artists,
                isrc=isrc,
                source="spotify",
                source_id=item.get("id"),
                duration_sec=duration_sec,
                artwork_url=artwork,
            )
            tracks.append(track)

        return tracks

    async def get_recommendations(
        self,
        seed_track_ids: list[str],
        target_bpm: Optional[float] = None,
        target_energy: Optional[float] = None,
        limit: int = 20,
    ) -> list[TrackRecord]:
        """Get Spotify recommendations based on seed tracks.

        Note: Spotify's recommendation API may have limited functionality
        since the Audio Features deprecation. Params like target_tempo may
        not work for new apps.
        """
        params: dict = {
            "seed_tracks": ",".join(seed_track_ids[:5]),
            "limit": limit,
        }
        if target_bpm:
            params["target_tempo"] = target_bpm
        if target_energy:
            params["target_energy"] = target_energy

        try:
            data = await self._api_get("/recommendations", params)
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 403:
                logger.warning("Spotify recommendations API not available (403)")
                return []
            raise

        tracks = []
        for item in data.get("tracks", []):
            duration_sec = item.get("duration_ms", 0) / 1000.0
            artists = ", ".join(a["name"] for a in item.get("artists", []))
            isrc = item.get("external_ids", {}).get("isrc")

            track = TrackRecord(
                title=item.get("name", "Unknown"),
                artist=artists,
                isrc=isrc,
                source="spotify",
                source_id=item.get("id"),
                duration_sec=duration_sec,
            )
            tracks.append(track)

        return tracks

    async def get_audio(self, track: TrackRecord) -> None:
        """Spotify cannot provide raw audio (DRM).

        Use SpotifyCapture for audio via BlackHole.
        """
        return None

    async def is_available(self, track: TrackRecord) -> bool:
        """Spotify tracks are generally available if we have a source_id."""
        return bool(track.source_id)

    # --- Spotify Connect (Playback Control) ---
    # Requires user authentication (OAuth2 with user scope)

    def set_user_token(self, token: str) -> None:
        """Set the user's OAuth token for Connect API."""
        self._user_token = token

    async def play_track(self, track_uri: str, device_id: Optional[str] = None) -> bool:
        """Start playback of a track via Spotify Connect.

        Args:
            track_uri: Spotify track URI (e.g., "spotify:track:abc123")
            device_id: Target device ID (e.g., for routing to specific output)

        Returns:
            True if playback started successfully
        """
        if not self._user_token:
            logger.error("No user token — cannot control playback")
            return False

        params = {}
        if device_id:
            params["device_id"] = device_id

        try:
            resp = await self._http.put(
                f"{SPOTIFY_API_BASE}/me/player/play",
                headers={"Authorization": f"Bearer {self._user_token}"},
                params=params,
                json={"uris": [track_uri]},
            )
            return resp.status_code in (200, 204)
        except Exception as e:
            logger.error(f"Spotify play failed: {e}")
            return False

    async def pause_playback(self) -> bool:
        """Pause Spotify playback."""
        if not self._user_token:
            return False

        try:
            resp = await self._http.put(
                f"{SPOTIFY_API_BASE}/me/player/pause",
                headers={"Authorization": f"Bearer {self._user_token}"},
            )
            return resp.status_code in (200, 204)
        except Exception as e:
            logger.error(f"Spotify pause failed: {e}")
            return False

    async def get_devices(self) -> list[dict]:
        """List available Spotify Connect devices."""
        if not self._user_token:
            return []

        try:
            resp = await self._http.get(
                f"{SPOTIFY_API_BASE}/me/player/devices",
                headers={"Authorization": f"Bearer {self._user_token}"},
            )
            resp.raise_for_status()
            return resp.json().get("devices", [])
        except Exception as e:
            logger.error(f"Spotify devices failed: {e}")
            return []

    async def close(self) -> None:
        await self._http.aclose()
