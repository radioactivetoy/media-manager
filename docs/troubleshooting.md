# Troubleshooting

## No posters or artwork

1. Look at the pill in the top bar. If it says *Offline demo catalog*, no real site is in use: add a key in
   Settings (TV works with TVmaze and no key).
2. Open **Details** on the title. The artwork note says what was found and why something is missing.
3. Press **Check keys** in Settings. A rejected key is named there.
4. Movies need a movie site (TMDB, TheTVDB, Trakt or OMDb) for Fanart.tv to find them; see
   [Metadata sites](metadata-sites.md#how-fanarttv-finds-artwork).
5. Make sure the NAS can reach the sites (`docker exec mediamgr python -c "import httpx;print(httpx.get('https://api.tvmaze.com').status_code)"`).
6. Press Ctrl+F5 after updating, so the browser loads the new page.

## Wrong or missing match

- Use **Change** on the title and search with a shorter title, without the year, or on another site.
- Anime with absolute numbers (`Show - 137`): search AniList, or set season and episode with **Edit**.
- Daily shows named by date (`Show.2024.03.14`) are looked up by air date on TVmaze.
- Badly named files inside a well-named release folder take the folder's name; rename the folder if both are bad.

## "Skipped: already in the library"

A file with that name, or another copy of the same movie/episode, is already there. Nothing is overwritten.
Delete or rename the old one if you want the new copy.

## Permission denied

The container user (`user:` in the compose file) needs write access to the libraries and delete access in the
incoming folder for moves. On TrueNAS add the `apps` user (568) to the datasets' ACL with Modify. See
[Configuration → Permissions](configuration.md#permissions).

## Hardlink became a copy

Hardlinks only work inside one filesystem. Put downloads and libraries on the same dataset or share.

## Extract is greyed out, or says no program was found

The app unpacks RAR and 7z with `unrar` or 7-Zip. The Docker image has both. Running from source on a PC,
install 7-Zip (Windows) or `unrar` (Linux/macOS) and restart the app. ZIP files never need either.

## A sort shows "interrupted" in Jobs

The app was stopped while that job ran. Everything it finished is in History (and can be undone); the rest of
the files are still in their folder, so scan it and sort them again.

## A download folder was not removed after sorting

On purpose: something in it is not known release junk (another video, a subtitle that was not taken, a RAR
set, a file still downloading or one of your own), the sort used hardlink or copy, or the folder is not named
after the title (generic folders such as `complete` always stay). See "Cleaning up download folders" in the user
guide. A folder that was removed comes back with **Undo** in History.

## Forgot the password

`docker exec -it mediamgr mediamgr set-password <user>`

## The page looks broken after an update

Restart the container (or `run-demo.bat`) and press Ctrl+F5.
