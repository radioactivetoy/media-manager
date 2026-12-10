# Fake test media generator

`python gen_test_media.py ./test-media` builds a fake library (about 165 MiB, 101 files, Python 3.8+ only):

- `source/complete/` torrent-style downloads: scene folders with Sample/ and .nfo, RARBG/YTS layouts with Subs/, a 4K HDR bare file, remakes (Dune 1984 vs 2021), number titles (1917, 2001), unicode (Amélie), CD1/CD2, featurettes/trailer, a RAR set, single episodes, a season pack, a complete series with Season folders, double episodes (S03E01E02, S01E01-E02), S00 specials, a daily show, anime absolute numbering, 1x01 and 304 numbering, plus junk (.torrent, .url, Thumbs.db, RARBG .exe/.txt).
- `source/incomplete/` .part / .!qB files the sorter must ignore.
- `source/manual/` non-torrent names: no year, Plex-style, "4x01 - Title", "Ep 1", "S2 Ep 5", a personal video.
- `destination/Movies` and `destination/TV Shows`, empty.
- `expected.json` the right answer for every file (role + title/year or show/season/episodes), for automated tests.

Options: `--clean` rebuilds (only deletes a folder this script made), `--real` makes real 5 s clips with ffmpeg so ffprobe works, `--scale N` makes files N times bigger.
