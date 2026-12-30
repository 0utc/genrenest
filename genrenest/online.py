"""Fill in missing genres, asking each source in turn."""
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

from genrenest.genres import Tree
from genrenest.library import Cache, default_db_path, scan
from genrenest.matching import guesses
from genrenest.scanner import Track
from genrenest.sources import base
from genrenest.sources.itunes import ITunes
from genrenest.sources.musicbrainz import MusicBrainz

RECHECK_AFTER = 30 * 24 * 3600  # ask again about "not found" after 30 days
OFFLINE_LIMIT = 300  # seconds to wait for the connection before giving up


class Lookup:
    """iTunes first (one request). MusicBrainz fills gaps and adds detail."""

    def __init__(self, cache: Cache):
        self.cache = cache
        self.itunes = ITunes()
        self.musicbrainz = MusicBrainz()
        self.sources = [self.itunes, self.musicbrainz]

    def missed(self, track: Track, name: str) -> bool:
        row = self.cache.db.execute(
            "SELECT at FROM misses WHERE path = ? AND source = ?",
            (str(track.path), name)).fetchone()
        return bool(row) and time.time() - row[0] < RECHECK_AFTER

    def due(self, track: Track) -> bool:
        return not all(self.missed(track, s.name) for s in self.sources)

    def find(self, track: Track) -> tuple[list[str], str]:
        """Return (genres, 'found' | 'partial' | 'not_found' | 'failed' | 'offline')."""
        genres, failed = [], False
        for source in self.sources:
            if self.missed(track, source.name):
                continue
            try:
                genres = source.find(track)
            except base.SourceError as exc:
                if exc.kind in ("offline", "stopped"):
                    return [], exc.kind
                failed = True
                continue
            if genres:
                break
            self.cache.db.execute(
                "INSERT OR REPLACE INTO misses VALUES (?, ?, ?)",
                (str(track.path), source.name, time.time()))
        if not genres:
            return [], "failed" if failed else "not_found"
        if genres == ["Soundtrack"]:  # too broad: add the composer's style
            try:
                name = guesses(track.artist, track.title)[-1][0]
                extra = self.musicbrainz.genres_of_artist(name)
                genres += [g for g in extra if g.lower() != "soundtrack"][:2]
            except base.SourceError:
                return genres, "partial"
        return genres, "found"

    def pause_left(self) -> float:
        return max(0.0, *(s.paused_until - time.monotonic() for s in self.sources))


def state_of(track: Track, cache: Cache):
    row = cache.db.execute(
        "SELECT looked_up FROM tracks WHERE path = ?", (str(track.path),)).fetchone()
    return row[0] if row else None


def answered(tracks: list[Track], cache: Cache) -> list[Track]:
    """Songs ready for playlists. A folder such as 'Rock' is a first guess;
    songs with no clue and no answer yet are left out, not called 'Unknown'."""
    tree = Tree(default_db_path().parent / "genres.json")
    ready = []
    for track in tracks:
        guess = None if track.genres else tree.known(track.path.parent.name)
        if guess:
            ready.append(replace(track, genres=[guess]))
        elif track.genres or state_of(track, cache) != 0:
            ready.append(track)
    return ready


def wait_for_connection(status) -> bool:
    started = time.monotonic()
    while time.monotonic() - started < OFFLINE_LIMIT:
        status("Waiting for connection...")
        if base.STOP.wait(10):
            return False
        if base.online():
            return True
    return False


def lookup_missing(tracks: list[Track], cache: Cache, client=None,
                   limit=None, progress=None, status=None) -> dict:
    """Check songs online, those without a genre first. Failed ones are retried."""
    client = client or Lookup(cache)
    status = status or print
    queue = []
    for track in tracks:
        state = state_of(track, cache)
        if state == 2 or (state is not None and not track.genres and client.due(track)):
            queue.append(track)
    # no genre first; same artist together, so artist answers are reused
    queue.sort(key=lambda t: (bool(t.genres), t.artist.casefold()))
    queue = queue[:limit]

    results = {}  # path -> last result
    for attempt in (1, 2):
        retry = []
        for number, track in enumerate(queue, 1):
            if base.STOP.is_set():
                break
            genres, result = client.find(track)
            while result == "offline" and wait_for_connection(status):
                genres, result = client.find(track)
            if result == "offline":
                status("No connection. The rest will be tried next time.")
                retry = []
                break
            if result == "stopped":
                break
            results[track.path] = result
            if result == "failed":
                retry.append(track)
            else:
                track.genres = genres or track.genres
                cache.db.execute(
                    "UPDATE tracks SET genres = ?, looked_up = ? WHERE path = ?",
                    (json.dumps(track.genres), 2 if result == "partial" else 1,
                     str(track.path)))
            cache.save()
            if progress:
                progress(number, len(queue), track, ", ".join(genres) or result)
        if attempt == 2 or not retry or base.STOP.is_set():
            break
        status(f"Retrying {len(retry)} songs...")
        if base.STOP.wait(min(client.pause_left(), 120)):
            break
        queue = retry

    values = list(results.values())
    return {"found": values.count("found") + values.count("partial"),
            "not_found": values.count("not_found"),
            "failed": values.count("failed")}


def show(number, total, track, result):
    print(f"[{number}/{total}] {track.artist or '?'} - {track.title}: {result}")


def main() -> None:
    args = sys.argv[1:]
    if not args or not Path(args[0]).is_dir():
        sys.exit('Usage: python -m genrenest.online "path\\to\\music" [limit]')
    limit = int(args[1]) if len(args) > 1 else None
    cache = Cache(default_db_path())
    tracks, _ = scan(Path(args[0]), cache)
    counts = lookup_missing(tracks, cache, limit=limit, progress=show)
    cache.close()
    print(f"Found: {counts['found']}  Not found: {counts['not_found']}  "
          f"Failed: {counts['failed']}")


if __name__ == "__main__":
    main()
