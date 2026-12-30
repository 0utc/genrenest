# GenreNest log

## 2026-12-29 - 484a976
- Done: project folder, local uv + Python 3.13, mutagen, PyInstaller.
- Problems/fixes: none.
- Next: create GitHub remote, then music folder scanning and metadata reading.

## 2026-12-29 - 6f97f0f
- Done: recursive audio scan, tag reading, filename fallback (genrenest/scanner.py).
- Problems/fixes: none.
- Next: SQLite cache for incremental scanning.

## 2026-12-29 - 10b2afd
- Done: SQLite cache in data/cache.db, unchanged files are skipped (genrenest/library.py).
- Problems/fixes: none.
- Next: online genre lookup with MusicBrainz.

## 2026-12-30 - dc7b34a
- Done: genre lookup (iTunes first, MusicBrainz for gaps and detail), YouTube category tags ignored.
- Problems/fixes: MusicBrainz 503 errors, added iTunes. Some genres are broad or wrong.
- Next: generate .m3u8 playlists; later, manual genre correction.

## 2026-12-30 - 17e409a
- Done: VLC-compatible .m3u8 playlists per genre, including Unknown (genrenest/playlists.py).
- Problems/fixes: none.
- Next: Tkinter GUI (folder selection, Scan button, progress, summary).

## 2026-12-30 - fe266ba
- Done: patient retries, 60s pause after repeated failures, incomplete Soundtrack results rechecked.
- Problems/fixes: MusicBrainz was disabled for the whole run after 3 errors, leaving 14 songs Unknown.
- Next: Tkinter GUI (folder selection, Scan button, progress, summary).

## 2026-12-30 - f9d1e9e
- Done: Tkinter GUI with folder selection, progress and summary.
- Problems/fixes: none.
- Next: package as a portable .exe with PyInstaller.

## 2026-12-30 - 394fef1
- Done: one-file GenreNest.exe built with PyInstaller (main.py entry point).
- Problems/fixes: none.
- Next: MVP check (incremental scan with new songs, playlists in VLC), then README.

## 2026-12-30 - 2c990ea
- Done: README; MVP features in place.
- Problems/fixes: incremental scan with newly added songs not tested (skipped).
- Next: manual genre correction, then custom genre grouping.

## 2026-12-30 - dfeea7a (release v0.1.0)
- Done: tested incremental scan (8 songs + 2 new), released v0.1.0 (first MVP).
- Problems/fixes: none in test.
- Next: compare code with PLAN.md, then build step 1 (cache backup and scan report).

## 2026-12-30 - a3f3f1c
- Done: cache backup before each scan, scan report (step 1).
- Problems/fixes: none.
- Next: step 2, test incremental scan.

## 2026-12-30 - afb6d4c
- Done: step 2 (incremental scan verified, 8 + 2 songs), step 3 (editable genre tree, adaptive playlists).
- Problems/fixes: 50-song baseline took 413.6 s, MusicBrainz 70 errors in 108 requests.
- Next: step 4, source modules, errors and retries.

## 2026-12-30 - bef6bfe
- Done: step 4 (source modules, retries, pauses, offline handling, error log).
- Problems/fixes: MusicBrainz errors are now recorded by type.
- Next: step 5, two-phase scan.

## 2026-12-30 - 8b29252
- Done: step 5 (playlists first, background checking, Stop and resume).
- Problems/fixes: slow start, one MusicBrainz retry held up all songs.
- Next: step 6, Deezer and parallel queues.

## 2026-12-30 - 1ffe640 (release v0.2.0)
- Done: step 6 (Deezer, parallel queues), released v0.2.0. 50 songs: 193.6 s (baseline 413.6 s).
- Problems/fixes: MusicBrainz blocked scans (20 min run). Order is now Deezer, iTunes, MusicBrainz (differs from PLAN.md); MusicBrainz gets no retries; Soundtrack composer lookup removed.
- Next: step 7, confidence scoring.

## 2026-12-30 - 48596d3
- Done: step 7 (confidence score and source in cache, tags checked with Deezer, artist and folder fallbacks).
- Problems/fixes: none.
- Next: step 8, Unknown / Needs review screen (v0.3.0).

## 2026-12-30 - 0ae803b
- Done: step 8 (review screen: move, drag, new playlist, undo, manual choices saved).
- Problems/fixes: none.
- Next: release v0.3.0, then step 9 (rebuild .exe, test in VLC, README).

## 2026-12-30 - cccdd24 (release v0.3.0)
- Done: README updated, released v0.3.0 (Unknown / Needs review screen).
- Problems/fixes: none.
- Next: finish step 9 testing on a larger real library, toward v1.0.0.
