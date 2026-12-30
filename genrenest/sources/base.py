"""Shared request handling: rate limit, retries, pauses and error log."""
import json
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from genrenest.library import default_db_path
from genrenest.report import STATS

USER_AGENT = "GenreNest/0.3.0 ( https://github.com/0utc/genrenest )"
RETRY_WAITS = (2, 8, 30)
STOP = threading.Event()  # set by the Stop button


class SourceError(Exception):
    """kind is 'temporary', 'paused', 'bad', 'offline' or 'stopped'."""

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}")
        self.kind = kind


def wait(seconds: float) -> None:
    """Sleep, but give up at once if the user presses Stop."""
    if STOP.wait(seconds):
        raise SourceError("stopped")


def online() -> bool:
    for host in ("itunes.apple.com", "musicbrainz.org"):
        try:
            socket.create_connection((host, 443), timeout=5).close()
            return True
        except OSError:
            pass
    return False


def log_error(source: str, detail: str) -> None:
    path = Path(default_db_path()).parent / "errors.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {source} {detail}\n")


class Source:
    """A source has a name and find(track) -> genres ([] means no match)."""
    name = ""
    delay = 1.0  # seconds between requests
    pause_codes = (429,)
    timeout = 20
    retry_waits = None  # None: use RETRY_WAITS
    give_up_after = 0  # failures in a row before the source is dropped

    def __init__(self):
        self.last_request = 0.0
        self.paused_until = 0.0
        self.failures = 0  # requests in a row that used up all retries
        self.off = False

    def check(self, url: str, reply: dict) -> None:
        """For sources that report errors inside a successful reply."""

    def pause(self, seconds: float) -> None:
        self.paused_until = time.monotonic() + seconds

    def fetch(self, url: str) -> dict:
        if self.off or time.monotonic() < self.paused_until:
            raise SourceError("paused")
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en"})
        waits = RETRY_WAITS if self.retry_waits is None else self.retry_waits
        for pause in (*waits, None):  # None marks the last attempt
            wait(max(0.0, self.last_request + self.delay - time.monotonic()))
            self.last_request = time.monotonic()
            STATS[self.name, "requests"] += 1
            retry_after = 0
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    reply = json.load(response)
                self.check(url, reply)
                self.failures = 0
                return reply
            except urllib.error.HTTPError as exc:
                code, detail = exc.code, f"HTTP {exc.code}"
                header = (exc.headers or {}).get("Retry-After", "")
                retry_after = int(header) if header.isdigit() else 0
            except (OSError, ValueError) as exc:
                reason = getattr(exc, "reason", exc)
                code, detail = None, type(reason).__name__
            STATS[self.name, detail] += 1
            log_error(self.name, detail)
            if code in self.pause_codes:
                self.pause(retry_after or 60)
                raise SourceError("paused", detail)
            if code is not None and code < 500:
                raise SourceError("bad", detail)  # asking again will not help
            if code is None and not online():
                raise SourceError("offline", detail)
            if pause is not None:
                wait(max(pause, min(retry_after, 120)))
        self.failures += 1
        if self.give_up_after and self.failures >= self.give_up_after:
            self.off = True  # for the rest of this scan
        elif self.failures >= 3:
            self.pause(60)
            self.failures = 0
        raise SourceError("temporary", detail)
