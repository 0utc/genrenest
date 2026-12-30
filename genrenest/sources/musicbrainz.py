"""MusicBrainz: detailed genres, 1 request per second."""
import urllib.parse
from dataclasses import replace

from genrenest.matching import best_match, escape, guesses, normalise, similar
from genrenest.scanner import Track
from genrenest.sources.base import Source

API = "https://musicbrainz.org/ws/2/"


def top_genres(entity: dict) -> list[str]:
    genres = sorted(entity.get("genres", []), key=lambda g: -g.get("count", 0))
    return [g["name"] for g in genres if g.get("count", 0) > 0][:3]


class MusicBrainz(Source):
    name = "MusicBrainz"
    delay = 1.5

    def __init__(self):
        super().__init__()
        self.artist_genres: dict[str, list[str]] = {}

    def get(self, endpoint: str, **params) -> dict:
        params["fmt"] = "json"
        return self.fetch(API + endpoint + "?" + urllib.parse.urlencode(params))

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

    def find(self, track: Track) -> list[str]:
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
