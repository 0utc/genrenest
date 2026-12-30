"""Incremental scan: remember processed files in a small SQLite database."""
import json
import sqlite3
import sys
from pathlib import Path

from genrenest.scanner import Track, find_audio_files, read_track


def default_db_path() -> Path:
    # Next to the .exe when packaged, otherwise in the project folder.
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).parent
    else:
        base = Path(__file__).resolve().parent.parent
    return base / "data" / "cache.db"


class Cache:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(db_path)
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS tracks (
                path TEXT PRIMARY KEY,
                size INTEGER, mtime INTEGER,
                title TEXT, artist TEXT, album TEXT,
                genres TEXT, duration REAL,
                looked_up INTEGER DEFAULT 0
            )"""
        )
        # columns added after v0.2.0; older caches get them here
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(tracks)")}
        for name, kind in (("source", "TEXT"), ("confidence", "REAL")):
            if name not in columns:
                self.db.execute(f"ALTER TABLE tracks ADD COLUMN {name} {kind}")
        # when a source last answered "no match" for a song
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS misses "
            "(path TEXT, source TEXT, at REAL, PRIMARY KEY (path, source))"
        )

    def get(self, path: Path, size: int, mtime: int) -> Track | None:
        """Return the cached track only if the file has not changed."""
        row = self.db.execute(
            "SELECT title, artist, album, genres, duration, source FROM tracks "
            "WHERE path = ? AND size = ? AND mtime = ?",
            (str(path), size, mtime),
        ).fetchone()
        if row is None:
            return None
        title, artist, album, genres, duration, source = row
        return Track(path, title, artist, album, json.loads(genres), duration,
                     manual=source == "manual")

    def put(self, track: Track, size: int, mtime: int) -> None:
        # a new or changed file may match now
        self.db.execute("DELETE FROM misses WHERE path = ?", (str(track.path),))
        # the user's own choice survives even if the file changes
        chosen = self.db.execute(
            "SELECT genres FROM tracks WHERE path = ? AND source = 'manual'",
            (str(track.path),)).fetchone()
        if chosen:
            track.genres, track.manual = json.loads(chosen[0]), True
        self.db.execute(
            "INSERT OR REPLACE INTO tracks "
            "(path, size, mtime, title, artist, album, genres, duration) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (str(track.path), size, mtime, track.title, track.artist,
             track.album, json.dumps(track.genres), track.duration),
        )
        if chosen:
            self.db.execute(
                "UPDATE tracks SET source = 'manual', confidence = 1, looked_up = 1 "
                "WHERE path = ?", (str(track.path),))

    def save(self) -> None:
        self.db.commit()

    def close(self) -> None:
        self.db.commit()
        self.db.close()


def scan(root: Path, cache: Cache, progress=None):
    """Return (tracks currently in root, counts of new/unchanged/errors)."""
    tracks = []
    counts = {"new": 0, "unchanged": 0, "errors": 0}
    for path in find_audio_files(root.resolve()):
        try:
            info = path.stat()
        except OSError:
            counts["errors"] += 1
            continue
        track = cache.get(path, info.st_size, info.st_mtime_ns)
        if track:
            counts["unchanged"] += 1
        else:
            track = read_track(path)
            if track.error:
                counts["errors"] += 1  # not cached, so it is retried next time
            else:
                cache.put(track, info.st_size, info.st_mtime_ns)
                counts["new"] += 1
                if counts["new"] % 100 == 0:
                    cache.save()  # keep progress if the scan is interrupted
        tracks.append(track)
        if progress:
            progress(len(tracks), track)
    cache.save()
    return tracks, counts


def main() -> None:
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        sys.exit('Usage: python -m genrenest.library "path\\to\\music"')
    cache = Cache(default_db_path())
    tracks, counts = scan(Path(sys.argv[1]), cache)
    cache.close()
    print(f"Files: {len(tracks)}  New or changed: {counts['new']}  "
          f"Unchanged: {counts['unchanged']}  Errors: {counts['errors']}")


if __name__ == "__main__":
    main()
