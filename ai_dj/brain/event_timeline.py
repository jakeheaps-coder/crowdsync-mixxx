"""Event timeline manager: structured phases for weddings and corporate events.

Each phase defines energy, volume, genre constraints, BPM range, and behavioral rules.
The timeline auto-advances based on time or manual triggers from the UI.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional

import yaml

logger = logging.getLogger(__name__)

CONFIG_DIR = Path(__file__).parent.parent / "config"


class PhaseRule(Enum):
    BACKGROUND_ONLY = "background_only"
    SPECIAL_MOMENT = "special_moment"
    CLEAN_START_STOP = "clean_start_stop"
    NO_MIXING = "no_mixing"
    MUSIC_OFF = "music_off"
    WAVE_ENERGY = "wave_energy"
    ERA_ROTATION = "era_rotation"
    ACCEPT_REQUESTS = "accept_requests"
    GENRE_CYCLING = "genre_cycling"
    RESCUE_READY = "rescue_ready"
    SINGLE_SONG = "single_song"
    CELEBRATORY = "celebratory"
    HIGH_RECOGNITION = "high_recognition"
    PLAYFUL = "playful"
    WIND_DOWN = "wind_down"
    CONVERSATION_LEVEL = "conversation_level"
    MANAGE_MICROPHONE = "manage_microphone"


@dataclass
class WaveSegment:
    """A segment within the open_dancing phase's wave pattern."""
    name: str
    duration_min: float
    energy_range: tuple[float, float]
    genres: list[str]
    description: str = ""


@dataclass
class Phase:
    """A single phase of an event."""
    name: str
    duration_min: float
    energy: float | str  # Float or "wave" for open_dancing
    volume_db: float
    bpm_range: tuple[float, float] = (90, 140)
    genres: list[str] = field(default_factory=list)
    rules: list[str] = field(default_factory=list)
    description: str = ""
    optional: bool = False
    waves: list[WaveSegment] = field(default_factory=list)

    # Runtime state
    started_at: Optional[float] = None
    completed: bool = False

    # Designated song (for special moments)
    designated_track_id: Optional[int] = None
    designated_track_title: Optional[str] = None

    @property
    def is_special_moment(self) -> bool:
        return "special_moment" in self.rules

    @property
    def is_music_off(self) -> bool:
        return "music_off" in self.rules

    @property
    def is_background(self) -> bool:
        return "background_only" in self.rules

    @property
    def is_open_dancing(self) -> bool:
        return self.energy == "wave" or "wave_energy" in self.rules

    @property
    def accepts_requests(self) -> bool:
        return "accept_requests" in self.rules

    @property
    def elapsed_min(self) -> float:
        if self.started_at is None:
            return 0.0
        return (time.time() - self.started_at) / 60.0

    @property
    def remaining_min(self) -> float:
        return max(0.0, self.duration_min - self.elapsed_min)

    @property
    def progress(self) -> float:
        if self.duration_min <= 0:
            return 1.0
        return min(1.0, self.elapsed_min / self.duration_min)


class EventTimeline:
    """Manages the structured timeline of an event."""

    def __init__(self):
        self.phases: list[Phase] = []
        self.current_phase_idx: int = -1
        self.event_type: str = "wedding"
        self.era_weights: dict = {}
        self._started: bool = False
        self._start_time: float = 0.0

    def load_template(self, template_path: str | Path | None = None) -> None:
        """Load event timeline from a YAML template."""
        if template_path is None:
            template_path = CONFIG_DIR / "wedding_template.yaml"

        path = Path(template_path)
        if not path.exists():
            logger.error(f"Template not found: {path}")
            return

        with open(path) as f:
            config = yaml.safe_load(f)

        self.event_type = config.get("event_type", "wedding")
        self.era_weights = config.get("era_weights", {})

        self.phases = []
        for name, phase_data in config.get("phases", {}).items():
            waves = []
            for w in phase_data.get("waves", []):
                waves.append(WaveSegment(
                    name=w["name"],
                    duration_min=w["duration_min"],
                    energy_range=tuple(w["energy_range"]),
                    genres=w.get("genres", []),
                    description=w.get("description", ""),
                ))

            bpm = phase_data.get("bpm_range", [90, 140])

            self.phases.append(Phase(
                name=name,
                duration_min=phase_data.get("duration_min", 10),
                energy=phase_data.get("energy", 0.5),
                volume_db=phase_data.get("volume_db", 80),
                bpm_range=(bpm[0], bpm[1]) if bpm else (90, 140),
                genres=phase_data.get("genres", []),
                rules=phase_data.get("rules", []),
                description=phase_data.get("description", ""),
                optional=phase_data.get("optional", False),
                waves=waves,
            ))

        logger.info(f"Loaded {len(self.phases)} phases from {path.name}")

    def start(self) -> Phase:
        """Start the event timeline. Returns the first phase."""
        self._started = True
        self._start_time = time.time()
        self.current_phase_idx = 0

        if self.phases:
            self.phases[0].started_at = time.time()
            logger.info(f"Event started: phase '{self.phases[0].name}'")
            return self.phases[0]

        raise ValueError("No phases loaded")

    def advance(self) -> Optional[Phase]:
        """Advance to the next phase. Returns the new phase or None if event is over."""
        if not self._started:
            return self.start()

        # Mark current as completed
        if 0 <= self.current_phase_idx < len(self.phases):
            self.phases[self.current_phase_idx].completed = True

        self.current_phase_idx += 1

        # Skip optional phases that weren't activated
        while (
            self.current_phase_idx < len(self.phases)
            and self.phases[self.current_phase_idx].optional
            and not self.phases[self.current_phase_idx].designated_track_id
        ):
            logger.info(f"Skipping optional phase: {self.phases[self.current_phase_idx].name}")
            self.phases[self.current_phase_idx].completed = True
            self.current_phase_idx += 1

        if self.current_phase_idx >= len(self.phases):
            logger.info("Event timeline complete")
            return None

        phase = self.phases[self.current_phase_idx]
        phase.started_at = time.time()
        logger.info(f"Phase '{phase.name}' started ({phase.duration_min} min)")
        return phase

    def jump_to(self, phase_name: str) -> Optional[Phase]:
        """Jump directly to a named phase."""
        for i, p in enumerate(self.phases):
            if p.name == phase_name:
                # Mark everything before as completed
                for j in range(i):
                    self.phases[j].completed = True
                self.current_phase_idx = i
                self.phases[i].started_at = time.time()
                self._started = True
                logger.info(f"Jumped to phase: {phase_name}")
                return self.phases[i]

        logger.warning(f"Phase not found: {phase_name}")
        return None

    @property
    def current_phase(self) -> Optional[Phase]:
        if 0 <= self.current_phase_idx < len(self.phases):
            return self.phases[self.current_phase_idx]
        return None

    def should_auto_advance(self) -> bool:
        """Check if current phase has exceeded its duration.

        Never auto-advances:
        - Special moments (first dance, parent dances) — manual trigger
        - Open dancing — the DJ controls this, it runs until manually moved
        - Music-off phases (toasts) — manual trigger when speeches are done
        """
        phase = self.current_phase
        if not phase or not phase.started_at:
            return False
        if phase.is_special_moment:
            return False
        if phase.is_open_dancing:
            return False  # Open dancing runs until the DJ says stop
        if phase.is_music_off:
            return False  # Toasts end when you manually advance
        return phase.elapsed_min >= phase.duration_min

    def get_current_wave(self) -> Optional[WaveSegment]:
        """Get the current wave segment within open_dancing."""
        phase = self.current_phase
        if not phase or not phase.is_open_dancing or not phase.waves:
            return None

        elapsed = phase.elapsed_min
        cumulative = 0.0
        for wave in phase.waves:
            cumulative += wave.duration_min
            if elapsed < cumulative:
                return wave

        return phase.waves[-1]  # Default to last wave

    def get_constraints(self) -> dict:
        """Get current phase constraints for the rules engine."""
        phase = self.current_phase
        if not phase:
            return {"phase": "none", "energy": 0.5, "volume_db": 80}

        wave = self.get_current_wave()

        if wave and phase.is_open_dancing:
            energy_target = (wave.energy_range[0] + wave.energy_range[1]) / 2
            energy_range = wave.energy_range
            genres = wave.genres if wave.genres else phase.genres
        else:
            energy_target = phase.energy if isinstance(phase.energy, float) else 0.5
            energy_range = (max(0, energy_target - 0.15), min(1, energy_target + 0.15))
            genres = phase.genres

        return {
            "phase": phase.name,
            "phase_description": phase.description,
            "energy_target": energy_target,
            "energy_range": energy_range,
            "volume_db": phase.volume_db,
            "bpm_range": phase.bpm_range,
            "genres": genres,
            "rules": phase.rules,
            "is_special_moment": phase.is_special_moment,
            "is_music_off": phase.is_music_off,
            "is_background": phase.is_background,
            "is_open_dancing": phase.is_open_dancing,
            "accepts_requests": phase.accepts_requests,
            "wave": wave.name if wave else None,
            "wave_description": wave.description if wave else None,
            "phase_progress": phase.progress,
            "phase_remaining_min": phase.remaining_min,
        }

    def set_special_song(self, phase_name: str, track_id: int, title: str = "") -> bool:
        """Assign a designated song to a special moment phase."""
        for p in self.phases:
            if p.name == phase_name:
                p.designated_track_id = track_id
                p.designated_track_title = title
                logger.info(f"Set {phase_name} song: {title} (ID: {track_id})")
                return True
        return False

    def get_state(self) -> dict:
        """Get full timeline state for UI."""
        phases_state = []
        for i, p in enumerate(self.phases):
            phases_state.append({
                "name": p.name,
                "description": p.description,
                "duration_min": p.duration_min,
                "energy": p.energy,
                "is_current": i == self.current_phase_idx,
                "completed": p.completed,
                "progress": p.progress if i == self.current_phase_idx else (1.0 if p.completed else 0.0),
                "remaining_min": round(p.remaining_min, 1) if i == self.current_phase_idx else None,
                "is_special": p.is_special_moment,
                "designated_song": p.designated_track_title,
                "optional": p.optional,
            })

        wave = self.get_current_wave()
        return {
            "event_type": self.event_type,
            "started": self._started,
            "current_phase": self.current_phase.name if self.current_phase else None,
            "current_wave": wave.name if wave else None,
            "phases": phases_state,
        }
