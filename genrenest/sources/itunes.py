"""iTunes: one request per song, about 20 per minute."""
import re
import urllib.parse
from collections import Counter
from dataclasses import replace

from genrenest.matching import best_match, guesses
from genrenest.scanner import JUNK_GENRES, Track
from genrenest.sources.base import Source


class ITunes(Source):
    name = "iTunes"
    delay = 3.1
    pause_codes = (403, 429)

    def get(self, term: str) -> dict:
        params = {"term": term, "media": "music", "entity": "song", "limit": 15}
        return self.fetch("https://itunes.apple.com/search?" + urllib.parse.urlencode(params))

    def find(self, track: Track) -> list[str]:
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
