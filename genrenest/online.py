"""Fill in missing genres, asking each source in turn."""
import json
import queue
import sys
import threading
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path

from genrenest.confidence import combine
from genrenest.genres import Tree
from genrenest.library import Cache, default_db_path, scan
from genrenest.scanner import Track
from genrenest.sources import base
from genrenest.sources.deezer import Deezer
from genrenest.sources.itunes import ITunes
from genrenest.sources.musicbrainz import MusicBrainz

RECHECK_AFTER = 30 * 24 * 3600  # ask again about "not found" after 30 days
OFFLINE_LIMIT = 300  # seconds to wait for the connection before giving up
EXTRA_TIME = 60  # most seconds a scan waits for MusicBrainz alone


class Lookup:
    """Deezer first (fast), then iTunes. MusicBrainz last: often busy."""

    def __init__(self, cache: Cache):
        self.cache = cache
        self.musicbrainz = MusicBrainz()
        self.sources = [Deezer(), ITunes(), self.musicbrainz]

    def missed(self, track: Track, name: str) -> bool:
        row = self.cache.db.execute(
            "SELECT at FROM misses WHERE path = ? AND source = ?",
            (str(track.path), name)).fetchone()
        return bool(row) and time.time() - row[0] < RECHECK_AFTER

    def due(self, track: Track) -> bool:
        return not all(self.missed(track, s.name) for s in self.sources)

    def next_source(self, track: Track, start: int):
        for index in range(start, len(self.sources)):
            if not self.missed(track, self.sources[index].name):
                return index
        return None


def work(source, jobs: queue.Queue, replies: queue.Queue) -> None:
    """Thread for one source: network only, one request at a time."""
    while (job := jobs.get()) is not None:
        track = job[0]
        try:
            base.wait(max(0.0, source.paused_until - time.monotonic()))
            found = source.find(track)
            replies.put((source, job, found, None))
        except base.SourceError as exc:
            replies.put((source, job, [], exc.kind))
        except Exception as exc:  # an odd reply must not end the thread
            base.log_error(source.name, f"{type(exc).__name__}: {exc}")
            replies.put((source, job, [], "bad"))


def state_of(track: Track, cache: Cache):
    row = cache.db.execute(
        "SELECT looked_up FROM tracks WHERE path = ?", (str(track.path),)).fetchone()
    return row[0] if row else None


def answered(tracks: list[Track], cache: Cache) -> list[Track]:
    """Songs ready for playlists. Without a genre, guess from the artist's other
    songs, then the folder name. Still unanswered songs are left out."""
    tree = Tree(default_db_path().parent / "genres.json")
    votes: dict[str, Counter] = {}
    for track in tracks:
        if track.artist and track.genres:
            votes.setdefault(track.artist.casefold(), Counter())[track.genres[0]] += 1
    ready = []
    for track in tracks:
        guess = None
        if not track.genres and not track.manual:
            usual = votes.get(track.artist.casefold())
            if usual and usual.most_common(1)[0][1] >= 2:  # two songs or more
                guess = usual.most_common(1)[0][0]
            guess = guess or tree.known(track.path.parent.name)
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
    """Check songs online with all sources working side by side."""
    client = client or Lookup(cache)
    status = status or print
    tree = Tree(default_db_path().parent / "genres.json")
    first = client.sources[0]
    todo, tagged = [], set()  # tagged: songs whose own genre tag gets checked
    for track in tracks:
        state = state_of(track, cache)
        if track.manual:
            continue
        if state == 0 and track.genres:
            if not client.missed(track, first.name):
                todo.append(track)
                tagged.add(track.path)
        elif state == 2 or (state is not None and not track.genres and client.due(track)):
            todo.append(track)
    todo.sort(key=lambda t: (bool(t.genres), t.artist.casefold()))
    todo = todo[:limit]

    jobs = [queue.Queue() for _ in client.sources]
    replies = queue.Queue()
    threads = [threading.Thread(target=work, args=(s, q, replies), daemon=True)
               for s, q in zip(client.sources, jobs)]
    for thread in threads:
        thread.start()

    results, total = {}, len(todo)

    def finish(track, genres, result, source=""):
        results[track.path] = result
        if result != "failed":
            tag = track.genres if track.path in tagged else []
            track.genres, origin, score = combine(tag, genres, source, tree)
            cache.db.execute(
                "UPDATE tracks SET genres = ?, looked_up = 1, source = ?, "
                "confidence = ? WHERE path = ?",
                (json.dumps(track.genres), origin, score, str(track.path)))
        cache.save()
        if progress:
            progress(len(results), total, track, ", ".join(genres) or result)

    fast = [s for s in client.sources if s is not client.musicbrainz]
    waiting_for = {t.path for t in todo}  # not yet through the fast sources

    def route(track, start, tries, failed):
        """Send to the next source. A job is (track, tries, failed)."""
        index = client.next_source(track, start)
        if index is not None:
            jobs[index].put((track, tries, failed))
        elif failed and tries == 0 and client.next_source(track, 0) is not None:
            waiting_for.add(track.path)
            route(track, 0, 1, False)  # one more round, at the back of the queue
        else:
            finish(track, [], "failed" if failed else "not_found")

    if progress and todo:
        progress(0, total, None, "")
    for track in todo:
        route(track, 0, 0, False)

    deadline = None
    while len(results) < total and not base.STOP.is_set():
        if not waiting_for - results.keys():
            deadline = deadline or time.monotonic() + EXTRA_TIME
            if time.monotonic() > deadline:
                break
        try:
            source, job, genres, error = replies.get(timeout=0.5)
        except queue.Empty:
            continue
        track, tries, failed = job
        index = client.sources.index(source)
        if error == "stopped":
            continue
        if source is client.musicbrainz:
            waiting_for.discard(track.path)
        elif error == "offline":
            if wait_for_connection(status):
                jobs[index].put(job)
            else:
                status("No connection. The rest will be tried next time.")
                base.STOP.set()
        elif genres:
            finish(track, genres, "found", source.name)
        else:
            if not error:
                cache.db.execute(
                    "INSERT OR REPLACE INTO misses VALUES (?, ?, ?)",
                    (str(track.path), source.name, time.time()))
                cache.save()
            if track.path in tagged:  # one check is enough, the tag stays
                finish(track, [], "failed" if error else "not_found")
                continue
            if source is fast[-1]:
                waiting_for.discard(track.path)
            # MusicBrainz being busy does not make a song 'pending'
            failed = failed or (bool(error) and source is not client.musicbrainz)
            route(track, index + 1, tries, failed)

    # out of time: Deezer and iTunes had no match; MusicBrainz is asked next scan
    if not base.STOP.is_set():
        for track in todo:
            if track.path not in results:
                answered_no = all(client.missed(track, s.name) for s in fast)
                finish(track, [], "not_found" if answered_no else "failed")

    for waiting in jobs:  # drop unsent work, then let the threads end
        while not waiting.empty():
            waiting.get()
        waiting.put(None)
    for thread in threads:
        thread.join(timeout=1)

    values = list(results.values())
    return {"found": values.count("found") + values.count("partial"),
            "not_found": values.count("not_found"),
            "failed": values.count("failed")}


def show(number, total, track, result):
    if track is None:
        return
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
