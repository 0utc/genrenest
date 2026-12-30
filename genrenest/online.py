"""Fill in missing genres from iTunes and MusicBrainz (both free, no account)."""
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import replace
from difflib import SequenceMatcher
from pathlib import Path

from genrenest.library import Cache, default_db_path, scan
from genrenest.report import STATS
from genrenest.scanner import JUNK_GENRES, Track

API = "https://musicbrainz.org/ws/2/"
USER_AGENT = "GenreNest/0.1.0 ( https://github.com/0utc/genrenest )"
DELAY = 1.5  # MusicBrainz allows about one request per second
ITUNES_API = "https://itunes.apple.com/search?"
ITUNES_DELAY = 3.1  # about 20 requests per minute


def fetch(source: str, request) -> dict:
    """Send one request and count it, and any failure, for the report."""
    STATS[source, "requests"] += 1
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)
    except (OSError, ValueError):
        STATS[source, "errors"] += 1
        raise


class MusicBrainz:
    def __init__(self):
        self.last_request = 0.0
        self.artist_genres: dict[str, list[str]] = {}

    def get(self, endpoint: str, **params) -> dict:
        params["fmt"] = "json"
        url = API + endpoint + "?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        for attempt in range(4):
            time.sleep(max(0.0, self.last_request + DELAY - time.monotonic()))
            self.last_request = time.monotonic()
            try:
                return fetch("MusicBrainz", request)
            except urllib.error.HTTPError as exc:
                if exc.code != 503 or attempt == 3:  # 503 = server busy
                    raise
                time.sleep(2 ** (attempt + 1))

    def genres_of_artist(self, name: str) -> list[str]:
        key = normalise(name)
        if key not in self.artist_genres:
            found = self.get("artist", query=f'artist:"{escape(name)}"', limit=5)
            genres = []
            for artist in found.get("artists", []):
                if similar(name, artist.get("name", "")):
                    genres = top_genres(self.get(f"artist/{artist['id']}", inc="genres"))
                    break
            self.artist_genres[key] = genres
        return self.artist_genres[key]

    def find_genres(self, track: Track) -> list[str]:
        """Return up to 3 genres, or [] if there is no confident match."""
        for artist, title in guesses(track.artist, track.title):
            query = f'recording:"{escape(title)}" AND artist:"{escape(artist)}"'
            found = self.get("recording", query=query, limit=10)
            guess = replace(track, artist=artist, title=title)
            match = best_match(guess, found.get("recordings", []))
            if match:
                break
        else:
            return []
        genres = top_genres(self.get(f"recording/{match['id']}", inc="genres"))
        if genres:
            return genres
        # Many songs have no genre of their own: use the main artist's.
        artist_id = match["artist-credit"][0]["artist"]["id"]
        if artist_id not in self.artist_genres:
            artist = self.get(f"artist/{artist_id}", inc="genres")
            self.artist_genres[artist_id] = top_genres(artist)
        return self.artist_genres[artist_id]


def clean(title: str) -> str:
    """Drop extras such as '(Instrumental)' or '[Track 05]' before searching."""
    return " ".join(re.sub(r"[\(\[].*?[\)\]]", " ", title).split())


def guesses(artist: str, title: str) -> list[tuple[str, str]]:
    """Possible (artist, title) pairs. The artist tag is often a channel name."""
    pairs = []
    if artist:
        pairs.append((artist, clean(title)))
        pairs.append((artist.split(",")[0].strip(), clean(title)))
    parts = re.split(r"\s+[-–—]\s+", title, maxsplit=1)
    if len(parts) == 2:  # 'Game OST / Composer - Song' inside the title
        inner = re.split(r"[/|]", parts[0])[-1].strip()
        pairs.append((inner, clean(parts[1])))
    return list(dict.fromkeys(p for p in pairs if p[0] and p[1]))


class ITunes:
    def __init__(self):
        self.last_request = 0.0

    def get(self, term: str) -> dict:
        params = {"term": term, "media": "music", "entity": "song", "limit": 15}
        url = ITUNES_API + urllib.parse.urlencode(params)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        time.sleep(max(0.0, self.last_request + ITUNES_DELAY - time.monotonic()))
        self.last_request = time.monotonic()
        return fetch("iTunes", request)

    def find_genres(self, track: Track) -> list[str]:
        for artist, title in guesses(track.artist, track.title):
            songs = []
            for song in self.get(f"{artist} {title}").get("results", []):
                name = song.get("artistName", "")
                names = [name, *re.split(r"\s*[,&]\s*", name)]
                songs.append({
                    "title": song.get("trackName", ""),
                    "length": song.get("trackTimeMillis"),
                    "artist-credit": [{"name": n} for n in names],
                    "releases": [{"title": song.get("collectionName", "")}],
                    "genre": song.get("primaryGenreName", ""),
                })
            guess = replace(track, artist=artist, title=title)
            matches = [song for song in songs if best_match(guess, [song])]
            # Compilations can carry odd genres, so let all matches vote.
            votes = Counter(
                "Soundtrack" if m["genre"] == "Original Score" else m["genre"]
                for m in matches if m["genre"].lower() not in JUNK_GENRES | {""}
            )
            if votes:
                return [votes.most_common(1)[0][0]]
        return []


class Lookup:
    """iTunes first (one request). MusicBrainz fills gaps and adds detail."""

    def __init__(self, itunes=None, musicbrainz=None):
        self.itunes = itunes or ITunes()
        self.musicbrainz = musicbrainz or MusicBrainz()
        self.failures = Counter()
        self.blocked_until = {}
        self.partial = False  # True when extra detail could not be fetched

    def ask(self, source, method, argument) -> list[str]:
        name = type(source).__name__
        time.sleep(max(0.0, self.blocked_until.get(name, 0) - time.monotonic()))
        try:
            result = method(argument)
        except (OSError, ValueError):
            self.failures[name] += 1
            if self.failures[name] >= 3:
                self.blocked_until[name] = time.monotonic() + 60
                self.failures[name] = 0
            raise
        self.failures[name] = 0
        return result

    def find_genres(self, track: Track) -> list[str]:
        error = None
        genres = []
        self.partial = False
        try:
            genres = self.ask(self.itunes, self.itunes.find_genres, track)
        except (OSError, ValueError) as exc:
            error = exc
        try:
            if not genres:
                genres = self.ask(self.musicbrainz, self.musicbrainz.find_genres, track)
            elif genres == ["Soundtrack"]:  # too broad: add the composer's style
                name = guesses(track.artist, track.title)[-1][0]
                extra = self.ask(self.musicbrainz, self.musicbrainz.genres_of_artist, name)
                genres += [g for g in extra if g.lower() != "soundtrack"][:2]
        except (OSError, ValueError) as exc:
            error = exc
            self.partial = bool(genres)
        if not genres and error:
            raise error  # not every source answered, so retry next time
        return genres


def escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def normalise(text: str) -> str:
    """Lowercase, without accents, '(...)' extras, 'feat.' or punctuation."""
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[\(\[].*?[\)\]]|\b(feat|ft)\b\.?.*", " ", text)
    return " ".join(re.findall(r"\w+", text))


def similar(a: str, b: str) -> bool:
    a, b = normalise(a), normalise(b)
    return bool(a and b) and SequenceMatcher(None, a, b).ratio() >= 0.85


def best_match(track: Track, recordings: list[dict]) -> dict | None:
    candidates = []
    for rec in recordings:
        credits = rec.get("artist-credit", [])
        names = [c.get("name", "") for c in credits]
        names.append("".join(c.get("name", "") + c.get("joinphrase", "") for c in credits))
        if not credits or not similar(track.title, rec.get("title", "")):
            continue
        if not any(similar(track.artist, name) for name in names):
            continue
        length = rec.get("length")  # milliseconds, sometimes missing
        gap = abs(length / 1000 - track.duration) if length and track.duration else None
        if gap is not None and gap > 10:
            continue
        same_album = any(similar(track.album, r.get("title", ""))
                         for r in rec.get("releases", []))
        rank = (same_album, gap is not None, -(gap or 0), int(rec.get("score", 0)))
        candidates.append((rank, rec))
    return max(candidates, key=lambda c: c[0])[1] if candidates else None


def top_genres(entity: dict) -> list[str]:
    genres = sorted(entity.get("genres", []), key=lambda g: -g.get("count", 0))
    return [g["name"] for g in genres if g.get("count", 0) > 0][:3]


def lookup_missing(tracks: list[Track], cache: Cache, client=None,
                   limit=None, progress=None) -> dict:
    """Look up tracks with no genre that have not been searched yet."""
    client = client or Lookup()
    pending = []
    for track in tracks:
        row = cache.db.execute(
            "SELECT looked_up FROM tracks WHERE path = ?", (str(track.path),)
        ).fetchone()
        if row and (row[0] == 2 or (not row[0] and not track.genres)):
            pending.append(track)
    if limit is not None:
        pending = pending[:limit]

    counts = {"found": 0, "not_found": 0, "failed": 0}
    failures_in_a_row = 0
    for number, track in enumerate(pending, 1):
        try:
            genres = client.find_genres(track)
        except (OSError, ValueError) as exc:  # network or bad reply: retry later
            counts["failed"] += 1
            failures_in_a_row += 1
            if progress:
                progress(number, len(pending), track, f"error: {exc}")
            if failures_in_a_row == 5:
                break  # probably offline
            continue
        failures_in_a_row = 0
        track.genres = genres or track.genres
        state = 2 if getattr(client, "partial", False) else 1  # 2 = retry later
        cache.db.execute(
            "UPDATE tracks SET genres = ?, looked_up = ? WHERE path = ?",
            (json.dumps(track.genres), state, str(track.path)),
        )
        cache.save()
        counts["found" if genres else "not_found"] += 1
        if progress:
            progress(number, len(pending), track, ", ".join(genres) or "not found")
    return counts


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
