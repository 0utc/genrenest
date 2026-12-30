"""Simple window: pick folders, scan, see progress and a summary."""
import json
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from genrenest.library import Cache, default_db_path, scan
from genrenest.online import answered, lookup_missing
from genrenest.sources import base
from genrenest.playlists import LEVELS, write_playlists
from genrenest.review import ReviewWindow
from genrenest.report import STATS, backup, build_report


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.messages = queue.Queue()  # worker thread -> window
        self.settings_file = default_db_path().parent / "settings.json"
        try:
            saved = json.loads(self.settings_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        self.music = tk.StringVar(value=saved.get("music", ""))
        self.output = tk.StringVar(
            value=saved.get("output", str(default_db_path().parent / "playlists")))
        self.status = tk.StringVar(value="Ready.")
        self.level = tk.StringVar(value=saved.get("level", "Balanced"))

        root.title("GenreNest")
        root.minsize(560, 380)
        frame = ttk.Frame(root, padding=12)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(5, weight=1)
        for row, (label, variable) in enumerate(
                [("Music folder", self.music), ("Playlist folder", self.output)]):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=4)
            ttk.Entry(frame, textvariable=variable).grid(
                row=row, column=1, sticky="ew", padx=8)
            ttk.Button(frame, text="Browse...",
                       command=lambda v=variable: self.browse(v)).grid(row=row, column=2)

        self.button = ttk.Button(frame, text="Scan", command=self.start)
        self.button.grid(row=2, column=2, pady=8)
        ttk.Label(frame, text="Playlists").grid(row=2, column=0, sticky="w")
        ttk.Combobox(frame, textvariable=self.level, values=list(LEVELS),
                     state="readonly", width=16).grid(
                         row=2, column=1, sticky="w", padx=8)
        self.stop_button = ttk.Button(frame, text="Stop", command=self.stop,
                                      state="disabled")
        self.stop_button.grid(row=2, column=1, sticky="e", padx=8)
        self.review_button = ttk.Button(frame, text="Review...", command=self.review)
        self.review_button.grid(row=2, column=1)
        self.bar = ttk.Progressbar(frame)
        self.bar.grid(row=3, column=0, columnspan=3, sticky="ew")
        ttk.Label(frame, textvariable=self.status).grid(
            row=4, column=0, columnspan=3, sticky="w", pady=4)
        self.summary = tk.Text(frame, height=10, state="disabled")
        self.summary.grid(row=5, column=0, columnspan=3, sticky="nsew")

    def browse(self, variable: tk.StringVar) -> None:
        folder = filedialog.askdirectory(initialdir=variable.get() or None)
        if folder:
            variable.set(str(Path(folder)))

    def start(self) -> None:
        music, output = self.music.get().strip(), self.output.get().strip()
        if not music or not Path(music).is_dir() or not output:
            messagebox.showwarning("GenreNest", "Choose a music folder and a playlist folder.")
            return
        self.button.config(state="disabled")
        self.review_button.config(state="disabled")
        self.stop_button.config(state="normal")
        base.STOP.clear()
        self.show_summary("")
        self.status.set("Reading files...")
        self.bar.config(mode="indeterminate")
        self.bar.start()
        threading.Thread(target=self.work, args=(Path(music), Path(output), self.level.get()),
                         daemon=True).start()
        self.root.after(100, self.poll)

    def review(self) -> None:
        music, output = self.music.get().strip(), self.output.get().strip()
        if not music or not Path(music).is_dir() or not output:
            messagebox.showwarning("GenreNest", "Choose a music folder and a playlist folder.")
            return
        try:
            ReviewWindow(self.root, Path(music), Path(output), self.level.get())
        except Exception as exc:
            messagebox.showerror("GenreNest", str(exc) or type(exc).__name__)

    def stop(self) -> None:
        base.STOP.set()
        self.stop_button.config(state="disabled")
        self.status.set("Stopping...")

    def work(self, music: Path, output: Path, level: str) -> None:
        """Runs in the background. Never touches the window directly."""
        cache = None
        try:
            self.settings_file.parent.mkdir(parents=True, exist_ok=True)
            self.settings_file.write_text(
                json.dumps({"music": str(music), "output": str(output), "level": level}),
                encoding="utf-8")
            started = time.monotonic()
            STATS.clear()
            backup(default_db_path())
            cache = Cache(default_db_path())  # SQLite: same thread that uses it
            tracks, counts = scan(
                music, cache,
                progress=lambda n, t: self.messages.put(("reading", n)))
            # phase 1: playlists from cache, tags and folder names, at once
            write_playlists(answered(tracks, cache), output, level)

            written = 0.0

            def checked(number, total, track, result):
                nonlocal written
                # keep playlists up to date, at most every 5 seconds
                if number and time.monotonic() - written > 5:
                    write_playlists(answered(tracks, cache), output, level)
                    written = time.monotonic()
                self.messages.put(("lookup", (number, total, len(tracks))))

            self.messages.put(("searching", None))
            online = lookup_missing(
                tracks, cache,
                progress=checked,
                status=lambda text: self.messages.put(("status", text)))
            playlists = write_playlists(answered(tracks, cache), output, level)
            report = build_report(
                tracks, cache, playlists, counts, online,
                time.monotonic() - started, default_db_path().parent / "reports")
            self.messages.put(("done", report))
        except Exception as exc:
            self.messages.put(("error", str(exc) or type(exc).__name__))
        finally:
            if cache:
                cache.close()

    def poll(self) -> None:
        while not self.messages.empty():
            kind, data = self.messages.get()
            if kind == "reading":
                self.status.set(f"Reading files... {data}")
            elif kind == "status":
                self.status.set(data)
            elif kind == "searching":
                self.status.set("Playlists ready. Checking the rest online...")
            elif kind == "lookup":
                number, total, files = data
                self.bar.stop()
                self.bar.config(mode="determinate", maximum=total, value=number)
                left = total - number
                self.status.set(f"{files - left:,} sorted, {left:,} still checking")
            else:
                self.bar.stop()
                self.bar.config(mode="determinate", maximum=1,
                                value=1 if kind == "done" else 0)
                self.button.config(state="normal")
                self.review_button.config(state="normal")
                self.stop_button.config(state="disabled")
                if kind == "done":
                    self.status.set("Stopped. Click Scan to resume."
                                    if base.STOP.is_set() else "Finished.")
                    self.show_summary(data)
                else:
                    self.status.set("Scan failed.")
                    messagebox.showerror("GenreNest", data)
                return
        self.root.after(100, self.poll)

    def show_summary(self, text: str) -> None:
        self.summary.config(state="normal")
        self.summary.delete("1.0", "end")
        self.summary.insert("end", text)
        self.summary.config(state="disabled")


def main() -> None:
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
