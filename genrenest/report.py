"""Back up the cache and report what a scan did."""
import sqlite3
import time
from collections import Counter
from pathlib import Path

STATS = Counter()  # (source, "requests" or "errors") -> number


REVIEW_BELOW = 0.5  # same limit as in confidence.py


def backup(db_path: Path, keep: int = 5) -> None:
    """Copy the cache before a scan changes it. Keeps the newest copies."""
    if not db_path.exists():
        return
    folder = db_path.parent / "backups"
    folder.mkdir(exist_ok=True)
    source = sqlite3.connect(db_path)
    target = sqlite3.connect(folder / time.strftime("cache-%Y%m%d-%H%M%S.db"))
    try:
        source.backup(target)
    finally:
        source.close()
        target.close()
    for old in sorted(folder.glob("cache-*.db"))[:-keep]:
        old.unlink()


def source_lines() -> list[str]:
    lines = []
    for name in ("Deezer", "MusicBrainz", "iTunes"):
        errors = {kind: n for (source, kind), n in STATS.items()
                  if source == name and kind != "requests"}
        detail = ", ".join(f"{kind}: {n}" for kind, n in errors.items())
        lines.append(f"  {name}: {STATS[name, 'requests']} requests, "
                     f"{sum(errors.values())} errors" + (f" ({detail})" if detail else ""))
    return lines


def build_report(tracks, cache, playlists, counts, online, seconds, folder: Path) -> str:
    """Return the report text and save a copy in folder."""
    pending = review = confirmed = 0
    for track in tracks:
        row = cache.db.execute(
            "SELECT looked_up, confidence, source FROM tracks WHERE path = ?",
            (str(track.path),)
        ).fetchone()
        if row and row[1] is not None:
            review += 0 < row[1] < REVIEW_BELOW
            confirmed += (row[2] or "").startswith("tag+")
        # 2 = partly answered, 0 without a genre = not answered yet
        if row and (row[0] == 2 or (not row[0] and not track.genres)):
            pending += 1
    lines = [
        f"Files: {len(tracks)}   New or changed: {counts['new']}   "
        f"Read errors: {counts['errors']}",
        f"Online: {online['found']} found, {online['not_found']} not found, "
        f"{online['failed']} failed",
        f"Unknown: {playlists.get('Unknown', 0)}   Pending: {pending}",
        f"Needs review: {review}   Tags confirmed online: {confirmed}",
        f"Time: {seconds:.1f} s",
        "",
        "Requests per source",
        *source_lines(),
        "",
        "Songs per playlist",
        *(f"  {genre}: {number}" for genre, number in playlists.items()),
    ]
    text = "\n".join(lines)
    folder.mkdir(parents=True, exist_ok=True)
    name = time.strftime("scan-%Y%m%d-%H%M%S.txt")
    (folder / name).write_text(text + "\n", encoding="utf-8")
    return text
