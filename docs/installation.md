# Installation

Media Manager is one container. It needs four folders:

| Inside the container | What goes there |
|---|---|
| `/media/incoming` | your downloads (torrent client output, manual copies) |
| `/media/movies` | the movie library |
| `/media/tv` | the TV library |
| `/config` | the app's own small files: `settings.json`, `auth.json`, `history.jsonl` |

These are the defaults. Mount more folders if you like (for example `/media/kids-movies` or a second download
folder) and add them in Settings under **Folders**, each with a name and a type (Unsorted, Movies or TV shows).

**Tip:** keep downloads and the libraries on the same dataset or share. Then a move is an instant rename, and
hardlinks work, so a torrent can keep seeding the original while the library gets a clean name. Across two
datasets a move becomes copy plus delete, and hardlink falls back to copy.

## The image

Every push to `main` builds the image with GitHub Actions (after the tests pass) and publishes it as
`ghcr.io/radioactivetoy/media-manager:latest`, for Intel/AMD (amd64) and ARM (arm64) NAS boxes. A release tag
`v1.2.3` also publishes `:1.2.3` and `:1.2`, and every build has a `:sha-abc1234` tag to pin an exact version.
You don't need to build anything yourself; `build: .` in `docker-compose.yml` is still there if you want to.

If pulling asks for a login, the package is still private: on GitHub open the repository's **Packages** →
**media-manager** → **Package settings** → **Change visibility** → Public (once).

## Docker Compose (any NAS or Linux host)

```sh
curl -O https://raw.githubusercontent.com/radioactivetoy/media-manager/main/docker-compose.yml
# edit the left side of each volume in docker-compose.yml, and user: if needed
docker compose up -d
```

Open `http://<nas-ip>:8080`. The first visit asks you to create a login. Then open **Settings** and add at least a
TMDB key (see [Metadata sites](metadata-sites.md)).

Update later with `docker compose pull && docker compose up -d`. Your settings, login and history live in the
`/config` volume and survive rebuilds.

## TrueNAS SCALE

1. Create datasets, or reuse existing ones: one for downloads, one for movies, one for TV, and a small one for
   config (for example `tank/apps/mediamgr`). Best: movies, TV and downloads under one parent dataset.
2. Image: `ghcr.io/radioactivetoy/media-manager`, tag `latest` (see [The image](#the-image)).
3. **Apps → Discover Apps → Custom App** (or the three-dot menu → *Install via YAML* and paste
   `docker-compose.yml`).
4. Mount the host paths:
   `/mnt/tank/media/downloads → /media/incoming`, `/mnt/tank/media/movies → /media/movies`,
   `/mnt/tank/media/tv → /media/tv`, `/mnt/tank/apps/mediamgr → /config`.
5. Port 8080. User and group 568 (the TrueNAS `apps` user) unless your media belongs to another user.
6. Give user 568 write access to all four datasets (Datasets → Permissions → add an ACL entry for `apps`,
   Modify, apply recursively).

## Unraid

Add a container from the Docker tab using the image `ghcr.io/radioactivetoy/media-manager:latest`, map the same four paths (for example
`/mnt/user/downloads`, `/mnt/user/media/movies`, `/mnt/user/media/tv`, `/mnt/user/appdata/mediamgr`), set the
user to `99:100` (nobody:users), and expose port 8080.

## Synology

Container Manager → Project → create from the repo folder with `docker-compose.yml`. Use the UID/GID of the user
that owns your media share (`id <user>` over SSH), and paths under `/volume1/...`.

## Behind a reverse proxy

The app serves plain HTTP on 8080. Put it behind Traefik, Caddy, Nginx Proxy Manager or the NAS's own proxy
for HTTPS. Keep the built-in login on unless the proxy already does authentication; only then set
`MM_AUTH_DISABLED=1`.

## On a Windows or Linux PC (without Docker)

Needs Python 3.11 or newer.

```sh
python -m venv .venv
.venv\Scripts\activate          # Windows   (Linux/macOS: . .venv/bin/activate)
pip install -e .
set MM_SOURCE_DIRS=D:\Downloads  # Linux/macOS: export MM_SOURCE_DIRS=...
set MM_MOVIES_DIR=D:\Movies
set MM_TV_DIR=D:\TV Shows
set MM_CONFIG_DIR=D:\mediamgr-config
mediamgr serve --host 127.0.0.1 --port 8080
```

To extract RAR and 7z releases from the page (the **Extract** button), install [7-Zip](https://www.7-zip.org/)
on Windows (it is found in Program Files automatically), or `unrar` / `7zip` on Linux and macOS. ZIP files work
without either. The Docker image already includes `unrar` and 7-Zip.

To try it with fake files first, double-click `run-demo.bat` (Windows). It builds a throwaway `test-media`
folder and opens the app on it; see [Development](development.md).
