"""Window to fix Unknown and low-confidence songs by hand."""
import json
import os
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from genrenest.genres import Tree
from genrenest.library import Cache, default_db_path, scan
from genrenest.online import answered
from genrenest.playlists import write_playlists
from genrenest.report import REVIEW_BELOW

VIEWS = ("Unknown + Needs review", "Unknown", "Needs review", "All songs")


class Editor:
    """The data side: changes are saved in the cache and can be undone."""

    def __init__(self, music: Path, output: Path, level: str):
        self.output, self.level = output, level
        self.cache = Cache(default_db_path())
        self.tracks, _ = scan(music, self.cache)
        self.undo_stack = []

    def info(self, track):
        row = self.cache.db.execute(
            "SELECT source, confidence FROM tracks WHERE path = ?",
            (str(track.path),)).fetchone()
        return (row[0], row[1]) if row else (None, None)

    def needs_review(self, track) -> bool:
        score = self.info(track)[1]
        return bool(track.genres) and score is not None and score < REVIEW_BELOW

    def _set(self, track, genres, source, score, manual):
        track.genres, track.manual = list(genres), manual
        self.cache.db.execute(
            "UPDATE tracks SET genres = ?, source = ?, confidence = ?, "
            "looked_up = 1 WHERE path = ?",
            (json.dumps(track.genres), source, score, str(track.path)))

    def move(self, tracks, genre: str | None) -> None:
        """Put songs in one genre; None sends them back to Unknown."""
        self.undo_stack.append(
            [(t, list(t.genres), *self.info(t), t.manual) for t in tracks])
        for track in tracks:
            self._set(track, [genre] if genre else [], "manual", 1.0, True)
        self.save()

    def undo(self) -> None:
        if self.undo_stack:
            for track, genres, source, score, manual in self.undo_stack.pop():
                self._set(track, genres, source, score, manual)
            self.save()

    def save(self) -> None:
        self.cache.save()
        write_playlists(answered(self.tracks, self.cache), self.output, self.level)

    def genre_names(self) -> list[str]:
        tree = Tree(default_db_path().parent / "genres.json")
        names = {tree.names[k] for k in tree.listed}
        names.update(g for t in self.tracks for g in t.genres)
        return sorted(names, key=str.casefold)

    def close(self) -> None:
        self.cache.close()


class ReviewWindow:
    def __init__(self, parent: tk.Tk, music: Path, output: Path, level: str):
        self.editor = Editor(music, output, level)
        self.window = window = tk.Toplevel(parent)
        window.title("GenreNest - Review")
        window.geometry("900x500")
        window.protocol("WM_DELETE_WINDOW", self.close)

        top = ttk.Frame(window, padding=8)
        top.pack(fill="x")
        self.view = tk.StringVar(value=VIEWS[0])
        self.group = tk.StringVar(value="Folder")
        ttk.Label(top, text="Show").pack(side="left")
        self.view_box = ttk.Combobox(top, textvariable=self.view, state="readonly",
                                     width=26)
        self.view_box.pack(side="left", padx=4)
        ttk.Label(top, text="Group by").pack(side="left", padx=(8, 0))
        group_box = ttk.Combobox(top, textvariable=self.group, state="readonly",
                                 width=8, values=("Folder", "Artist", "None"))
        group_box.pack(side="left", padx=4)
        for box in (self.view_box, group_box):
            box.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Button(top, text="Undo", command=self.undo).pack(side="right")
        ttk.Button(top, text="New playlist...",
                   command=self.new_playlist).pack(side="right", padx=4)
        ttk.Button(top, text="Send to Unknown",
                   command=lambda: self.move(None)).pack(side="right")

        ttk.Label(window, padding=(8, 0), text="Drag songs onto a genre, or "
                  "right-click them. Double-click to play.").pack(anchor="w")
        body = ttk.Frame(window, padding=8)
        body.pack(fill="both", expand=True)
        self.genres = tk.Listbox(body, width=22, exportselection=False)
        self.genres.pack(side="left", fill="y")
        self.genres.bind("<Double-1>", lambda e: self.move_to_listed())
        self.songs = ttk.Treeview(body, columns=("artist", "genre", "score"),
                                  selectmode="extended")
        for column, title, width in (("#0", "Title", 300), ("artist", "Artist", 160),
                                     ("genre", "Genre", 140), ("score", "Sure", 60)):
            self.songs.heading(column, text=title)
            self.songs.column(column, width=width)
        scroll = ttk.Scrollbar(body, command=self.songs.yview)
        self.songs.config(yscrollcommand=scroll.set)
        self.songs.pack(side="left", fill="both", expand=True, padx=(8, 0))
        scroll.pack(side="left", fill="y")
        self.songs.bind("<Button-3>", self.menu)
        self.songs.bind("<ButtonPress-1>", self.press)
        self.songs.bind("<ButtonRelease-1>", self.drop)
        self.songs.bind("<Double-1>", self.play)
        self.dragging = []
        self.refresh()
        window.grab_set()  # no scan while songs are being edited

    def shown(self, track) -> bool:
        view = self.view.get()
        unknown, review = not track.genres, self.editor.needs_review(track)
        if view == VIEWS[0]:
            return unknown or review
        if view == VIEWS[1]:
            return unknown
        if view == VIEWS[2]:
            return review
        return view == VIEWS[3] or view in track.genres

    def refresh(self) -> None:
        names = self.editor.genre_names()
        used = sorted({g for t in self.editor.tracks for g in t.genres})
        self.view_box.config(values=(*VIEWS, *used))
        self.genres.delete(0, "end")
        self.genres.insert("end", *names)
        self.songs.delete(*self.songs.get_children())
        self.rows = {}  # row id -> track
        groups = {}
        for track in sorted(filter(self.shown, self.editor.tracks),
                            key=lambda t: (t.artist.casefold(), t.title.casefold())):
            key = {"Folder": str(track.path.parent),
                   "Artist": track.artist or "?"}.get(self.group.get(), "")
            if key and key not in groups:
                groups[key] = self.songs.insert("", "end", text=key, open=True)
            score = self.editor.info(track)[1]
            row = self.songs.insert(
                groups.get(key, ""), "end", text=track.title,
                values=(track.artist, ", ".join(track.genres) or "Unknown",
                        "" if score is None else f"{score:.0%}"))
            self.rows[row] = track

    def selected(self, rows=None) -> list:
        """Selected songs. Selecting a group row means all songs in it."""
        chosen = []
        for row in rows or self.songs.selection():
            for item in self.songs.get_children(row) or (row,):
                track = self.rows.get(item)
                if track and track not in chosen:
                    chosen.append(track)
        return chosen

    def move(self, genre, tracks=None) -> None:
        tracks = tracks or self.selected()
        if not tracks:
            messagebox.showinfo("GenreNest", "Select songs first.", parent=self.window)
            return
        artists = {t.artist.casefold() for t in tracks if t.artist}
        others = [t for t in self.editor.tracks if not t.genres and not t.manual
                  and t.artist.casefold() in artists and t not in tracks]
        if genre and others and messagebox.askyesno(
                "GenreNest", f"Also move {len(others)} other Unknown songs by "
                "the same artist?", parent=self.window):
            tracks = tracks + others
        self.editor.move(tracks, genre)
        self.refresh()

    def move_to_listed(self) -> None:
        if self.genres.curselection():
            self.move(self.genres.get(self.genres.curselection()[0]))

    def new_playlist(self) -> None:
        tracks = self.selected()
        name = simpledialog.askstring("GenreNest", "Playlist name:", parent=self.window)
        if name and name.strip():
            self.move(name.strip(), tracks)

    def undo(self) -> None:
        self.editor.undo()
        self.refresh()

    def menu(self, event) -> None:
        row = self.songs.identify_row(event.y)
        if not row:
            return
        if row not in self.songs.selection():
            self.songs.selection_set(row)
        menu = tk.Menu(self.window, tearoff=False)
        sub = tk.Menu(menu, tearoff=False)
        for number, name in enumerate(self.editor.genre_names()):
            sub.add_command(label=name, columnbreak=number > 0 and number % 25 == 0,
                            command=lambda n=name: self.move(n))
        menu.add_cascade(label="Move to", menu=sub)
        menu.add_command(label="New playlist...", command=self.new_playlist)
        menu.add_command(label="Send to Unknown", command=lambda: self.move(None))
        menu.tk_popup(event.x_root, event.y_root)

    def press(self, event):
        row = self.songs.identify_row(event.y)
        plain = not event.state & 0x5  # no Shift or Ctrl
        self.dragging = []
        if row and plain and row in self.songs.selection():
            self.dragging = self.selected()
            return "break"  # keep the multi-selection while dragging
        if row and plain:
            self.dragging = self.selected((row,))

    def drop(self, event) -> None:
        tracks, self.dragging = self.dragging, []
        target = self.window.winfo_containing(event.x_root, event.y_root)
        if tracks and target == self.genres:
            index = self.genres.nearest(event.y_root - self.genres.winfo_rooty())
            self.move(self.genres.get(index), tracks)
        elif tracks and target == self.songs:
            row = self.songs.identify_row(event.y)
            if row:  # a simple click selects just that row
                self.songs.selection_set(row)

    def play(self, event) -> None:
        track = self.rows.get(self.songs.identify_row(event.y))
        if track and hasattr(os, "startfile"):
            os.startfile(track.path)

    def close(self) -> None:
        self.editor.close()
        self.window.destroy()
