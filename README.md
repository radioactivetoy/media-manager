# Media Manager

**Docs:** [Installation](docs/installation.md) · [User guide](docs/user-guide.md) · [Configuration](docs/configuration.md) · [Metadata sites](docs/metadata-sites.md) · [Command line](docs/cli.md) · [Troubleshooting](docs/troubleshooting.md) · [Development](docs/development.md)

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

1. **Scan**: every video in the chosen folder, and in all its subfolders unless you switch off *Include subfolders*, is read from its file name (with [guessit](https://github.com/guessit-io/guessit)),
   using the release folder name when the file name is poor (`sparks-madmax720.mkv`). Samples, `incomplete/`
   folders, `.part`/`.!qB` files and junk are ignored. Packed releases (RAR, ZIP, 7z) are listed greyed out with an
   **Extract** button that unpacks them next to the archive.
2. **Match**: the title is searched on the metadata site and the best hit gets a confidence score. Matches of
   80% or more are pre-selected; the rest wait for you to confirm or pick another title. Picking a different title for one
   episode moves the rest of that show with it.
3. **Sort**: the plan is shown first (where each file goes). Then the sort runs in the background on the server;
   follow it, or cancel it, in the **Jobs** tab. Nothing is overwritten: if the library already has
   the file, or another copy of the same movie or episode, that item is skipped with a warning.

## Metadata sites

| Site | Covers | Key |
|---|---|---|
| [TMDB](https://www.themoviedb.org/settings/api) | movies and TV | free API key (v3 key or v4 read token) |
| [TheTVDB](https://thetvdb.com/api-information) | TV and movies, best episode ordering | API key (+ subscriber PIN for user keys) |
| [TVmaze](https://www.tvmaze.com/api) | TV | none |
| [Trakt](https://trakt.tv/oauth/applications) | movies and TV (no artwork) | free Client ID |
| [OMDb](https://www.omdbapi.com/apikey.aspx) | IMDb data, movies and TV | free key, 1,000 lookups a day |
| [AniList](https://anilist.co) | anime series and films, absolute episode numbers | none |
| [Fanart.tv](https://fanart.tv/get-an-api-key/) | extra artwork for any site: clear logo, clear art, banner, landscape, season posters | free key |

Pick the site for movies and for TV in Settings. **Automatic** takes the first site with a key (movies: TMDB,
TheTVDB, Trakt, OMDb; TV: TMDB, TheTVDB, TVmaze). The Change dialog can search any site for one title, which is
how you'd use AniList for an anime batch. AniDB is not included: its API needs a registered client and bans
clients that query too fast. The **Offline demo catalog** works with no network, for trying the app on test data.

**Details** on each title shows everything that was gathered before you sort: plot, IDs, ratings, the episode
data for that file, all artwork found, the exact files it will write and the .nfo text.

## Login

The first visit asks you to create a user name and password (stored as a salted hash in `/config/auth.json`).
Sessions last 30 days. Change the password in Settings, or reset it from the NAS shell:
`docker exec -it mediamgr mediamgr set-password <user>`. Set `MM_AUTH_USER`/`MM_AUTH_PASSWORD` to manage the
account from the container settings instead, or `MM_AUTH_DISABLED=1` only if a reverse proxy already handles login.

## Run it

### Docker compose (any NAS)

The image is built by GitHub Actions on every push to `main`:
`ghcr.io/radioactivetoy/media-manager:latest` (amd64 and arm64). Edit the volume paths in `docker-compose.yml`, then:

```sh
docker compose up -d
```

Open `http://<nas>:8080`. Add your TMDB key in **Settings** (or set `TMDB_API_KEY`).

### TrueNAS SCALE

Apps → Discover → **Custom App** (or *Install via YAML* and paste `docker-compose.yml`; image
`ghcr.io/radioactivetoy/media-manager:latest`). Mount your downloads dataset at `/media/incoming`, movies at `/media/movies`, TV at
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
| `MM_MOVIE_PROVIDER` / `MM_TV_PROVIDER` | `auto` | site for movies / TV: `tmdb`, `tvdb`, `tvmaze` (TV), `trakt`, `omdb`, `anilist` |
| `MM_PROVIDER` | `auto` | force one site for both (`fake` = offline demo catalog) |
| `TMDB_API_KEY`, `TVDB_API_KEY`, `TVDB_PIN`, `TRAKT_CLIENT_ID`, `OMDB_API_KEY`, `FANART_API_KEY` | | site keys (can also be entered in Settings) |
| `MM_LANGUAGE` | `en-US` | languages for titles, plots and artwork, best first, e.g. `es-ES,en-US` |
| `MM_AUTH_USER` / `MM_AUTH_PASSWORD` | | manage the login from the environment |
| `MM_AUTH_DISABLED` | | `1` turns the login off |
| `UMASK` | `002` | permissions of created files |

Anything changed in the Settings page is saved to `/config/settings.json` and wins over the environment
(except `MM_PROVIDER`, `MM_AUTH_*` and `UMASK`, which are environment-only).

## Command line

```sh
mediamgr scan /media/incoming            # what's there and what it matches (--no-recursive: this folder only)
mediamgr sort /media/incoming            # dry run: shows where things would go
mediamgr sort /media/incoming --yes      # sort everything matched with >= 80% confidence
mediamgr sort "/media/incoming/Some.Show.S01E01.mkv" --yes --mode hardlink
mediamgr history
mediamgr undo <id>
mediamgr set-password <user>             # create or reset the web login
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

## Known gaps in this version

- Anime with absolute episode numbers is treated as season 1 (matches AniList); for TMDB/TheTVDB seasons, set the
  season and episode by hand with Edit on that file.
- Daily shows (named by air date) are looked up by date on TVmaze only.
- Torrent-client tagging (qBittorrent/Transmission) is only tested against simulated clients so far.
- Extracting RAR needs `unrar` or 7-Zip: the Docker image has both; on a PC install 7-Zip (ZIP works without it).
- Leftover junk (`.nfo`, `.txt`, `.exe`, tracker images) stays in the download folder; nothing is deleted there.
