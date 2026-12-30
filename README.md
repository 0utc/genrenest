# GenreNest

A small Windows app that sorts a local music folder into genre playlists (`.m3u8`) for VLC and other players. It reads file tags and filenames, then searches Deezer, iTunes and MusicBrainz. It does not analyse the audio, and it never moves, renames or edits your music.

## Use

1. Run `GenreNest.exe`.
2. Choose your music folder and a playlist folder.
3. Pick how detailed the playlists should be: Fewer, Balanced or More detailed.
4. Click **Scan**. Playlists fill in while songs are checked. **Stop** pauses; **Scan** resumes.
5. Open any `.m3u8` file in VLC.

Scan again after adding music. Unchanged files are not read again.

## Fix songs by hand

Click **Review...** to see songs that are Unknown or need review. Drag them onto a genre, right-click them, or create a new playlist. **Undo** reverses changes made in that window. To change any other song, pick a playlist or **All songs** in the **Show** list. Your choices always win over online results.

## Custom genres

`data\genres.json`, created on the first scan, says which genres roll up into which. You can edit it. Delete it to restore the defaults.

## Good to know

- An internet connection is needed for online lookups. Artist names and titles are sent to Deezer, iTunes and MusicBrainz.
- MusicBrainz is often busy and may be skipped. It is asked again on a later scan.
- Some songs stay in Unknown, and some genres may be broad or wrong.
- The cache, your manual choices and settings are in the `data` folder next to the `.exe`. Keep them together.
- Do not edit the playlist files by hand: GenreNest rebuilds them.
- The `.exe` is unsigned, so Windows SmartScreen may warn you.

## Build from source

Requires [uv](https://docs.astral.sh/uv/).

```powershell
uv run python -m genrenest.gui
uv run pyinstaller --noconfirm --onefile --windowed --name GenreNest --specpath build main.py
```

The executable is written to `dist\GenreNest.exe`.
