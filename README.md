# GenreNest

A small Windows app that sorts a local music folder into genre playlists (`.m3u8`) for VLC and other players. It reads file tags and filenames, then searches Deezer, iTunes and MusicBrainz for missing genres. It does not analyse the audio, and it never moves, renames or edits your music.

## Use

1. Run `GenreNest.exe`.
2. Choose your music folder and a playlist folder.
3. Click **Scan**.
4. Open any `.m3u8` file in VLC.

Scan again after adding music. Unchanged files are not read again, and failed lookups are retried.

## Good to know

- An internet connection is needed for online lookups. Artist names and titles are sent to Deezer, iTunes and MusicBrainz.
- The first scan of a large library is slow because these services limit how fast they can be queried.
- Songs that cannot be identified go to `Unknown.m3u8`. Some genres may be broad or wrong.
- The cache and settings are stored in a `data` folder next to the `.exe`. Keep them together.
- Playlists created by GenreNest are rebuilt on each scan, so manual edits to them are lost.

## Build from source

Requires [uv](https://docs.astral.sh/uv/).

```powershell
uv run python -m genrenest.gui
uv run pyinstaller --noconfirm --onefile --windowed --name GenreNest --specpath build main.py
```

The executable is written to `dist\GenreNest.exe`.
