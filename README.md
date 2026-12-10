# Media Manager

Sorts downloaded movies and TV episodes into a clean library. You browse your incoming folder in a web page,
check what each file was matched to, and press **Sort**: the video is renamed and moved (or hardlinked/copied)
together with its subtitles and bonus videos, and a Kodi/Jellyfin `.nfo` file plus poster and fanart are written
next to it. Every sort is logged and can be undone.

Runs as one container on any NAS (TrueNAS, Unraid, Synology, plain Docker). There's also a command line
for scripts and torrent "on complete" hooks.

## What it produces

```
Movies/
  The Matrix (1999)/
    The Matrix (1999).mkv
    The Matrix (1999).en.srt
    The Matrix (1999).es.srt
    The Matrix (1999).nfo
    poster.jpg  fanart.jpg
  The Godfather (1972)/
    The Godfather (1972) - part1.avi
    The Godfather (1972) - part2.avi
  Interstellar (2014)/
    featurettes/...  trailers/...
TV Shows/
  Severance (2022)/
    tvshow.nfo  poster.jpg  fanart.jpg  season01-poster.jpg
    Season 01/
      Severance - S01E01 - Good News About Hell.mkv
      Severance - S01E01 - Good News About Hell.en.srt
      Severance - S01E01 - Good News About Hell.nfo
      Severance - S01E01 - Good News About Hell-thumb.jpg
```

This is the layout Plex, Jellyfin, Emby and Kodi all read. The naming templates can be changed in Settings.

## How it decides

1. **Scan**: every video under the chosen folder is read from its file name (with [guessit](https://github.com/guessit-io/guessit)),
   using the release folder name when the file name is poor (`sparks-madmax720.mkv`). Samples, `incomplete/`
   folders, `.part`/`.!qB` files and junk are ignored; RAR releases are flagged for extracting.
2. **Match**: the title is searched on the metadata site and the best hit gets a confidence score. Matches of
   80% or more are pre-selected; the rest wait for you to confirm or pick another title. Picking a title for one
   episode applies it to the other files of the same show.
3. **Sort**: the plan is shown first (where each file goes). Nothing is overwritten: if the library already has
   the file, or another copy of the same movie or episode, that item is skipped with a warning.

## Metadata sites

| Site | Covers | Key |
|---|---|---|
| [TMDB](https://www.themoviedb.org/settings/api) | movies and TV | free API key (v3 key or v4 read token) |
| [TVmaze](https://www.tvmaze.com/api) | TV only | none |

With **Automatic** (the default), TMDB is used for everything once a key is set; without a key, TV uses TVmaze
and movies ask for a key. The **Offline demo catalog** works with no network, for trying the app on test data.

## Run it

### Docker compose (any NAS)

Edit the volume paths in `docker-compose.yml`, then:

```sh
docker compose up -d --build
```

Open `http://<nas>:8080`. Add your TMDB key in **Settings** (or set `TMDB_API_KEY`).

### TrueNAS SCALE

Apps → Discover → **Custom App** (or *Install via YAML* and paste `docker-compose.yml` with `image:` pointing at
your built image). Mount your downloads dataset at `/media/incoming`, movies at `/media/movies`, TV at
`/media/tv`, and a small dataset at `/config`. The container runs as user 568 (TrueNAS `apps`); change `user:` if
your media datasets belong to someone else.

**Keep downloads and library on the same dataset/share** if you can: then a move is an instant rename and
hardlinks work, so a torrent can keep seeding the original while the library gets its own name.

### Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `MM_SOURCE_DIRS` | `/media/incoming` | incoming folders, comma separated |
| `MM_MOVIES_DIR` | `/media/movies` | movie library |
| `MM_TV_DIR` | `/media/tv` | TV library |
| `MM_CONFIG_DIR` | `/config` | settings.json and history.jsonl |
| `MM_MODE` | `move` | `move`, `hardlink` (falls back to copy across disks) or `copy` |
| `MM_PROVIDER` | `auto` | `auto`, `tmdb`, `tvmaze`, `fake` |
| `TMDB_API_KEY` | | TMDB key |
| `MM_LANGUAGE` | `en-US` | language for titles and plots (TMDB) |
| `MM_AUTH_USER` / `MM_AUTH_PASSWORD` | | turn on a login for the web page |
| `UMASK` | `002` | permissions of created files |

Anything changed in the Settings page is saved to `/config/settings.json` and wins over the environment.

## Command line

```sh
mediamgr scan /media/incoming            # what's there and what it matches
mediamgr sort /media/incoming            # dry run: shows where things would go
mediamgr sort /media/incoming --yes      # sort everything matched with >= 80% confidence
mediamgr sort "/media/incoming/Some.Show.S01E01.mkv" --yes --mode hardlink
mediamgr history
mediamgr undo <id>
```

Inside the container: `docker exec mediamgr mediamgr sort /media/incoming --yes`. qBittorrent can call this on
completion ("Run external program") if it runs on the same host.

## Development and tests

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e '.[test]'
pytest                                   # generates the fake library and checks parsing, sorting, undo, API

# try the UI against fake media, no network needed
python tools/gen_test_media.py test-media
python tools/catalog_from_expected.py test-media/expected.json test-media/catalog.json
MM_SOURCE_DIRS=test-media/source MM_MOVIES_DIR=test-media/destination/Movies \
MM_TV_DIR="test-media/destination/TV Shows" MM_CONFIG_DIR=test-media/config \
MM_PROVIDER=fake MM_FAKE_CATALOG=test-media/catalog.json mediamgr serve --port 8080
```

`tools/gen_test_media.py` builds about 100 torrent-style and hand-named files with an `expected.json` answer key
(see `tools/README-test-media.md`).

## Known gaps in this first version

- Anime with absolute episode numbers is treated as season 1; long-running shows split into seasons need the
  season and episode set by hand in the match dialog.
- Daily shows (named by air date) are looked up by date on TVmaze only.
- No automatic watching of the incoming folder yet; use the CLI from your torrent client or a cron job.
- Leftover junk (`.nfo`, `.txt`, `.exe`, tracker images) stays in the download folder; nothing is deleted there.
