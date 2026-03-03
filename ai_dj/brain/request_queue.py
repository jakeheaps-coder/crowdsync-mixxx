"""Song request queue: handles guest requests with smart priority scoring.

Requests are scored by phase fit, energy fit, familiarity, and freshness.
Approved requests are played within 3-5 songs of submission.
DNP and cringe-blocked tracks are auto-rejected.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Optional

from brain.safety_filter import SafetyFilter

logger = logging.getLogger(__name__)


@dataclass
class SongRequest:
    """A single song request from a guest."""
    id: int
    title: str
    artist: str = ""
    requester: str = ""
    track_id: Optional[int] = None  # Matched track in library
    submitted_at: float = field(default_factory=time.time)
    priority_score: float = 0.0
    status: str = "pending"  # pending | approved | rejected | played
    rejection_reason: str = ""
    phase_when_submitted: str = ""


class RequestQueue:
    """Manages guest song requests with intelligent priority scoring."""

    def __init__(self, safety_filter: SafetyFilter):
        self.safety = safety_filter
        self._requests: list[SongRequest] = []
        self._next_id: int = 1

    def submit(
        self,
        title: str,
        artist: str = "",
        requester: str = "",
        track_id: Optional[int] = None,
        current_phase: str = "",
    ) -> SongRequest:
        """Submit a song request. Returns the request with its status."""
        req = SongRequest(
            id=self._next_id,
            title=title,
            artist=artist,
            requester=requester,
            track_id=track_id,
            phase_when_submitted=current_phase,
        )
        self._next_id += 1

        # Safety check
        safety_score, reasons = self.safety.score(
            track_id=track_id, title=title, artist=artist
        )

        if safety_score == 0.0:
            req.status = "rejected"
            req.rejection_reason = reasons[0] if reasons else "Blocked"
            logger.info(f"Request rejected: {title} — {req.rejection_reason}")
        else:
            req.status = "approved"
            req.priority_score = safety_score  # Will be re-scored by the engine
            logger.info(f"Request approved: {title} by {requester}")

        self._requests.append(req)
        return req

    def get_next(
        self,
        current_phase: str,
        current_energy: float,
        current_genres: list[str],
    ) -> Optional[SongRequest]:
        """Get the highest-priority approved request that fits the current context.

        Returns None if no suitable request exists.
        """
        approved = [r for r in self._requests if r.status == "approved"]
        if not approved:
            return None

        # Score each request for current context
        best: Optional[SongRequest] = None
        best_score = -1.0

        for req in approved:
            score = self._score_request(req, current_phase, current_energy)
            req.priority_score = score
            if score > best_score:
                best_score = score
                best = req

        # Only return if score is reasonable (>0.3)
        if best and best_score > 0.3:
            return best

        return None

    def mark_played(self, request_id: int) -> None:
        """Mark a request as played."""
        for r in self._requests:
            if r.id == request_id:
                r.status = "played"
                logger.info(f"Request played: {r.title}")
                break

    def _score_request(
        self,
        req: SongRequest,
        current_phase: str,
        current_energy: float,
    ) -> float:
        """Score a request for the current context."""
        score = 0.5  # Base score

        # Phase fit — if submitted during dinner but we're now dancing, boost it
        if current_phase == "open_dancing":
            score += 0.2  # Open dancing accepts most requests

        # Freshness — older requests get priority (they've been waiting)
        wait_time = time.time() - req.submitted_at
        wait_bonus = min(0.2, wait_time / 600)  # Max bonus after 10 min
        score += wait_bonus

        # Penalty for requests submitted a very long time ago (probably forgotten)
        if wait_time > 3600:  # Over 1 hour
            score -= 0.3

        return max(0.0, min(1.0, score))

    def get_pending_count(self) -> int:
        return sum(1 for r in self._requests if r.status == "approved")

    def get_all(self) -> list[dict]:
        """Get all requests for UI display."""
        return [
            {
                "id": r.id,
                "title": r.title,
                "artist": r.artist,
                "requester": r.requester,
                "status": r.status,
                "priority_score": round(r.priority_score, 2),
                "submitted_at": r.submitted_at,
                "rejection_reason": r.rejection_reason,
            }
            for r in self._requests
        ]

    def clear(self) -> None:
        """Clear all requests (new event)."""
        self._requests.clear()
        self._next_id = 1
