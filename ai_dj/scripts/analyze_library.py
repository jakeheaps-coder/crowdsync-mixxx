#!/usr/bin/env python3
"""Batch analyze local music library.

Scans a directory of audio files, analyzes each one (BPM, key, energy,
loudness, structure), and stores results in the SQLite database.

Usage:
    python scripts/analyze_library.py [--path ~/Music/DJ] [--workers 4]
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from analyzer.db import TrackDB, TrackRecord, init_db_sync
from analyzer.pipeline import analyze_track
from analyzer.structure import analyze_structure
from sources.local import AUDIO_EXTENSIONS

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger(__name__)


async def analyze_file(db: TrackDB, path: Path, sr: int = 44100) -> bool:
    """Analyze a single audio file and store results."""
    import librosa

    try:
        # Load audio
        y, _ = librosa.load(str(path), sr=sr, mono=True)

        # Full analysis
        analysis = analyze_track(y=y, sr=sr)

        # Structure analysis
        structure = analyze_structure(y=y, sr=sr)

        # Get title/artist from filename or tags
        title = path.stem
        artist = path.parent.name

        try:
            import mutagen
            tags = mutagen.File(str(path), easy=True)
            if tags:
                title = tags.get("title", [title])[0]
                artist = tags.get("artist", [artist])[0]
        except Exception:
            pass

        # Build record
        record = TrackRecord(
            title=title,
            artist=artist,
            source="local",
            file_path=str(path),
            bpm=analysis["bpm"],
            key=analysis["key"],
            key_raw=analysis["key_raw"],
            energy=analysis["energy"],
            loudness_lufs=analysis["loudness_lufs"],
            duration_sec=analysis["duration_sec"],
            beat_grid_json=analysis["beat_grid_json"],
            phrase_grid_json=analysis["phrase_grid_json"],
            intro_end_sec=structure.get("intro_end_sec"),
            outro_start_sec=structure.get("outro_start_sec"),
            first_vocal_sec=structure.get("first_vocal_sec"),
            drop_points_json=structure.get("drop_points_json"),
            analyzed_at=analysis["analyzed_at"],
        )

        await db.upsert_track(record)
        logger.info(
            f"  {artist} - {title} | "
            f"BPM={analysis['bpm']} Key={analysis['key']} "
            f"Energy={analysis['energy']:.2f} LUFS={analysis['loudness_lufs']:.1f} "
            f"({analysis['_analysis_time_sec']:.1f}s)"
        )
        return True

    except Exception as e:
        logger.error(f"  Failed: {path.name} — {e}")
        return False


async def main(library_path: str, workers: int = 4):
    start = time.time()

    path = Path(library_path).expanduser()
    if not path.exists():
        logger.error(f"Path does not exist: {path}")
        return

    # Find audio files
    files = [f for f in path.rglob("*") if f.suffix.lower() in AUDIO_EXTENSIONS and f.is_file()]
    logger.info(f"Found {len(files)} audio files in {path}")

    if not files:
        return

    # Initialize DB
    db = TrackDB()
    await db.init()

    # Analyze files (sequentially for now — parallel causes librosa issues)
    success = 0
    failed = 0

    for i, f in enumerate(files, 1):
        logger.info(f"[{i}/{len(files)}] {f.name}")
        if await analyze_file(db, f):
            success += 1
        else:
            failed += 1

    elapsed = time.time() - start
    logger.info(
        f"\nDone! {success} analyzed, {failed} failed "
        f"({elapsed:.0f}s total, {elapsed/max(1,success):.1f}s/track)"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Analyze local music library")
    parser.add_argument("--path", default="~/Music/DJ", help="Path to music library")
    parser.add_argument("--workers", type=int, default=4, help="Parallel workers (unused currently)")
    args = parser.parse_args()

    asyncio.run(main(args.path, args.workers))
