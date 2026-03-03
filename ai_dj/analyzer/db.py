"""SQLite database for track metadata and analysis results."""

from __future__ import annotations

import aiosqlite
import sqlite3
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional

DB_PATH = Path(__file__).parent.parent / "data" / "crowdsync.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    -- Identity
    title TEXT NOT NULL,
    artist TEXT NOT NULL,
    isrc TEXT,                          -- International Standard Recording Code
    duration_sec REAL,
    -- Source info
    source TEXT NOT NULL,               -- 'local' | 'soundcloud' | 'spotify' | 'jamendo'
    source_id TEXT,                     -- ID on the source platform
    file_path TEXT,                     -- Local file path (if local)
    stream_url TEXT,                    -- Cached stream URL (if streaming)
    stream_url_expires_at REAL,         -- Unix timestamp when stream URL expires
    artwork_url TEXT,
    -- Audio analysis
    bpm REAL,
    key TEXT,                           -- e.g. '8A' (Camelot notation)
    key_raw TEXT,                       -- e.g. 'A minor'
    energy REAL,                        -- 0.0-1.0 overall energy
    loudness_lufs REAL,                 -- Integrated loudness (LUFS)
    -- Structure analysis
    intro_end_sec REAL,                 -- Where the intro ends
    outro_start_sec REAL,              -- Where the outro starts
    first_vocal_sec REAL,              -- First detected vocal section
    drop_points_json TEXT,             -- JSON array of drop timestamps
    beat_grid_json TEXT,               -- JSON array of beat timestamps
    phrase_grid_json TEXT,             -- JSON array of phrase boundary timestamps
    -- Stems
    stems_dir TEXT,                     -- Path to stem separation directory
    has_stems INTEGER DEFAULT 0,
    -- Metadata
    genre TEXT,
    tags TEXT,                          -- Comma-separated tags
    play_count INTEGER DEFAULT 0,
    last_played_at REAL,
    crowd_response_avg REAL,           -- Average crowd energy delta when played
    -- Wedding-specific
    decade TEXT,                        -- '1960s', '1970s', ..., '2020s'
    wedding_safe_score REAL,            -- 0.0-1.0 (thematic, NOT explicit)
    lyrics_flags TEXT,                  -- JSON: ["breakup","death","violence"]
    is_cringe INTEGER DEFAULT 0,        -- 1=permanently banned cheesy song
    is_must_play INTEGER DEFAULT 0,
    is_do_not_play INTEGER DEFAULT 0,
    is_rescue_track INTEGER DEFAULT 0,
    crowd_familiarity REAL,             -- 0.0-1.0
    wedding_category TEXT,              -- 'first_dance','floor_filler','dinner','cocktail'
    -- Timestamps
    analyzed_at REAL,
    created_at REAL DEFAULT (unixepoch()),
    updated_at REAL DEFAULT (unixepoch())
);

CREATE INDEX IF NOT EXISTS idx_tracks_bpm ON tracks(bpm);
CREATE INDEX IF NOT EXISTS idx_tracks_key ON tracks(key);
CREATE INDEX IF NOT EXISTS idx_tracks_energy ON tracks(energy);
CREATE INDEX IF NOT EXISTS idx_tracks_source ON tracks(source);
CREATE INDEX IF NOT EXISTS idx_tracks_isrc ON tracks(isrc);
CREATE INDEX IF NOT EXISTS idx_tracks_title_artist ON tracks(title, artist);

CREATE TABLE IF NOT EXISTS set_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    track_id INTEGER REFERENCES tracks(id),
    played_at REAL NOT NULL,
    deck TEXT,                          -- 'A' | 'B'
    transition_type TEXT,              -- 'bass_swap' | 'crossfade' | 'filter_sweep' | etc.
    crowd_energy_before REAL,
    crowd_energy_after REAL,
    crowd_energy_delta REAL,
    crowd_mood TEXT,
    preset_active TEXT,
    notes TEXT
);
"""


@dataclass
class TrackRecord:
    id: Optional[int] = None
    title: str = ""
    artist: str = ""
    isrc: Optional[str] = None
    duration_sec: Optional[float] = None
    source: str = "local"
    source_id: Optional[str] = None
    file_path: Optional[str] = None
    stream_url: Optional[str] = None
    stream_url_expires_at: Optional[float] = None
    artwork_url: Optional[str] = None
    bpm: Optional[float] = None
    key: Optional[str] = None
    key_raw: Optional[str] = None
    energy: Optional[float] = None
    loudness_lufs: Optional[float] = None
    intro_end_sec: Optional[float] = None
    outro_start_sec: Optional[float] = None
    first_vocal_sec: Optional[float] = None
    drop_points_json: Optional[str] = None
    beat_grid_json: Optional[str] = None
    phrase_grid_json: Optional[str] = None
    stems_dir: Optional[str] = None
    has_stems: int = 0
    genre: Optional[str] = None
    tags: Optional[str] = None
    play_count: int = 0
    last_played_at: Optional[float] = None
    crowd_response_avg: Optional[float] = None
    decade: Optional[str] = None
    wedding_safe_score: Optional[float] = None
    lyrics_flags: Optional[str] = None
    is_cringe: int = 0
    is_must_play: int = 0
    is_do_not_play: int = 0
    is_rescue_track: int = 0
    crowd_familiarity: Optional[float] = None
    wedding_category: Optional[str] = None
    analyzed_at: Optional[float] = None
    created_at: Optional[float] = None
    updated_at: Optional[float] = None

    @property
    def drop_points(self) -> list[float]:
        if self.drop_points_json:
            return json.loads(self.drop_points_json)
        return []

    @property
    def beat_grid(self) -> list[float]:
        if self.beat_grid_json:
            return json.loads(self.beat_grid_json)
        return []

    @property
    def phrase_grid(self) -> list[float]:
        if self.phrase_grid_json:
            return json.loads(self.phrase_grid_json)
        return []


class TrackDB:
    """Async SQLite database for track management."""

    def __init__(self, db_path: Path | str = DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    async def init(self) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript(SCHEMA)
            await db.commit()

    async def upsert_track(self, track: TrackRecord) -> int:
        """Insert or update a track. Returns the track ID."""
        data = asdict(track)
        data.pop("id")
        data.pop("created_at", None)
        data.pop("updated_at", None)

        async with aiosqlite.connect(self.db_path) as db:
            if track.id:
                sets = ", ".join(f"{k} = ?" for k in data)
                vals = list(data.values()) + [track.id]
                await db.execute(f"UPDATE tracks SET {sets}, updated_at = unixepoch() WHERE id = ?", vals)
                await db.commit()
                return track.id

            # Check for existing track by source+source_id or file_path
            if track.source_id and track.source != "local":
                row = await db.execute_fetchall(
                    "SELECT id FROM tracks WHERE source = ? AND source_id = ?",
                    (track.source, track.source_id),
                )
                if row:
                    track.id = row[0][0]
                    return await self.upsert_track(track)
            elif track.file_path:
                row = await db.execute_fetchall(
                    "SELECT id FROM tracks WHERE file_path = ?", (track.file_path,)
                )
                if row:
                    track.id = row[0][0]
                    return await self.upsert_track(track)

            cols = ", ".join(data.keys())
            placeholders = ", ".join("?" for _ in data)
            cursor = await db.execute(
                f"INSERT INTO tracks ({cols}) VALUES ({placeholders})", list(data.values())
            )
            await db.commit()
            return cursor.lastrowid  # type: ignore

    async def get_track(self, track_id: int) -> Optional[TrackRecord]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute("SELECT * FROM tracks WHERE id = ?", (track_id,))
            row = await cursor.fetchone()
            if row:
                return TrackRecord(**dict(row))
        return None

    async def search(
        self,
        query: Optional[str] = None,
        bpm_range: Optional[tuple[float, float]] = None,
        key: Optional[str] = None,
        energy_range: Optional[tuple[float, float]] = None,
        source: Optional[str] = None,
        genre: Optional[str] = None,
        limit: int = 20,
        exclude_ids: Optional[list[int]] = None,
    ) -> list[TrackRecord]:
        """Search tracks with filters."""
        conditions = []
        params: list = []

        if query:
            conditions.append("(title LIKE ? OR artist LIKE ?)")
            params.extend([f"%{query}%", f"%{query}%"])
        if bpm_range:
            conditions.append("bpm BETWEEN ? AND ?")
            params.extend(bpm_range)
        if key:
            conditions.append("key = ?")
            params.append(key)
        if energy_range:
            conditions.append("energy BETWEEN ? AND ?")
            params.extend(energy_range)
        if source:
            conditions.append("source = ?")
            params.append(source)
        if genre:
            conditions.append("genre LIKE ?")
            params.append(f"%{genre}%")
        if exclude_ids:
            placeholders = ", ".join("?" for _ in exclude_ids)
            conditions.append(f"id NOT IN ({placeholders})")
            params.extend(exclude_ids)

        where = " AND ".join(conditions) if conditions else "1=1"
        sql = f"SELECT * FROM tracks WHERE {where} AND bpm IS NOT NULL ORDER BY play_count DESC LIMIT ?"
        params.append(limit)

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(sql, params)
            rows = await cursor.fetchall()
            return [TrackRecord(**dict(row)) for row in rows]

    async def find_by_isrc(self, isrc: str) -> Optional[TrackRecord]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute("SELECT * FROM tracks WHERE isrc = ?", (isrc,))
            row = await cursor.fetchone()
            if row:
                return TrackRecord(**dict(row))
        return None

    async def find_by_title_artist(self, title: str, artist: str) -> Optional[TrackRecord]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT * FROM tracks WHERE LOWER(title) = LOWER(?) AND LOWER(artist) = LOWER(?)",
                (title, artist),
            )
            row = await cursor.fetchone()
            if row:
                return TrackRecord(**dict(row))
        return None

    async def log_play(
        self,
        track_id: int,
        deck: str,
        transition_type: str,
        crowd_energy_before: float,
        crowd_energy_after: float,
        crowd_mood: str,
        preset_active: str,
    ) -> None:
        """Log a track play to set history."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """INSERT INTO set_history
                   (track_id, played_at, deck, transition_type,
                    crowd_energy_before, crowd_energy_after, crowd_energy_delta,
                    crowd_mood, preset_active)
                   VALUES (?, unixepoch(), ?, ?, ?, ?, ?, ?, ?)""",
                (
                    track_id, deck, transition_type,
                    crowd_energy_before, crowd_energy_after,
                    crowd_energy_after - crowd_energy_before,
                    crowd_mood, preset_active,
                ),
            )
            await db.execute(
                "UPDATE tracks SET play_count = play_count + 1, last_played_at = unixepoch() WHERE id = ?",
                (track_id,),
            )
            await db.commit()


def init_db_sync(db_path: Path | str = DB_PATH) -> None:
    """Synchronous DB init for scripts."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA)
        conn.commit()
