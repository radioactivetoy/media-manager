# User guide

## The page

- **Top bar:** Sort, History and Settings, the sites in use (click it to change them), and Sign out.
- **Folders pane (left):** your incoming folders (*Incoming*) and both libraries as a tree. The number after a
  folder is how many videos are in it and below it. Folders with no videos are hidden unless you tick *show
  empty*. Drag the pane's edge to resize it.
- **Results pane (right):** the selected folder, the **Scan** button and, after a scan, everything found.

## Scan

Pick a folder in the tree and press **Scan**. *Include subfolders* (on by default) also looks inside every folder
below. Each video is read from its file name, or from its release folder's name when the file name is poor.
Samples, `incomplete` folders, unfinished downloads and junk are skipped. Compressed (RAR) releases are listed
at the top: extract them, then scan again.

Each title is then searched on the metadata site and gets a match score. Titles at 80% or more are ticked for
sorting; lower ones wait for you.

Folder names count too:

- A file with no usable name (`1x01.avi`, `03.mkv`, `movie.mkv`, `sparks-madmax720.mkv`) takes the title, year
  and season from its folders: `Breaking Bad/Season 2/03.mkv` is Breaking Bad S02E03.
- A good file name keeps its title and borrows only the year from a folder of the same name.
- A name with a dash (`David Gilmour - Live at Pompeii`) is searched whole first.
- When the first search is under 80%, the app also searches the parts either side of the dash and the release
  folder's own title, and keeps the surest result. Folders of your own (`Kids`, `complete`) are not used as names.

Titles already scanned keep their match: press the ↻ icon on a folder or title to look them up again.

### Remembered scans

The app remembers every scan, so you can move between folders without losing anything. Going back to a folder
shows its results straight away, with your ticks, **Change** picks and numbering edits as you left them. This is
kept by the server in `/config/cache.db`, so it survives closing the browser and restarting the app. Nothing is
written to the media folders until you sort.

- A video is forgotten once it is sorted, or when its file is gone. A file that changed (new size or date) is
  looked up again.
- Scanning a folder with *Include subfolders* also covers every folder below it: opening a subfolder later shows
  its results straight away.
- A **↻** icon marks what comes from memory. On a title, show or file it looks just that up again on the
  sites (and forgets your earlier pick for it). On a folder in the tree it looks the whole folder up again,
  keeping what you picked with **Change**.
- Anything unused for 30 days is forgotten. Change the number of days, or forget everything now, in Settings
  under *Remembered scans* (0 days keeps it until sorted or forgotten by hand).

## Ignore

**Ignore** on a title, or **⊘** on a folder in the tree (shown when you point at it), sets it aside: it is no
longer scanned, shown in the tree, sorted by watch folders or checked by Library health. Nothing changes on
disk. The **Ignored** tab of the folder lists what you set aside there; **Return** brings it back. The list is
kept in `/config/ignored.json`.

## Filters and views

The search box above the results filters titles and file names as you type. Press `/` to jump to it and Esc
to clear it.


The bar above the results has:

- **Filters:** All, Ready (good match), Check (unsure match), Not found, Sorted. The box next to them filters by
  title or file name.
- **Views** (your browser remembers the choice):
  - **List**: one compact row per title with thumbnail, site, match score and destination. TV shows and movies
    with several files fold out to their episodes or files; click the row or its arrow. Episodes are grouped by
    season when there's more than one. *Expand all / Collapse all* opens or closes every row, and the header
    checkbox selects everything shown.
  - **Details**: a card per title with poster, plot, destination and every file with its new name.
  - **Posters**: an artwork wall. Click a poster to open its details; tick its corner to select it.
- **Sort controls:** how many files are selected, the action (Move, Hardlink, Copy) and **Sort selected**.

## Fix a match

- **Change** (on a title) searches again for the whole title. You can change the type (movie or TV), the site,
  the search text and the year, then click the right result.
- **Edit** (on one file) fixes just that file. Pick the same show and set the season and episode numbers to fix
  numbering. Pick a different show and the other files that had the same match move with it, so a show never
  splits into two rows.
- **Search** appears on titles that weren't found.

## Details

**Details** shows everything gathered before you sort: plot, year, IDs on each site, ratings, the episode data
for that file, all artwork found (with a note when artwork is missing and why), the exact files that will be
written, and the `.nfo` text.

### Choosing artwork

By default the app takes the site's main poster and background, and fills the other types (clear logo, clear
art, banner, landscape, missing season posters) from Fanart.tv, preferring your language and then the most liked
image. Under **Artwork** in Details, a picture marked *N options* has alternatives: click it to see every image
found, and click one to use it. The app asks every artwork site you have set up, whichever site the title was
matched on: TMDB, TheTVDB, TVmaze (no key needed) and Fanart.tv, using the title's TMDB, IMDb or TheTVDB id.
So a title matched on Trakt or OMDb, which have no pictures, still gets the full choice. *Looked on* under the
pictures shows how many images each site gave, or why it gave none (no key, no id, or an error); *Search again*
asks them all again. In the picker, the source buttons filter by site. Your pick is
remembered for that title, so later episodes of the same show use it too, and the list and plan update straight
away. *Back to automatic* undoes the pick. Images already written to the library are not replaced; undo and sort
again to change them.

## Video details

After a scan the app reads each video file itself (with MediaInfo, built in) and shows badges such as
`2160p` `HEVC` `HDR10` `EAC3 Atmos 7.1` `EN/ES` on the title, or on each episode when they differ. **Details**
lists everything: container, size, length, video codec, resolution, HDR, bit depth, frame rate, every audio track
(language, codec, channels) and the subtitles inside the file. Turn it off in Settings (*Read video details*) if
your NAS is slow; the CLI has `mediamgr info FILE`.

## Sort

Tick what you want (per title or per file) and press **Sort selected**. For each video the app writes:

- the renamed video, plus its subtitles (`.en.srt`, `.es.srt`) and bonus videos (featurettes, trailers);
- a `.nfo` file for Kodi/Jellyfin/Emby (movie, show and episode);
- poster and fanart, season posters, episode thumbnails, and from Fanart.tv clear logo, clear art, banner and
  landscape images.

Nothing is overwritten. If the library already has that file, or another copy of the same movie or episode in
the same batch, it is skipped with a warning.

The sort runs in the background on the server: the files show **Waiting** and then **Sorted** as it goes, and
you can keep working, scan other folders or close the page. Follow it, or cancel it, in the **Jobs** tab (a badge
on the tab counts jobs still running). Cancel stops after the file in hand; what was already sorted stays sorted
and is in History.

**Move** renames the file into the library. **Hardlink** keeps the original for seeding and adds a second name
in the library at no extra space (only on the same disk; otherwise it copies). **Copy** leaves the original.

### Cleaning up download folders

After a **move**, the app removes the download folder the video came from once nothing of value is left in it,
so `incoming` does not fill up with empty release folders. It is careful on purpose:

- Only folders inside an Unsorted folder, never the Unsorted folder itself and never anything in a library.
- Only the release folder of what was sorted (`The.Matrix.1999.1080p.BluRay-GRP` for The Matrix) and the usual
  folders inside it (`Season 1`, `CD1`, `Subs`, `Sample`, `Screens`). A generic folder such as `complete`,
  `Kids` or `Downloads` always stays, even if only leftovers are in it.
- Only when every file left is known release junk: `.nfo`, `.txt`, `.sfv`, `.srr`, `.url`, `.exe`, `.par2`,
  `.torrent` and similar, pictures under 5 MB, `Thumbs.db`/`.DS_Store`, and sample videos. Anything else keeps
  the folder: another video, a subtitle that was not taken, a RAR set, a file still downloading (`.part`,
  `.!qB`), or a file of your own.
- A season pack goes with its last episode; until then the other episodes keep it.
- Hardlink and copy leave the original video behind, so the folder stays.

The files are not deleted outright: they go to `/config/backup` with the sort's History entry, and **Undo** puts
the folder back as it was. The sort's result says which folder was removed. Turn it off in
**Settings > Sorting** (`cleanup_sources`).

### Compressed releases (RAR, ZIP, 7z)

A release that is still packed shows as a grey row with **Extract first**; it can't be ticked. Press **Extract**
to unpack it next to the archive (in the background, as a job), and the folder is scanned again so the video
appears. The archive itself is kept, because a torrent may still be seeding it, and nothing is overwritten.
The Docker image includes `unrar` (every RAR version and multi-part set) and 7-Zip (ZIP, 7z). Running from
source on a PC, install 7-Zip (Windows) or unrar (Linux/macOS); ZIP files work without either.

### Sort preview (dry run)

**Sort selected** first shows the whole sort as a list: for each title what happens (Move, Hardlink, Copy,
Update metadata, Skipped or Can't sort), where it comes from and where it goes, and what else is written
(.nfo, pictures, subtitles), with any warnings. Filter by action, **Download report** saves it as a CSV file,
and nothing moves until you press **Sort**. The command line does the same: `mediamgr sort` without `--yes`.

### Several libraries

In Settings, under **Folders**, list as many folders as you like. Each has a name (shown in the folder tree) and a
type: *Unsorted* (incoming downloads), *Movies* or *TV shows*. With one Movies library, movies go there on their
own. With two or more (say *Movies* and *Kids movies*), a menu appears next to **Sort selected** and the sort waits
until you choose one; the same goes for TV shows.

### Sorting a title that is already in a library

Tick it and sort again (for example after **Change** or a new naming preset):

- **Same library** (or no library chosen): the video stays where it is, or is renamed if its name changes,
  and its `.nfo` files and pictures are rewritten.
- **Another library** chosen in the menu: the video is moved there, whatever the Move/Hardlink/Copy setting,
  with its own `.nfo`, thumbnail and subtitles. New pictures are written there, and the old folder's pictures
  are removed once no video is left in it.

Everything replaced or removed is kept in `/config/backup`, so **Undo** in History puts it all back.

## Automatic sorting

Off until you turn it on, in Settings under **Automatic sorting**. Only matches at least as sure as
*Sort only matches of at least* (default 90%) are sorted; everything else stays where it is and is listed in
**History** under *Waiting for you*, with the reason and an **Open** button. Every *Check every* minutes
(default 5) the app looks again; **Run now** in History does it straight away, and `mediamgr auto` does one run
from the command line.

- **Watch folders:** tick **Watch** on any Unsorted folder in Settings > Folders. Files changed in the last
  2 minutes are left for the next run, so nothing is moved while it is still being written. Uses *Action for
  watch folders* (or the default action). Hardlinked or copied originals are not sorted twice.
- **Torrents:** pick qBittorrent or Transmission, its address, user and password, and press **Test
  connection**. Only finished torrents with your tag (qBittorrent) or label (Transmission), `mediamgr` by
  default, are sorted, so you decide per torrent. Afterwards the tag is swapped for `mediamgr-sorted`, or for
  `mediamgr-check` when something in it needs you. Torrents are hardlinked by default so they keep seeding.
  The download folder must be one of your Unsorted folders; if the client sees it under another path (two
  containers), set **Path mapping**, e.g. `/downloads=/media/incoming`.
- With several Movies or TV shows libraries, set *Movies go to* / *TV shows go to*; until then those files wait
  for you.

## Data already in a folder (Local files)

Folders that already have Kodi-style `.nfo` files and pictures (from this app, Kodi, Jellyfin, Emby or
tinyMediaManager) are read as **Local files**: title, year, plot, IDs, poster, fanart, logos, season posters and
episode data.

- **Library folders:** scanning a Movies or TV shows folder shows that local data by default, marked
  *In library*, and nothing is ticked. To replace it, use **Change**, pick a site and a result, tick the title
  and press **Sort selected**: the video stays where it is (or is renamed if the name changes) and its `.nfo`
  files and pictures are overwritten. You can also just pick other pictures in Details and sort to write them.
  The files that were there are kept in `/config/backup`, so **Undo** in History puts them back.
- **Incoming folders:** files are still matched online as usual. If the folder has an `.nfo` for the video,
  **Change** offers *Local files (already in the folder)*; picking it sorts the video with that folder's own
  `.nfo` (copied as is) and pictures.

Scene release notes (`.nfo` files that aren't XML) are ignored.

## Library health

The **Health** page checks your Movies and TV shows folders when you press **Check libraries** (never on its own).
Open *What to check* to tick only some libraries or folders inside them (a ticked folder covers everything below it):

| Finds | What you can do |
|---|---|
| Not named like your naming | **Rename**: the video moves to its right name with its `.nfo`, pictures and subtitles |
| Leftover files (pictures, `.nfo`, subtitles whose video is gone) and empty folders | **Remove** |
| No `.nfo` file, no poster | **Open** it in Sort, then Change and sort it again |
| Same title twice | **Open** it and delete the copy you don't want |
| Missing episodes | shown for your information: gaps inside a season, or with *Compare with the sites* every aired episode the site lists, including whole seasons |
| Missing from a saga (with *Compare with the sites*) | shown for your information: the released movies of a saga (TMDB collection) you don't have |

Tick what to repair (or **Select all repairable**) and press **Repair selected**. Repairs go to History, and
removed files are kept in `/config/backup`, so **Undo** puts them back. Untick *Check names against your
naming* for a quicker check. *Compare with the sites* needs the shows' and movies' `.nfo` files to have an id for a
site you have set up (this app writes them), and is slower. A video renamed by hand in a folder with one `.nfo` is still matched to it.

## Jobs

Sorts and extractions run in the background, one after another, so a long copy across disks never ties up the
page. The **Jobs** tab shows each one with a progress bar, how many files were sorted, skipped or failed, and the
result of every file under **Show files**. **Cancel** stops after the file in hand. A badge on the tab counts the
jobs still running. The last 50 finished jobs are kept; **Clear finished** forgets them (History keeps the real
record). A job that was running when the app stopped shows as *interrupted*: what it sorted is in History, the
rest is still in its folder.

## History and undo

**History** lists every sort with its files. **Undo** puts the files back where they came from and removes the
metadata and artwork it created (and folders left empty).

## Settings

Folders, default action, the site for movies and for TV, the site keys, your languages in order of
preference (when a site has no plot, episode title or picture in the first one, the next is used), `.nfo` and artwork on/off,
naming templates, the smallest video size to consider, and how long scans are remembered. **Check keys** tests every key you entered and says
in plain words which ones work, saving any changes first. The **Save settings** bar stays at the bottom of the
window and says when something is not saved yet; leaving the page with unsaved changes asks first. A blank number
field keeps its saved value. The password can be changed at the bottom, and **Appearance** picks a dark or light
theme (or follows the system) and the **Size** of text, pictures and buttons for this browser. Automatic size
makes everything a bit larger on big screens (from about 1800 pixels wide). See [Configuration](configuration.md).

## Finding missing episodes in your own feeds

The app ships with no torrent sites. If you already run Prowlarr or Jackett, or use a private tracker, you can let Health search them:

1. Set up your torrent client under Settings → Automatic sorting → Torrent client.
2. Under Settings → Search feeds, add a feed. Type **Torznab** for Prowlarr/Jackett/trackers (the address looks like `http://prowlarr:9696/1/api` or Jackett's "Torznab Feed" link, with its API key in the key box). **RSS** feeds work too; they are filtered by title. Press Test.
3. Run Health with *Compare with the sites* on. Rows under *Missing episodes* get a **Find** button. It lists matching releases, most seeded first.
4. **Get** sends the release to your torrent client tagged with your sort tag (default `mediamgr`), so it is sorted by Automatic sorting when it finishes.

Nothing is sent to the client until you press Get. API keys are stored in `settings.json` like the other keys and never shown again.
