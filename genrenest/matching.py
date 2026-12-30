"""Clean search words and decide whether a result is the same song."""
import re
import unicodedata
from difflib import SequenceMatcher

from genrenest.scanner import Track


def clean(title: str) -> str:
    """Drop extras such as '(Instrumental)' or 'feat. X' before searching."""
    title = re.sub(r"[\(\[].*?[\)\]]", " ", title)
    title = re.sub(r"\b(feat|ft)\.\s.*|\bofficial\s+(music\s+)?(video|audio)\b",
                   " ", title, flags=re.IGNORECASE)
    return " ".join(title.split()).strip(" -|")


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
