"""Write one VLC-compatible .m3u8 playlist per genre."""
import json
import os
import re
import sys
from pathlib import Path

from genrenest.genres import Tree
from genrenest.library import Cache, default_db_path, scan
from genrenest.online import answered, lookup_missing, show
from genrenest.scanner import Track

MANIFEST = ".genrenest.json"  # remembers which playlists this app created
# songs a genre needs before it gets its own playlist
LEVELS = {"Fewer": 40, "Balanced": 15, "More detailed": 5}


def group_by_genre(tracks, tree, minimum, keep=()) -> dict[str, list[Track]]:
    """Map genre key -> songs. Small genres roll up into their parent."""
    # a genre the user chose always gets its own playlist
    keep = set(keep) | {tree.key(g) for t in tracks if t.manual for g in t.genres}
    pools: dict[str, set] = {}
    for number, track in enumerate(tracks):
        for genre in tree.useful(track.genres) or ["Unknown"]:
            path = tree.path(tree.key(genre))
            pools.setdefault(path[0], set()).add(number)
            for parent in path[1:]:
                pools.setdefault(parent, set())

    final = {}  # genre -> the playlist it ends up in
    for key in sorted(pools, key=lambda k: -len(tree.path(k))):  # deepest first
        parent = tree.parents.get(key)
        if parent is None or key in keep or len(pools[key]) >= minimum:
            final[key] = key
        else:
            pools[parent] |= pools[key]

    groups: dict[str, list[Track]] = {}
    for track in tracks:
        chosen = []
        for genre in tree.useful(track.genres) or ["Unknown"]:
            key = next(k for k in tree.path(tree.key(genre)) if k in final)
            if key not in chosen:
                chosen.append(key)
        # a parent adds nothing next to its own child
        chosen = [k for k in chosen
                  if not any(k in tree.path(o)[1:] for o in chosen)]
        for key in chosen[:2]:  # at most two playlists per song
            groups.setdefault(key, []).append(track)
    for members in groups.values():
        members.sort(key=lambda t: (t.artist.casefold(), t.title.casefold()))
    return groups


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


def write_playlists(tracks: list[Track], folder: Path,
                    level: str = "Balanced") -> dict[str, int]:
    """Rebuild this app's playlists. Other files in the folder are left alone."""
    folder = folder.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    manifest = folder / MANIFEST
    try:
        saved = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    if isinstance(saved, list):  # format used by v0.1.0
        saved = {"files": saved}
    owned = set(saved.get("files", []))
    # created playlists stay, unless the level setting changed
    keep = set(saved.get("genres", [])) if saved.get("level") == level else set()

    tree = Tree(default_db_path().parent / "genres.json")
    groups = group_by_genre(tracks, tree, LEVELS.get(level, 15), keep)
    written, summary = set(), {}
    for key, members in sorted(groups.items(), key=lambda g: tree.names[g[0]]):
        genre = tree.names[key]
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
    manifest.write_text(json.dumps({
        "files": sorted(written), "level": level, "genres": sorted(groups),
    }), encoding="utf-8")
    return summary


def main() -> None:
    if len(sys.argv) != 3 or not Path(sys.argv[1]).is_dir():
        sys.exit('Usage: python -m genrenest.playlists "music folder" "playlist folder"')
    cache = Cache(default_db_path())
    tracks, counts = scan(Path(sys.argv[1]), cache)
    print(f"Files: {len(tracks)}  New or changed: {counts['new']}")
    lookup_missing(tracks, cache, progress=show)
    summary = write_playlists(answered(tracks, cache), Path(sys.argv[2]))
    cache.close()
    for genre, number in summary.items():
        print(f"  {genre}: {number}")
    print(f"{len(summary)} playlists written to {Path(sys.argv[2]).resolve()}")


if __name__ == "__main__":
    main()
