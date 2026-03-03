"""Camelot wheel and harmonic mixing logic.

The Camelot wheel maps musical keys to a numbered wheel (1-12, A/B).
Compatible transitions:
  - Same key (e.g., 8A → 8A)
  - +1 or -1 on the wheel (e.g., 8A → 9A or 7A)
  - Same number, switch A/B (relative major/minor: 8A → 8B)
  - +2 energy boost (e.g., 8A → 10A) — works but more noticeable
"""

from __future__ import annotations

_CAMELOT_NUMBERS = list(range(1, 13))  # 1-12


def compatible_keys(key: str) -> list[str]:
    """Return all Camelot keys compatible with the given key.

    Priority order: same key, +-1, A/B switch, +-2 (energy boost).
    """
    if not key or len(key) < 2:
        return []

    try:
        num = int(key[:-1])
        letter = key[-1].upper()
    except (ValueError, IndexError):
        return []

    if num < 1 or num > 12 or letter not in ("A", "B"):
        return []

    other = "B" if letter == "A" else "A"
    prev_num = 12 if num == 1 else num - 1
    next_num = 1 if num == 12 else num + 1
    boost_up = (num + 2 - 1) % 12 + 1
    boost_down = (num - 2 - 1) % 12 + 1

    return [
        f"{num}{letter}",        # Same key (perfect)
        f"{next_num}{letter}",   # +1 (smooth energy up)
        f"{prev_num}{letter}",   # -1 (smooth energy down)
        f"{num}{other}",         # Relative major/minor
        f"{boost_up}{letter}",   # +2 (energy boost)
        f"{boost_down}{letter}", # -2 (energy drop)
    ]


def key_compatibility_score(key_a: str, key_b: str) -> float:
    """Score how well two keys mix together.

    Returns 0.0 (terrible) to 1.0 (perfect).
    """
    if not key_a or not key_b:
        return 0.5  # Unknown keys — neutral

    if key_a == key_b:
        return 1.0

    try:
        num_a = int(key_a[:-1])
        letter_a = key_a[-1].upper()
        num_b = int(key_b[:-1])
        letter_b = key_b[-1].upper()
    except (ValueError, IndexError):
        return 0.5

    # Distance on the wheel (circular)
    dist = min(abs(num_a - num_b), 12 - abs(num_a - num_b))

    same_mode = letter_a == letter_b

    if dist == 0 and same_mode:
        return 1.0
    elif dist == 0 and not same_mode:
        return 0.9  # Relative major/minor
    elif dist == 1 and same_mode:
        return 0.85  # Adjacent key, same mode
    elif dist == 1 and not same_mode:
        return 0.7   # Adjacent key, different mode
    elif dist == 2 and same_mode:
        return 0.6   # Energy boost/drop
    elif dist == 2 and not same_mode:
        return 0.45
    else:
        # Far away — not harmonically compatible
        return max(0.0, 0.3 - (dist - 3) * 0.1)


def bpm_compatibility(bpm_a: float, bpm_b: float, tolerance: float = 0.08) -> float:
    """Score BPM compatibility.

    Accounts for half-time/double-time relationships.
    Returns 0.0 (incompatible) to 1.0 (perfect match).
    """
    if not bpm_a or not bpm_b:
        return 0.5

    # Check direct match and half/double time
    ratios = [1.0, 0.5, 2.0]
    best_score = 0.0

    for ratio in ratios:
        adjusted_b = bpm_b * ratio
        diff = abs(bpm_a - adjusted_b) / bpm_a

        if diff <= tolerance:
            # Within tolerance — score based on how close
            score = 1.0 - (diff / tolerance) * 0.3
            best_score = max(best_score, score)
        elif diff <= tolerance * 2:
            # Slightly outside tolerance — still possible with more stretching
            score = 0.5 - (diff - tolerance) / tolerance * 0.3
            best_score = max(best_score, score)

    return best_score


def transition_score(
    key_a: str,
    key_b: str,
    bpm_a: float,
    bpm_b: float,
    energy_a: float,
    energy_b: float,
    target_energy: float | None = None,
    bpm_tolerance: float = 0.08,
) -> float:
    """Overall score for transitioning from track A to track B.

    Combines key compatibility, BPM compatibility, and energy fit.
    Returns 0.0-1.0.
    """
    key_score = key_compatibility_score(key_a, key_b)
    bpm_score = bpm_compatibility(bpm_a, bpm_b, bpm_tolerance)

    if target_energy is not None and energy_b is not None:
        energy_diff = abs(energy_b - target_energy)
        energy_score = max(0, 1.0 - energy_diff * 2)
    else:
        energy_score = 0.7  # Neutral if no target

    # Weighted combination: key matters most, then BPM, then energy
    return key_score * 0.4 + bpm_score * 0.35 + energy_score * 0.25
