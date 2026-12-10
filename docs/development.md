# Development

## Run from source

```sh
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e '.[test]'
pytest
```

The tests generate a small fake library, then check name parsing, matching, sorting, undo, the web API with
login, and each metadata site's mapping against recorded answers (no network needed).

## Demo with fake media

Windows: double-click `run-demo.bat`. It creates `.venv`, installs the app, builds `test-media/`, and opens
`http://127.0.0.1:8080` on it. Real site keys you add in Settings are used; without them, movies use the offline
catalog and TV uses TVmaze.

Any OS:

```sh
python tools/gen_test_media.py test-media --clean
python tools/catalog_from_expected.py test-media/expected.json test-media/catalog.json
MM_SOURCE_DIRS=test-media/source MM_MOVIES_DIR=test-media/destination/Movies \
MM_TV_DIR="test-media/destination/TV Shows" MM_CONFIG_DIR=test-media/config \
MM_FAKE_CATALOG=test-media/catalog.json mediamgr serve --port 8080
```

Add `MM_PROVIDER=fake` to stay fully offline. `test-media/` is in `.gitignore`.

### Test media generator

`tools/gen_test_media.py ROOT [--clean] [--real] [--scale N]` writes about 100 torrent-style and hand-named
files (movies, multi-part films, extras, samples, subtitles, season packs, anime, daily shows, RAR sets,
incomplete downloads, junk) under `ROOT/source/{complete,incomplete,manual}`, an empty
`ROOT/destination/{Movies,TV Shows}`, and `ROOT/expected.json` with the right answer for each file. `--real`
makes playable clips with ffmpeg; `--clean` only deletes a tree it created itself. Details in
[tools/README-test-media.md](../tools/README-test-media.md).

## Code layout

| Path | What |
|---|---|
| `mediamgr/jobs.py` | background job queue: sorts and extractions run one at a time, with progress and cancel |
| `mediamgr/extract.py` | unpacks RAR/ZIP/7z releases with unrar, 7-Zip, bsdtar or unar (ZIP also with Python) |
| `mediamgr/scanner.py` | finds videos, reads names with guessit, attaches subtitles and extras, flags RAR sets |
| `mediamgr/matcher.py` | scores search results against the guessed title and year |
| `mediamgr/providers/` | one module per site, all returning the same `Match`/`MovieMeta`/`ShowMeta`/`EpisodeMeta`; `__init__.py` picks sites and adds Fanart.tv art |
| `mediamgr/mediainfo.py` | reads resolution, codecs and tracks from the files (pymediainfo, ffprobe fallback) |
| `mediamgr/providers/local.py` | the Local files source: existing `.nfo` files and pictures |
| `mediamgr/naming.py`, `nfo.py` | target paths from templates; Kodi `.nfo` files |
| `mediamgr/organizer.py` | plans and executes moves/links/copies, artwork, history journal and undo |
| `mediamgr/service.py` | glue used by both the web page and the CLI |
| `mediamgr/web.py`, `auth.py` | FastAPI app, login, JSON API |
| `mediamgr/static/` | the single-page web interface (plain HTML, CSS, JavaScript; no build step) |
| `mediamgr/cli.py` | the `mediamgr` command |
| `tools/` | test media generator and demo catalog builder |

## API

All under `/api`, JSON, login cookie required: `browse`, `scan`, `search`, `sites`, `details`, `plan`, `execute`,
`history`, `undo/{id}`, `config` (GET/PUT), `check-keys`, `password`, `poster` (image proxy). `/healthz` is open.

## Docker image

`docker build -t mediamgr .` builds a `python:3.13-slim` image that runs as UID 568, with `unrar` and 7-Zip
for the Extract button.

`.github/workflows/docker.yml` runs the tests and `node --check` on every push and pull request, then builds the
image for amd64 and arm64 and (except for pull requests) pushes it to `ghcr.io/radioactivetoy/media-manager` with
the tags `latest` (main), `X.Y.Z` / `X.Y` / `X` (git tags `vX.Y.Z`, which must match `mediamgr.__version__`) and `sha-<commit>`, and checks that it starts and has
the unpackers.
