# Command line

The same engine as the web page, for scripts and automation. In the container: `docker exec mediamgr mediamgr ...`.

```text
mediamgr serve [--host 0.0.0.0] [--port 8080]      run the web page (the container's default command)
mediamgr scan PATH [--json] [--no-match] [--no-recursive]
mediamgr sort PATH [--yes] [--mode move|hardlink|copy] [--min-confidence 0.8] [--no-recursive]
              [--movies LIBRARY] [--tv LIBRARY]
mediamgr info FILE... [--json]                        resolution, codecs, audio/subtitle tracks
mediamgr auto                                         one run of watch folders and tagged torrents
mediamgr history [--limit 50]
mediamgr undo ID
mediamgr set-password USER [--password ...]
```

- **scan** lists every video found under PATH, how its name was read, and the best match with its score.
  `--no-match` only reads names (no network). `--json` prints machine-readable output.
- **sort** is a dry run unless you pass `--yes`: it prints where each file would go. With `--yes` it sorts
  every file whose match score is at least `--min-confidence`; the rest are listed for you to do in the web page.
  PATH can be a folder or one file. With several Movies or TV shows libraries, say which one with
  `--movies NAME` / `--tv NAME` (the name from Settings, or the path); otherwise those files are listed as needing it.
- **auto** does one run of the automatic sorting (watch folders and tagged torrents), as set up in Settings.
  The web server already does this every few minutes; use it from cron if you prefer.
- **history** shows past sorts with their IDs; **undo ID** reverses one.
- **set-password** creates or resets the web login (asks for the password when `--password` is omitted).

Settings (folders, sites, keys) come from the environment and `/config/settings.json`, as for the web page.
Errors print `error: ...` and exit with status 1.

## Torrent client hooks

Sort each download as soon as it finishes (only confident matches; unsure ones wait in the web page).

**qBittorrent** (same host or same container network) → Options → Downloads → *Run external program on torrent
finished*:

```sh
docker exec mediamgr mediamgr sort "%F" --yes --mode hardlink
```

`%F` is the content path. Paths must be the ones the Media Manager container sees, so mount the downloads at the
same path in both containers. Use `hardlink` to keep seeding.

**Transmission:** set `script-torrent-done-filename` to a script that runs
`docker exec mediamgr mediamgr sort "$TR_TORRENT_DIR/$TR_TORRENT_NAME" --yes --mode hardlink`.

## Cron

Every hour, sort whatever is confidently matched:

```cron
0 * * * * docker exec mediamgr mediamgr sort /media/incoming --yes >> /var/log/mediamgr.log 2>&1
```

On TrueNAS: System → Advanced → Cron Jobs.
