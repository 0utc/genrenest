"""Editable genre tree: detailed genres roll up into broader ones."""
import json
import re
from pathlib import Path

# parent: its children
DEFAULT_TREE = {
    "World": ["Moroccan", "Arabic", "African", "Latin", "Reggae"],
    "Moroccan": ["Gnawa", "Chaabi", "Andalusian", "Amazigh"],
    "Arabic": ["Rai", "Khaleeji"],
    "African": ["Afrobeats", "Amapiano"],
    "Latin": ["Reggaeton", "Salsa", "Bachata"],
    "Hip Hop": ["Trap", "Drill", "Rap", "Boom Bap"],
    "Electronic": ["House", "Techno", "Trance", "Dubstep", "Drum and Bass",
                   "Ambient", "EDM", "Dance", "Synthwave", "Electro", "Chillwave"],
    "House": ["Deep House", "Tech House", "Progressive House"],
    "Rock": ["Alternative", "Indie Rock", "Hard Rock", "Punk", "Metal", "J-Rock",
             "Progressive Rock", "Pop Rock"],
    "Metal": ["Heavy Metal", "Death Metal", "Black Metal", "Metalcore"],
    "Pop": ["J-Pop", "K-Pop", "Indie Pop", "Synth-Pop", "Dance Pop", "French Pop", "Power Pop"],
    "Classical": ["Orchestral", "Cinematic Classical", "Baroque", "Opera",
                  "Contemporary Classical"],
    "Soundtrack": ["Anime", "Video Game Music"],
    "Instrumental": ["New Age", "Piano", "Lullaby"],
    "Jazz": ["Swing", "Bebop", "Smooth Jazz"],
    "R&B": ["Soul", "Funk"],
    "Country": ["Bluegrass"],
    "Folk": ["Singer/Songwriter"],
    "Experimental": ["Avant-Garde"],
}
DEFAULT_ALIASES = {  # other spelling: name used here
    "Hip-Hop/Rap": "Hip Hop", "Original Score": "Soundtrack", "Score": "Soundtrack",
    "Film Score": "Soundtrack", "Film Scores": "Soundtrack",
    "R&B/Soul": "R&B", "Rhythm and Blues": "R&B", "Alternative Rock": "Alternative",
    "Songwriter": "Singer/Songwriter", "Game Music": "Video Game Music",
    "Worldwide": "World", "Musique arabe": "Arabic", "Musique marocaine": "Moroccan",
}


def genre_key(genre: str) -> str:
    """'Hip-Hop' and 'hip hop' give the same key."""
    return "".join(c for c in genre.casefold() if c.isalnum()) or genre


class Tree:
    def __init__(self, file: Path | None = None):
        data = {"tree": DEFAULT_TREE, "aliases": DEFAULT_ALIASES}
        if file and file.exists():
            try:
                data = json.loads(file.read_text(encoding="utf-8-sig"))
            except ValueError as exc:
                raise ValueError(f"Mistake in {file}: {exc}") from exc
        elif file:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        self.names, self.parents = {}, {}
        self.aliases = {genre_key(a): genre_key(n) for a, n in {**DEFAULT_ALIASES, **data["aliases"]}.items()}
        # built-in entries first, so the user's file wins where they differ
        for table in (DEFAULT_TREE, data["tree"]):
            for parent, children in table.items():
                self.names[genre_key(parent)] = parent
                for child in children:
                    self.names[genre_key(child)] = child
                    self.parents[genre_key(child)] = genre_key(parent)
        self.listed = set(self.names)

    def key(self, genre: str) -> str:
        """Key for a label, remembering a display name for new ones."""
        key = genre_key(genre)
        key = self.aliases.get(key, key)
        if genre.islower():
            genre = re.sub(r"(^|[ &/-])(\\w)", lambda m: m[1] + m[2].upper(), genre)
        if key not in self.listed:  # 'Dream Pop' belongs under 'Pop'
            words = genre.split()
            for start in range(1, len(words)):
                end = genre_key(" ".join(words[start:]))
                end = self.aliases.get(end, end)
                if end in self.listed:
                    self.parents[key] = end
                    break
        self.names.setdefault(key, genre)
        return key

    def useful(self, genres: list[str]) -> list[str]:
        """Drop labels the tree cannot place, if the song has better ones."""
        placed = []
        for genre in genres:
            key = self.key(genre)
            if key in self.listed or key in self.parents:
                placed.append(genre)
        return placed or genres

    def known(self, label: str) -> str | None:
        """The genre's name if the tree has this label, for folder names."""
        key = genre_key(label)
        return self.names.get(self.aliases.get(key, key))

    def path(self, key: str) -> list[str]:
        """The genre followed by its parents."""
        found = [key]
        while self.parents.get(found[-1]) not in (None, *found):
            found.append(self.parents[found[-1]])
        return found
