"""Deezer: fast first pass. Genres belong to the album, so they are broad."""
import urllib.error
import urllib.parse
from dataclasses import replace

from genrenest.matching import best_match, guesses
from genrenest.scanner import Track
from genrenest.sources.base import Source

API = "https://api.deezer.com/"
NAMES = {  # Deezer label: name in the genre tree
    "Rap/Hip Hop": "Hip Hop", "Films/Games": "Soundtrack", "Electro": "Electronic",
    "Soul & Funk": "Soul", "African Music": "African", "Arabic Music": "Arabic",
    "Latin Music": "Latin", "Asian Music": "World",
}
BODY_CODES = {4: 429, 700: 503}  # quota reached, service busy


class Deezer(Source):
    name = "Deezer"
    delay = 0.12  # limit is 50 requests per 5 seconds

    def __init__(self):
        super().__init__()
        self.albums: dict[int, list[str]] = {}

    def check(self, url: str, reply: dict) -> None:
        """Deezer reports errors inside a successful reply."""
        error = reply.get("error")
        if error and error.get("code") != 800:  # 800 = no data
            status = BODY_CODES.get(error.get("code"), 400)
            raise urllib.error.HTTPError(
                url, status, "Deezer error", {"Retry-After": "5"}, None)

    def album_genres(self, album_id: int) -> list[str]:
        if album_id not in self.albums:
            reply = self.fetch(f"{API}album/{album_id}")
            names = [g.get("name", "") for g in reply.get("genres", {}).get("data", [])]
            self.albums[album_id] = [NAMES.get(n, n) for n in names if n][:2]
        return self.albums[album_id]

    def find(self, track: Track) -> list[str]:
        for artist, title in guesses(track.artist, track.title):
            query = 'artist:"{}" track:"{}"'.format(
                artist.replace('"', " "), title.replace('"', " "))
            reply = self.fetch(API + "search?" + urllib.parse.urlencode(
                {"q": query, "limit": 10}))
            songs = [{
                "title": s.get("title", ""),
                "length": (s.get("duration") or 0) * 1000,
                "artist-credit": [{"name": s.get("artist", {}).get("name", "")}],
                "releases": [{"title": s.get("album", {}).get("title", "")}],
                "album_id": s.get("album", {}).get("id"),
            } for s in reply.get("data", [])]
            match = best_match(replace(track, artist=artist, title=title), songs)
            if match and match["album_id"]:
                return self.album_genres(match["album_id"])
        return []
