#!/usr/bin/env python3
"""Download MP3s for the DJ library via yt-dlp.

Supports:
- Single YouTube URL
- YouTube playlist URL
- Search query (downloads top result)
- Batch file (one URL or search query per line)

Downloads to ~/Music/DJ/ with proper artist - title naming.
Automatically analyzes each track after download.

Usage:
    # Single track by URL
    python scripts/download_music.py "https://youtube.com/watch?v=..."

    # Search and download
    python scripts/download_music.py --search "Daft Punk Around The World"

    # Entire YouTube playlist
    python scripts/download_music.py "https://youtube.com/playlist?list=..."

    # Batch file (one query per line)
    python scripts/download_music.py --batch tracks.txt

    # Download a curated DJ starter pack
    python scripts/download_music.py --starter-pack
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger(__name__)

OUTPUT_DIR = Path.home() / "Music" / "DJ"

# yt-dlp output template: Artist - Title.mp3
OUTPUT_TEMPLATE = str(OUTPUT_DIR / "%(artist,uploader)s - %(title)s.%(ext)s")

# yt-dlp base args for MP3 download
YT_DLP_ARGS = [
    "yt-dlp",
    "--extract-audio",
    "--audio-format", "mp3",
    "--audio-quality", "0",          # Best quality
    "--embed-thumbnail",
    "--add-metadata",
    "--output", OUTPUT_TEMPLATE,
    "--no-playlist",                  # Single track by default
    "--quiet",
    "--progress",
]


def download_url(url: str, allow_playlist: bool = False) -> list[Path]:
    """Download a single URL or playlist. Returns list of downloaded file paths."""
    args = YT_DLP_ARGS.copy()

    if allow_playlist:
        args.remove("--no-playlist")

    # Print what's being downloaded
    args_with_print = args + ["--print", "after_move:filepath", url]

    logger.info(f"Downloading: {url}")
    result = subprocess.run(args_with_print, capture_output=True, text=True)

    if result.returncode != 0:
        logger.error(f"yt-dlp error: {result.stderr[:200]}")
        return []

    # Parse downloaded file paths from output
    paths = []
    for line in result.stdout.strip().split("\n"):
        line = line.strip()
        if line and Path(line).exists():
            paths.append(Path(line))
            logger.info(f"  Downloaded: {Path(line).name}")

    return paths


def download_search(query: str) -> list[Path]:
    """Search YouTube and download the top result."""
    args = YT_DLP_ARGS.copy()
    search_url = f"ytsearch1:{query}"

    args_with_print = args + ["--print", "after_move:filepath", search_url]

    logger.info(f"Searching & downloading: {query}")
    result = subprocess.run(args_with_print, capture_output=True, text=True)

    if result.returncode != 0:
        logger.error(f"yt-dlp error: {result.stderr[:200]}")
        return []

    paths = []
    for line in result.stdout.strip().split("\n"):
        line = line.strip()
        if line and Path(line).exists():
            paths.append(Path(line))
            logger.info(f"  Downloaded: {Path(line).name}")

    return paths


def download_batch(batch_file: str) -> list[Path]:
    """Download from a batch file (one URL or search query per line)."""
    batch_path = Path(batch_file)
    if not batch_path.exists():
        logger.error(f"Batch file not found: {batch_file}")
        return []

    all_paths = []
    lines = batch_path.read_text().strip().split("\n")

    for i, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue

        logger.info(f"[{i}/{len(lines)}] {line}")

        if line.startswith("http"):
            paths = download_url(line)
        else:
            paths = download_search(line)

        all_paths.extend(paths)

    return all_paths


async def analyze_downloads(paths: list[Path]):
    """Analyze all downloaded tracks."""
    if not paths:
        return

    logger.info(f"\nAnalyzing {len(paths)} downloaded tracks...")

    from analyzer.db import TrackDB, TrackRecord
    from analyzer.pipeline import analyze_track
    from analyzer.structure import analyze_structure
    import librosa

    db = TrackDB()
    await db.init()

    for i, path in enumerate(paths, 1):
        try:
            logger.info(f"  [{i}/{len(paths)}] Analyzing: {path.name}")

            y, sr = librosa.load(str(path), sr=44100, mono=True)
            analysis = analyze_track(y=y, sr=sr)
            structure = analyze_structure(y=y, sr=sr)

            # Parse artist - title from filename
            stem = path.stem
            if " - " in stem:
                artist, title = stem.split(" - ", 1)
            else:
                artist = "Unknown"
                title = stem

            record = TrackRecord(
                title=title.strip(),
                artist=artist.strip(),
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
                f"    BPM={analysis['bpm']} Key={analysis['key']} "
                f"Energy={analysis['energy']:.2f} LUFS={analysis['loudness_lufs']:.1f}"
            )
        except Exception as e:
            logger.error(f"    Failed to analyze: {e}")


# --- Starter Pack: curated DJ tracks ---
STARTER_PACK = [
    # House / Dance
    "Daft Punk Around The World",
    "Disclosure Latch",
    "Duke Dumont Ocean Drive",
    "Rüfüs Du Sol Innerbloom",
    "Bicep Glue",
    # Hip-Hop / R&B
    "Kanye West Stronger",
    "Drake One Dance",
    "The Weeknd Blinding Lights",
    "Doja Cat Say So",
    "Tyler The Creator See You Again",
    # Pop / Dance-Pop
    "Dua Lipa Don't Start Now",
    "Mark Ronson Uptown Funk",
    "Calvin Harris Summer",
    "Pharrell Williams Happy",
    "Lizzo Juice",
    # Afrobeats / Latin
    "Burna Boy Last Last",
    "Wizkid Essence",
    "Bad Bunny Titi Me Pregunto",
    "J Balvin Mi Gente",
    "Rosalia Malamente",
]


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    parser = argparse.ArgumentParser(description="Download MP3s for CrowdSync DJ library")
    parser.add_argument("url", nargs="?", help="YouTube URL to download")
    parser.add_argument("--search", "-s", help="Search query to download")
    parser.add_argument("--batch", "-b", help="Batch file (one URL/query per line)")
    parser.add_argument("--playlist", "-p", action="store_true", help="Allow playlist download")
    parser.add_argument("--starter-pack", action="store_true", help="Download a curated starter pack of 20 DJ tracks")
    parser.add_argument("--no-analyze", action="store_true", help="Skip analysis after download")
    args = parser.parse_args()

    paths: list[Path] = []

    if args.starter_pack:
        logger.info(f"Downloading DJ Starter Pack ({len(STARTER_PACK)} tracks)...")
        for i, query in enumerate(STARTER_PACK, 1):
            logger.info(f"\n[{i}/{len(STARTER_PACK)}]")
            paths.extend(download_search(query))

    elif args.batch:
        paths = download_batch(args.batch)

    elif args.search:
        paths = download_search(args.search)

    elif args.url:
        paths = download_url(args.url, allow_playlist=args.playlist)

    else:
        parser.print_help()
        return

    logger.info(f"\nDownloaded {len(paths)} tracks to {OUTPUT_DIR}")

    # Analyze
    if not args.no_analyze and paths:
        asyncio.run(analyze_downloads(paths))
        logger.info(f"\nDone! {len(paths)} tracks downloaded and analyzed.")
        logger.info(f"Library: {OUTPUT_DIR}")
    elif paths:
        logger.info("Skipping analysis (use analyze_library.py to analyze later)")


if __name__ == "__main__":
    main()
