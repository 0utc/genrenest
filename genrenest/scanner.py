"""Find music files and read their metadata. Read-only: files are never modified."""
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import mutagen

AUDIO_EXTENSIONS = {
    ".mp3", ".flac", ".m4a", ".mp4", ".aac", ".ogg", ".opus",
    ".wma", ".wav", ".aif", ".aiff",
}

# Tag names used by the different formats, tried in order.
TAG_KEYS = {
    "title": ("title", "TIT2", "Title"),
    "artist": ("artist", "TPE1", "Author"),
    "album": ("album", "TALB", "WM/AlbumTitle"),
    "genre": ("genre", "TCON", "WM/Genre"),
}

# Not real genres: placeholders and YouTube video categories.
JUNK_GENRES = {
    "unknown", "other", "genre", "music", "people & blogs", "entertainment",
    "gaming", "film & animation", "education", "howto & style",
    "science & technology", "news & politics", "travel & events",
    "autos & vehicles", "pets & animals", "sports", "nonprofits & activism",
}


@dataclass
class Track:
    path: Path
    title: str = ""
    artist: str = ""
    album: str = ""
    genres: list[str] = field(default_factory=list)
    duration: float = 0.0  # seconds
    error: str = ""
    manual: bool = False  # genre chosen by the user


def find_audio_files(root: Path):
    """Yield every audio file under root, including subfolders."""
    for folder, _dirs, files in os.walk(root):
        for name in sorted(files):
            if name.startswith("._"):  # macOS leftovers, not real audio
                continue
            if Path(name).suffix.lower() in AUDIO_EXTENSIONS:
                yield Path(folder) / name


def _tag_values(tags, field_name: str) -> list[str]:
    for key in TAG_KEYS[field_name]:
        try:
            value = tags.get(key)
        except (KeyError, ValueError):
            continue
        if not value:
            continue
        if key == "TCON":
            value = value.genres  # turns codes like "(17)" into "Rock"
        elif hasattr(value, "text"):
            value = value.text
        if not isinstance(value, list):
            value = [value]
        cleaned = [str(v).strip() for v in value if str(v).strip()]
        if cleaned:
            return cleaned
    return []


def split_genres(values: list[str]) -> list[str]:
    """'Pop; Rock/Indie' -> ['Pop', 'Rock', 'Indie'], without duplicates."""
    genres = {}
    for value in values:
        for part in re.split(r"[;/|,\x00]", value):
            part = part.strip()
            if part and part.lower() not in JUNK_GENRES:
                genres.setdefault(part.lower(), part)
    return list(genres.values())


def parse_filename(path: Path) -> tuple[str, str]:
    """Guess (artist, title) from a name like '01 - Artist - Title.mp3'."""
    name = path.stem.replace("_", " ")
    name = re.sub(
        r"[\(\[][^\)\]]*(official|lyrics?|video|audio|kbps)[^\)\]]*[\)\]]",
        "", name, flags=re.IGNORECASE,
    )
    name = re.sub(r"^\s*(\d{1,3}\s*[.\-)]\s+|0\d\s+)", "", name)  # track number
    name = " ".join(name.split())
    parts = re.split(r"\s+[-–—]\s+", name, maxsplit=1)
    if len(parts) == 2:
        return parts[0], parts[1]
    return "", name


def read_track(path: Path) -> Track:
    track = Track(path=path)
    try:
        audio = mutagen.File(path, easy=True)
        if audio is None:
            track.error = "unrecognised audio format"
        else:
            track.duration = float(getattr(audio.info, "length", 0) or 0)
            if audio.tags:
                for name in ("title", "artist", "album"):
                    values = _tag_values(audio.tags, name)
                    if values:
                        setattr(track, name, values[0])
                track.genres = split_genres(_tag_values(audio.tags, "genre"))
    except Exception as exc:  # one damaged file must not stop the whole scan
        track.error = str(exc) or type(exc).__name__

    if not track.title or not track.artist:
        artist, title = parse_filename(path)
        track.artist = track.artist or artist
        track.title = track.title or title
    return track


def main() -> None:
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        sys.exit('Usage: python -m genrenest.scanner "path\\to\\music"')

    total = with_genre = errors = 0
    for path in find_audio_files(Path(sys.argv[1])):
        track = read_track(path)
        total += 1
        with_genre += bool(track.genres)
        errors += bool(track.error)
        if total <= 15:
            genres = ", ".join(track.genres) or "?"
            print(f"{track.artist or '?'} | {track.title} | {genres} | {track.duration:.0f}s")

    print(f"\nFiles: {total}  With genre: {with_genre}  "
          f"Without genre: {total - with_genre}  Read errors: {errors}")


if __name__ == "__main__":
    main()
