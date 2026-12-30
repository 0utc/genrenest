"""Write one VLC-compatible .m3u8 playlist per genre."""
import json
import os
import re
import sys
from pathlib import Path

from genrenest.library import Cache, default_db_path, scan
from genrenest.online import lookup_missing, show
from genrenest.scanner import Track

MANIFEST = ".genrenest.json"  # remembers which playlists this app created
ALIASES = {  # different names for the same genre
    "hiphoprap": "Hip Hop",
    "originalscore": "Soundtrack",
    "rbsoul": "R&B",
    "rhythmandblues": "R&B",
    "edm": "EDM",
}


def genre_key(genre: str) -> str:
    """'Hip-Hop' and 'hip hop' give the same key."""
    return "".join(c for c in genre.casefold() if c.isalnum())


def display_name(genre: str) -> str:
    if genre_key(genre) in ALIASES:
        return ALIASES[genre_key(genre)]
    if genre.islower():
        return re.sub(r"(^|[\s\-&/])(\w)", lambda m: m[1] + m[2].upper(), genre)
    return genre


def group_by_genre(tracks: list[Track]) -> dict[str, list[Track]]:
    groups: dict[str, tuple[str, dict]] = {}
    for track in tracks:
        for genre in track.genres or ["Unknown"]:
            name = display_name(genre)
            key = genre_key(name) or name
            _, members = groups.setdefault(key, (name, {}))
            members[track.path] = track  # no duplicates
    return {
        name: sorted(members.values(),
                     key=lambda t: (t.artist.casefold(), t.title.casefold()))
        for name, members in groups.values()
    }


def safe_filename(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", name).strip(" .")[:80] or "Unknown"
    if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", name):
        name += "_"
    return name


def entry_path(audio: Path, folder: Path) -> str:
    """Relative path when possible, so a drive letter change does no harm."""
    try:
        relative = os.path.relpath(audio, folder)
    except ValueError:  # different drive
        return str(audio)
    return str(audio) if relative.startswith("#") else relative


def write_playlists(tracks: list[Track], folder: Path) -> dict[str, int]:
    """Rebuild this app's playlists. Other files in the folder are left alone."""
    folder = folder.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    manifest = folder / MANIFEST
    try:
        owned = set(json.loads(manifest.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        owned = set()

    written, summary = set(), {}
    for genre, members in sorted(group_by_genre(tracks).items()):
        filename = safe_filename(genre) + ".m3u8"
        if (folder / filename).exists() and filename not in owned:
            filename = safe_filename(genre) + " (GenreNest).m3u8"
        lines = ["#EXTM3U"]
        for track in members:
            label = f"{track.artist} - {track.title}" if track.artist else track.title
            lines.append(f"#EXTINF:{round(track.duration) or -1},{' '.join(label.split())}")
            lines.append(entry_path(track.path, folder))
        (folder / filename).write_text("\n".join(lines) + "\n", encoding="utf-8")
        written.add(filename)
        summary[genre] = len(members)

    for old in owned - written:  # genres that no longer have any song
        if old.endswith(".m3u8") and Path(old).name == old:
            (folder / old).unlink(missing_ok=True)
    manifest.write_text(json.dumps(sorted(written)), encoding="utf-8")
    return summary


def main() -> None:
    if len(sys.argv) != 3 or not Path(sys.argv[1]).is_dir():
        sys.exit('Usage: python -m genrenest.playlists "music folder" "playlist folder"')
    cache = Cache(default_db_path())
    tracks, counts = scan(Path(sys.argv[1]), cache)
    print(f"Files: {len(tracks)}  New or changed: {counts['new']}")
    lookup_missing(tracks, cache, progress=show)
    cache.close()
    summary = write_playlists(tracks, Path(sys.argv[2]))
    for genre, number in summary.items():
        print(f"  {genre}: {number}")
    print(f"{len(summary)} playlists written to {Path(sys.argv[2]).resolve()}")


if __name__ == "__main__":
    main()
