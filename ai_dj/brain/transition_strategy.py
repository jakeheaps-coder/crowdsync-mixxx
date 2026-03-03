"""CrowdSync Transition Strategy — decides which DJ technique to use.

Uses genre, BPM, energy, key, vocal content, and recent history to
select the optimal transition technique from the 12 available.
"""

from __future__ import annotations

import random
import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Genre crossover table — maps (from_genre, to_genre) to preferred technique
# ---------------------------------------------------------------------------
GENRE_CROSSOVER: dict[tuple[str, str], tuple[str, float]] = {
    ("hip-hop", "pop"): ("hard_cut_on_beat", 0.5),
    ("hip-hop", "dance"): ("brake_cut", 3.0),
    ("pop", "house"): ("filter_sweep_transition", 12.0),
    ("house", "house"): ("bass_swap_blend", 12.0),
    ("r&b", "pop"): ("gradual_frequency_blend", 14.0),
    ("latin", "pop"): ("bass_swap_blend", 8.0),
    ("pop", "hip-hop"): ("brake_cut", 3.0),
    ("dance", "r&b"): ("filter_sweep_transition", 14.0),
    ("r&b", "hip-hop"): ("hard_cut_on_beat", 0.5),
}


def classify_technique(name: str) -> str:
    """Classify technique as 'smooth', 'dramatic', or 'creative'."""
    dramatic = {"hard_cut_on_beat", "brake_cut", "spinback_drop", "tension_drop"}
    creative = {"echo_fade", "reverb_wash", "loop_extend_transition"}
    return "dramatic" if name in dramatic else "creative" if name in creative else "smooth"


# ---------------------------------------------------------------------------
# TransitionContext — everything the strategy needs to make a decision
# ---------------------------------------------------------------------------

@dataclass
class TransitionContext:
    """Musical context fed into the strategy engine."""

    current_bpm: float
    next_bpm: float
    bpm_diff_pct: float                     # 0-1, accounting for half/double time
    current_key: str                         # Camelot notation, e.g. "7A"
    next_key: str
    key_compatible: bool
    current_energy: float                    # 0-1
    next_energy: float                       # 0-1
    energy_direction: str                    # "building", "holding", "dropping"
    current_genre: str
    next_genre: str
    genre_same: bool
    phase: str                               # "warmup", "peak", "cooldown", "background"
    current_has_vocals: bool
    next_has_vocals: bool
    recent_techniques: list[str] = field(default_factory=list)   # last 5
    tracks_since_last_dramatic: int = 0


# ---------------------------------------------------------------------------
# Genre rule sets — maps genre families to ranked (technique, duration) pools
# ---------------------------------------------------------------------------

_GENRE_POOLS: dict[str, list[tuple[str, float]]] = {
    "hip-hop": [
        ("hard_cut_on_beat", 0.5),
        ("brake_cut", 3.0),
        ("spinback_drop", 2.0),
    ],
    "rap": [
        ("hard_cut_on_beat", 0.5),
        ("brake_cut", 3.0),
        ("spinback_drop", 2.0),
    ],
    "house": [
        ("bass_swap_blend", 12.0),
        ("filter_sweep_transition", 14.0),
        ("hi_hat_swap", 10.0),
        ("loop_extend_transition", 14.0),
    ],
    "dance": [
        ("bass_swap_blend", 12.0),
        ("filter_sweep_transition", 14.0),
        ("hi_hat_swap", 10.0),
        ("loop_extend_transition", 14.0),
    ],
    "edm": [
        ("bass_swap_blend", 12.0),
        ("filter_sweep_transition", 14.0),
        ("hi_hat_swap", 10.0),
        ("loop_extend_transition", 14.0),
    ],
    "techno": [
        ("bass_swap_blend", 12.0),
        ("filter_sweep_transition", 14.0),
        ("hi_hat_swap", 10.0),
        ("loop_extend_transition", 14.0),
    ],
    "pop": [
        ("bass_swap_blend", 8.0),
        ("filter_sweep_transition", 10.0),
        ("hard_cut_on_beat", 0.5),
    ],
    "r&b": [
        ("gradual_frequency_blend", 16.0),
        ("mid_scoop_vocal_blend", 12.0),
        ("filter_sweep_transition", 14.0),
    ],
    "soul": [
        ("gradual_frequency_blend", 16.0),
        ("mid_scoop_vocal_blend", 12.0),
        ("filter_sweep_transition", 14.0),
    ],
    "latin": [
        ("bass_swap_blend", 8.0),
        ("filter_sweep_transition", 10.0),
        ("hard_cut_on_beat", 0.5),
    ],
    "reggaeton": [
        ("bass_swap_blend", 8.0),
        ("filter_sweep_transition", 10.0),
        ("hard_cut_on_beat", 0.5),
    ],
}

_DEFAULT_POOL: list[tuple[str, float]] = [
    ("bass_swap_blend", 10.0),
    ("filter_sweep_transition", 12.0),
    ("echo_fade", 8.0),
    ("hard_cut_on_beat", 0.5),
]

# Techniques that are too aggressive for warmup phase
_AGGRESSIVE_TECHNIQUES = {"spinback_drop", "hard_cut_on_beat", "brake_cut", "tension_drop"}

# Techniques that should never appear for r&b / soul
_NO_HARD_CUTS_FOR = {"r&b", "soul"}


# ---------------------------------------------------------------------------
# TransitionStrategy — the decision engine
# ---------------------------------------------------------------------------

class TransitionStrategy:
    """Decides which DJ transition technique to use based on musical context."""

    def choose_technique(self, ctx: TransitionContext) -> tuple[str, float]:
        """Choose the optimal transition technique and duration.

        Returns:
            (technique_name, duration_seconds)
        """
        pool: list[tuple[str, float]] = []
        reason_parts: list[str] = []

        # ------------------------------------------------------------------
        # 1. HARD CONSTRAINTS
        # ------------------------------------------------------------------

        # Large BPM gap — must use a dramatic transition
        if ctx.bpm_diff_pct > 0.15:
            pool = [
                ("brake_cut", 3.0),
                ("spinback_drop", 2.0),
                ("hard_cut_on_beat", 0.5),
            ]
            reason_parts.append(f"BPM diff {ctx.bpm_diff_pct:.0%} > 15% — dramatic required")

            # Filter aggressive out if warmup
            if ctx.phase == "warmup":
                pool = [("filter_sweep_transition", 10.0), ("gradual_frequency_blend", 14.0)]
                reason_parts.append("warmup override — softened despite BPM gap")

            return self._finalize(pool, ctx, reason_parts)

        # Both tracks have vocals — need mid scoop to avoid clash
        if ctx.current_has_vocals and ctx.next_has_vocals:
            pool = [("mid_scoop_vocal_blend", 12.0)]
            reason_parts.append("both tracks vocal — mid scoop blend")
            return self._finalize(pool, ctx, reason_parts)

        # Warmup phase — no aggressive techniques allowed
        if ctx.phase == "warmup":
            pool = [
                ("filter_sweep_transition", 14.0),
                ("gradual_frequency_blend", 16.0),
                ("bass_swap_blend", 12.0),
            ]
            reason_parts.append("warmup phase — smooth transitions only")
            return self._finalize(pool, ctx, reason_parts)

        # ------------------------------------------------------------------
        # 2. GENRE RULES
        # ------------------------------------------------------------------

        # Check genre crossover table first (exact pair match)
        genre_from = self._normalize_genre(ctx.current_genre)
        genre_to = self._normalize_genre(ctx.next_genre)

        crossover_key = (genre_from, genre_to)
        if crossover_key in GENRE_CROSSOVER:
            technique, duration = GENRE_CROSSOVER[crossover_key]
            pool = [(technique, duration)]
            reason_parts.append(f"genre crossover {genre_from}->{genre_to}")
        else:
            # Use the incoming track's genre pool (what the audience is about to hear)
            pool = list(_GENRE_POOLS.get(genre_to, _DEFAULT_POOL))
            reason_parts.append(f"genre pool: {genre_to or 'default'}")

        # Enforce no hard cuts for R&B/soul
        if genre_to in _NO_HARD_CUTS_FOR or genre_from in _NO_HARD_CUTS_FOR:
            pool = [(t, d) for t, d in pool if t not in _AGGRESSIVE_TECHNIQUES]
            if not pool:
                pool = [("gradual_frequency_blend", 16.0)]
            reason_parts.append("r&b/soul — aggressive removed")

        # ------------------------------------------------------------------
        # 3. ENERGY MODIFIERS
        # ------------------------------------------------------------------

        if ctx.energy_direction == "building" and ctx.phase == "peak":
            # Add dramatic options when building to/at peak
            dramatic_extras = [
                ("spinback_drop", 2.0),
                ("tension_drop", 3.0),
                ("hard_cut_on_beat", 0.5),
            ]
            for tech in dramatic_extras:
                if tech not in pool:
                    pool.append(tech)
            reason_parts.append("building+peak — dramatic options added")

        elif ctx.energy_direction == "dropping":
            # Add smooth/atmospheric options
            smooth_extras = [
                ("reverb_wash", 10.0),
                ("filter_sweep_transition", 14.0),
            ]
            for tech in smooth_extras:
                if tech not in pool:
                    pool.append(tech)
            reason_parts.append("dropping — smooth options added")

        # Force a dramatic technique after 6+ consecutive smooth transitions
        if ctx.tracks_since_last_dramatic >= 6:
            dramatic_pool = [
                (t, d) for t, d in pool if classify_technique(t) == "dramatic"
            ]
            if dramatic_pool:
                pool = dramatic_pool
                reason_parts.append(f"{ctx.tracks_since_last_dramatic} smooth in a row — forcing dramatic")
            else:
                # Inject one dramatic option if pool had none
                pool.append(("hard_cut_on_beat", 0.5))
                reason_parts.append(f"{ctx.tracks_since_last_dramatic} smooth in a row — injected dramatic")

        # ------------------------------------------------------------------
        # 4. VARIETY ENFORCEMENT + FINAL PICK
        # ------------------------------------------------------------------

        return self._finalize(pool, ctx, reason_parts)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _finalize(
        self,
        pool: list[tuple[str, float]],
        ctx: TransitionContext,
        reason_parts: list[str],
    ) -> tuple[str, float]:
        """Apply variety rules and pick from the pool."""
        if not pool:
            pool = list(_DEFAULT_POOL)
            reason_parts.append("empty pool — fell back to default")

        # Remove any technique used in the last 2 transitions
        last_two = set(ctx.recent_techniques[-2:]) if ctx.recent_techniques else set()
        filtered = [(t, d) for t, d in pool if t not in last_two]
        if filtered:
            pool = filtered
            if last_two:
                reason_parts.append(f"variety: excluded recent {last_two}")
        else:
            reason_parts.append("variety: all options were recent — keeping full pool")

        # 20% chance of random creative choice, 80% pick the best (first) option
        roll = random.random()
        if roll < 0.2 and len(pool) > 1:
            technique, duration = random.choice(pool)
            reason_parts.append(f"creative dice roll ({roll:.2f} < 0.20)")
        else:
            technique, duration = pool[0]
            reason_parts.append("selected top-ranked option")

        logger.info(
            f"Transition strategy: {technique} ({duration}s) | "
            f"{' -> '.join(reason_parts)}"
        )

        return technique, duration

    @staticmethod
    def _normalize_genre(genre: str) -> str:
        """Normalize genre string to match our pool keys.

        Handles common variations: 'Hip-Hop', 'HipHop', 'hip hop',
        'Electronic/Dance', 'R&B/Soul', etc.
        """
        if not genre:
            return ""

        g = genre.lower().strip()

        # Normalize separators
        g = g.replace("-", " ").replace("/", " ").replace("_", " ")

        # Map common aliases
        alias_map: dict[str, str] = {
            "hip hop": "hip-hop",
            "hiphop": "hip-hop",
            "r b": "r&b",
            "rnb": "r&b",
            "rhythm and blues": "r&b",
            "electronic": "edm",
            "electronica": "edm",
            "deep house": "house",
            "tech house": "house",
            "progressive house": "house",
            "tropical house": "house",
            "melodic techno": "techno",
            "drum and bass": "dance",
            "dnb": "dance",
            "dubstep": "edm",
            "trap": "hip-hop",
            "reggaeton": "reggaeton",
            "latin pop": "latin",
            "latin urban": "latin",
            "salsa": "latin",
            "bachata": "latin",
            "neo soul": "soul",
            "funk": "soul",
            "disco": "dance",
        }

        if g in alias_map:
            return alias_map[g]

        # Check if any alias is a substring
        for alias, canonical in alias_map.items():
            if alias in g:
                return canonical

        # Check if it matches a pool key directly
        if g in _GENRE_POOLS:
            return g

        return g
