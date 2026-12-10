# Configuration

Settings come from three places, later ones winning:

1. built-in defaults,
2. environment variables (container settings),
3. the Settings page, saved to `/config/settings.json`.

`MM_PROVIDER`, `MM_FAKE_CATALOG`, `MM_AUTH_*` and `UMASK` are environment-only and are never saved to the file.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `MM_SOURCE_DIRS` | `/media/incoming` | incoming folders, comma separated |
| `MM_MOVIES_DIR` | `/media/movies` | movie library |
| `MM_TV_DIR` | `/media/tv` | TV library |

These three only set the starting folders. Once you save the **Folders** list in Settings (any number of folders,
each with a name and a type: `unsorted`, `movies` or `tv`), it is kept in `settings.json` as `folders` and wins
over these variables.
| `MM_CONFIG_DIR` | `/config` | where settings, login and history live |
| `MM_MODE` | `move` | `move`, `hardlink` or `copy` |
| `MM_MOVIE_PROVIDER` | `auto` | `tmdb`, `tvdb`, `trakt`, `omdb`, `anilist` |
| `MM_TV_PROVIDER` | `auto` | `tmdb`, `tvdb`, `tvmaze`, `trakt`, `omdb`, `anilist` |
| `MM_PROVIDER` | `auto` | force one site for both; `fake` is the offline demo catalog |
| `MM_FAKE_CATALOG` | | JSON catalog for the offline demo (used only when no real site is set up) |
| `TMDB_API_KEY` | | TMDB v3 key or v4 read token |
| `TVDB_API_KEY`, `TVDB_PIN` | | TheTVDB key, and subscriber PIN for user-supported keys |
| `TRAKT_CLIENT_ID` | | Trakt app Client ID |
| `OMDB_API_KEY` | | OMDb key |
| `FANART_API_KEY` | | Fanart.tv personal or project key |
| `MM_LANGUAGE` | `en-US` | languages for titles, plots and artwork, best first, e.g. `es-ES,en-US` |
| `MM_AUTH_USER`, `MM_AUTH_PASSWORD` | | set the login from the environment instead of the first-run page |
| `MM_AUTH_DISABLED` | | `1` turns login off (only behind a proxy that does its own login) |
| `UMASK` | `002` | permissions of files the app creates (`002`: group-writable) |

Keys entered in Settings are stored in `/config/settings.json` (readable only by the app's user) and shown
masked as "set". They are never sent anywhere except to their own site.

## Sorting settings

Set in Settings > Sorting and kept in `settings.json` (besides the naming ones below):

| Setting | Default | Meaning |
|---|---|---|
| `mode` | `move` | default action: `move`, `hardlink` or `copy` |
| `min_video_mb` | 0 | smaller videos are left out of scans |
| `cleanup_sources` | true | after a move, remove the download folder once only release junk is left in it (see the user guide, "Cleaning up download folders"); Undo restores it |

## Automatic sorting settings

Set in Settings > Automatic sorting and kept in `settings.json`:

| Setting | Default | Meaning |
|---|---|---|
| `folders[].watch` | false | per Unsorted folder: sort new downloads there on their own |
| `watch_minutes` | 5 | how often watch folders and the torrent client are checked |
| `auto_min_score` | 90 | only matches at least this sure (50 to 100) are sorted |
| `auto_mode` | (default action) | `move`, `hardlink` or `copy` for watch folders |
| `auto_movies_to`, `auto_tv_to` | | library name, needed when you have several of a kind |
| `torrent_client` | off | `qbittorrent` or `transmission` (3.0 or newer, for labels) |
| `torrent_url`, `torrent_user`, `torrent_password` | | the client's Web UI / RPC address and login |
| `torrent_tag` | `mediamgr` | only finished torrents with this tag or label are sorted |
| `torrent_done_tag`, `torrent_check_tag` | `mediamgr-sorted`, `mediamgr-check` | put on the torrent afterwards |
| `torrent_path_map` | | `client path=container path`, several separated by commas |
| `torrent_mode` | `hardlink` | keeps seeding |

## Naming presets

Settings → Sorting → **Naming preset** fills in the two templates below. Built in:

| Preset | Movie | Episode |
|---|---|---|
| Plex, Jellyfin, Emby, Kodi (standard) | `The Matrix (1999)/The Matrix (1999).mkv` | `Severance (2022)/Season 01/Severance - S01E01 - Good News About Hell.mkv` |
| Plex with IDs | `The Matrix (1999) {tmdb-603}/The Matrix (1999).mkv` | `Severance (2022) {tvdb-371980}/Season 01/...` |
| Jellyfin / Emby with IDs | `The Matrix (1999) [tmdbid-603]/...` | `Severance (2022) [tvdbid-371980]/Season 01/...` |
| Quality in the file name | `The Matrix (1999)/The Matrix (1999) - 1080p HEVC.mkv` | `... - Good News About Hell - 2160p HEVC Dolby Vision.mkv` |
| Year folders for movies | `1999/The Matrix (1999)/The Matrix (1999).mkv` | standard |
| A to Z folders | `M/The Matrix (1999)/...` | `S/Severance (2022)/Season 01/...` |
| Saga folders for movies | `The Matrix Collection/The Matrix (1999)/...` (movies in no saga stay at the top) | standard |
| Flat | `The Matrix (1999).mkv` (pictures named `The Matrix (1999)-poster.jpg`) | `Severance/Severance - S01E01 - ....mkv` |

Edit the templates to make your own; the box under them shows the result for two sample titles as you type.
**Save as my preset** keeps it under *My presets*; **Save settings** makes the selected one the default. On the Sort
page, the naming menu next to Move/Copy picks a preset for one sort without changing the default.

## Naming templates

Templates are paths relative to the library, without the extension. Default:

| Kind | Template | Result |
|---|---|---|
| Movie | `{title} ({year})/{title} ({year})` | `The Matrix (1999)/The Matrix (1999).mkv` |
| Episode | `{show} ({year})/Season {season:02d}/{show} - S{season:02d}E{episode} - {episode_title}` | `Severance (2022)/Season 01/Severance - S01E01 - Good News About Hell.mkv` |

Fields: movies `{title}`, `{year}`, `{edition}`, `{collection}` (the saga, from TMDB or the movie's `.nfo`; a saga
folder also gets the saga's poster and background); episodes `{show}`, `{year}` (first-aired year), `{season}`,
`{episode}` (already zero-padded; multi-episode files give `01-E02`), `{episode_title}`. Both: `{first}` (first
letter, ignoring The/A/An), `{tmdb}`, `{imdb}`, `{tvdb}` (episodes), `{plex_id}` (`{tmdb-603}`, TheTVDB for shows),
`{jellyfin_id}` (`[tmdbid-603]`), and from the video itself `{quality}` (`2160p HEVC HDR10`), `{resolution}`,
`{vcodec}`, `{hdr}`, `{acodec}`, `{channels}`. Empty fields disappear with their brackets. Python format specs such as
`{season:02d}` work. Titles are made safe for Windows and SMB shares: `:` becomes ` -`, `/` becomes `-`, and `<>"\|?*` are removed. A movie
split into parts gets ` - part1`, ` - part2`; extras go to `featurettes/`, `trailers/` and so on.

Keep the default if you use Plex, Jellyfin, Emby or Kodi: it is the layout they all read.

## Login

The first visit asks for a user name and a password (at least 8 characters). It is stored as a salted PBKDF2 hash
in `/config/auth.json`; sessions are signed cookies that last 30 days, and repeated wrong passwords are slowed
down. Reset it from the NAS shell:

```sh
docker exec -it mediamgr mediamgr set-password admin
```

Changing the password signs out every other session.

## Files in /config

| File | What |
|---|---|
| `settings.json` | everything changed in the Settings page, keys included |
| `auth.json`, `session.key` | the login hash and the cookie signing key |
| `history.jsonl` | one line per sort, used by History and Undo |
| `artwork.json` | the posters and other images you picked by hand, per title |
| `ignored.json` | files and folders you set aside with Ignore |
| `health.json` | the last library health check |
| `jobs.json` | the last 50 background jobs (sorts and extractions), shown in the Jobs tab |
| `auto.jsonl` | the last 300 automatic runs (watch folders and torrents), shown in History |
| `cache.db` (+ `-wal`, `-shm`) | remembered scans: matches, your picks, site answers and video details. Safe to delete; settings `cache_days` (default 30, 0 = keep) sets when unused entries are forgotten |
| `backup/` | `.nfo` files and pictures replaced when updating titles already in the library (for undo) |

Back up this folder with the rest of your app data. Never commit it to git (the repo's `.gitignore` excludes it).

## Permissions

The container runs as the user in `user:` (568:568 by default, the TrueNAS `apps` user). That user must be able
to read and delete in the incoming folder (for moves) and write in both libraries. New files get the group of the
folder and, with `UMASK=002`, are group-writable, so a media server in the same group can read them.

## Search feeds

`feeds` in `settings.json` (edited under Settings → Search feeds): a list of `{name, url, apikey, kind}` where `kind` is `torznab` or `rss`. Empty by default. See the user guide for how Health uses them.
