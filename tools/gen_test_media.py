#!/usr/bin/env python3
"""Generate a fake media library for testing the TV show / movie sorter.

Creates:
  <root>/source/complete/...     finished downloads (torrent-style + hand-named)
  <root>/source/incomplete/...   in-progress downloads the sorter must ignore
  <root>/source/manual/...       non-torrent stuff (rips, phone copies, Plex-style)
  <root>/destination/Movies/     empty sorted targets
  <root>/destination/TV Shows/
  <root>/expected.json           ground truth for every file (for automated tests)

Python 3.8+ standard library only. If ffmpeg is installed, --real makes the
videos real, probe-able clips (ffprobe can read duration/resolution);
otherwise files are placeholders filled with zeros behind a container header.

Usage:
  python gen_test_media.py ./test-media            # build
  python gen_test_media.py ./test-media --clean    # wipe and rebuild
  python gen_test_media.py ./test-media --real     # real clips via ffmpeg
  python gen_test_media.py ./test-media --scale 4  # 4x bigger files
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MARKER = ".fake-media-root"
MiB = 1024 * 1024

# Sizes in MiB at --scale 1. Kept small on purpose; the ratios are what matter
# (a sample is always much smaller than the feature it comes from).
SIZE = {"movie": 4.0, "episode": 2.0, "extra": 1.0, "sample": 0.25}

# A few bytes so `file`/libmagic-style sniffing sees the right container.
HEADERS = {
    ".mkv": bytes.fromhex("1A45DFA3"),
    ".webm": bytes.fromhex("1A45DFA3"),
    ".mp4": bytes.fromhex("0000001866747970") + b"isom",
    ".m4v": bytes.fromhex("0000001866747970") + b"M4V ",
    ".avi": b"RIFF\x00\x00\x00\x00AVI LIST",
    ".ts": b"\x47\x40\x00\x10",
    ".wmv": bytes.fromhex("3026B2758E66CF11"),
}

# ---------------------------------------------------------------------------
# Case definitions. Each entry: (relative path, role, expected-metadata dict).
# role: main | sample | extra | subtitle | nfo | image | junk | archive | incomplete
# expected: what a correct parser should conclude (None for junk).
# ---------------------------------------------------------------------------

def M(title, year, **kw):
    return {"type": "movie", "title": title, "year": year, **kw}


def E(show, season, episodes, year=None, **kw):
    if isinstance(episodes, int):
        episodes = [episodes]
    d = {"type": "episode", "show": show, "season": season, "episodes": episodes}
    if year:
        d["show_year"] = year
    d.update(kw)
    return d


CASES = []


def add(path, role, expected=None, note=None):
    CASES.append({"path": path, "role": role, "expected": expected, "note": note})


C = "source/complete/"

# ---- Movies: classic scene release folder with sample, nfo, subs ----------
d = C + "The.Matrix.1999.1080p.BluRay.x264-SPARKS/"
mx = M("The Matrix", 1999)
add(d + "the.matrix.1999.1080p.bluray.x264-sparks.mkv", "main", mx)
add(d + "Sample/the.matrix.1999.1080p.bluray.x264-sparks-sample.mkv", "sample", mx)
add(d + "the.matrix.1999.1080p.bluray.x264-sparks.nfo", "nfo", mx)
add(d + "Subs/English.srt", "subtitle", {**mx, "lang": "en"})
add(d + "Subs/Spanish.srt", "subtitle", {**mx, "lang": "es"})

# ---- Movie: bare file, 4K HDR, lots of tags ------------------------------
add(C + "Inception.2010.2160p.UHD.BluRay.x265.10bit.HDR.DTS-HD.MA.5.1-SWTYH.mkv",
    "main", M("Inception", 2010))

# ---- Movie: YTS-style with brackets, promo image, sidecar srt ------------
d = C + "Parasite (2019) [1080p] [BluRay] [5.1] [YTS.MX]/"
pa = M("Parasite", 2019)
add(d + "Parasite.2019.1080p.BluRay.x264.AAC5.1-[YTS.MX].mp4", "main", pa)
add(d + "Parasite.2019.1080p.BluRay.x264.AAC5.1-[YTS.MX].srt", "subtitle", {**pa, "lang": "en"})
add(d + "www.YTS.MX.jpg", "junk", note="tracker promo image, not artwork")

# ---- Movie: RARBG-style with numbered subs and junk ----------------------
d = C + "Blade.Runner.2049.2017.1080p.BluRay.x265-RARBG/"
br = M("Blade Runner 2049", 2017)
add(d + "Blade.Runner.2049.2017.1080p.BluRay.x265-RARBG.mp4", "main", br,
    "year-like number in title")
add(d + "Subs/2_English.srt", "subtitle", {**br, "lang": "en"})
add(d + "Subs/3_English.srt", "subtitle", {**br, "lang": "en", "sdh": True})
add(d + "Subs/14_French.srt", "subtitle", {**br, "lang": "fr"})
add(d + "RARBG.txt", "junk")
add(d + "RARBG_DO_NOT_MIRROR.exe", "junk", note="must never be moved or run")

# ---- Movie: title that starts with a number / looks like a year ----------
add(C + "2001.A.Space.Odyssey.1968.REMASTERED.1080p.BluRay.x264-AMIABLE.mkv",
    "main", M("2001: A Space Odyssey", 1968))
add(C + "1917.2019.720p.WEB-DL.x264-EVO.mkv", "main", M("1917", 2019),
    "title is itself a year")

# ---- Movies: same title, different years (remakes) -----------------------
add(C + "Dune.2021.1080p.HMAX.WEB-DL.DDP5.1.Atmos.H.264-CMRG.mkv", "main", M("Dune", 2021))
add(C + "Dune.1984.EXTENDED.720p.BluRay.x264-HD4ME.mkv", "main",
    M("Dune", 1984, edition="Extended"))

# ---- Movie: non-English / unicode -----------------------------------------
d = C + "Le.Fabuleux.Destin.d'Amélie.Poulain.2001.FRENCH.1080p.BluRay.x264-UTT/"
am = M("Amélie", 2001, original_title="Le Fabuleux Destin d'Amélie Poulain")
add(d + "Le.Fabuleux.Destin.d'Amélie.Poulain.2001.FRENCH.1080p.BluRay.x264-UTT.mkv", "main", am)
add(d + "Le.Fabuleux.Destin.d'Amélie.Poulain.2001.FRENCH.1080p.BluRay.x264-UTT.en.srt",
    "subtitle", {**am, "lang": "en"})

# ---- Movie: multi-part CD1/CD2 (old DivX style) ---------------------------
d = C + "The.Godfather.1972.DVDRip.XviD-FiCO/"
gf = M("The Godfather", 1972)
add(d + "fico-godfather-cd1.avi", "main", {**gf, "part": 1})
add(d + "fico-godfather-cd2.avi", "main", {**gf, "part": 2})
add(d + "fico-godfather.nfo", "nfo", gf)

# ---- Movie: with extras / featurettes -------------------------------------
d = C + "Interstellar.2014.IMAX.1080p.BluRay.DTS.x264-HDMaNiAcS/"
it = M("Interstellar", 2014, edition="IMAX")
add(d + "Interstellar.2014.IMAX.1080p.BluRay.DTS.x264-HDMaNiAcS.mkv", "main", it)
add(d + "Featurettes/The Science of Interstellar.mkv", "extra", it)
add(d + "Featurettes/Plotting an Interstellar Journey.mkv", "extra", it)
add(d + "Interstellar.2014.IMAX.1080p.BluRay.DTS.x264-HDMaNiAcS-trailer.mkv", "extra", it)
add(d + "poster.jpg", "image", it, "real artwork that can be kept")

# ---- Movie: sample named with prefix, in same folder ---------------------
d = C + "Mad.Max.Fury.Road.2015.720p.BluRay.x264-SPARKS/"
mm = M("Mad Max: Fury Road", 2015)
add(d + "sparks-madmax720.mkv", "main", mm, "file name gives little info; use folder name")
add(d + "sample-sparks-madmax720.mkv", "sample", mm)

# ---- Movie: scene RAR set (sorter should flag, not move blindly) ----------
d = C + "Arrival.2016.1080p.BluRay.x264-SPARKS/"
ar = M("Arrival", 2016)
add(d + "arrival.2016.1080p.bluray.x264-sparks.rar", "archive", ar)
for i in range(3):
    add(d + f"arrival.2016.1080p.bluray.x264-sparks.r{i:02d}", "archive", ar)
add(d + "arrival.2016.1080p.bluray.x264-sparks.sfv", "junk")

# ---- TV: single episode, bare file ---------------------------------------
add(C + "Breaking.Bad.S01E01.720p.BluRay.x264-DEMAND.mkv", "main",
    E("Breaking Bad", 1, 1))

# ---- TV: single episode in folder, with country code, nfo, sample --------
d = C + "The.Office.US.S02E03.Office.Olympics.1080p.WEB-DL.DDP5.1.H.264-NTb/"
of = E("The Office", 2, 3, country="US", episode_title="Office Olympics")
add(d + "The.Office.US.S02E03.Office.Olympics.1080p.WEB-DL.DDP5.1.H.264-NTb.mkv", "main", of)
add(d + "The.Office.US.S02E03.Office.Olympics.1080p.WEB-DL.DDP5.1.H.264-NTb.nfo", "nfo", of)
add(d + "Sample/sample.mkv", "sample", of)

# ---- TV: season pack with per-episode subs folders (RARBG layout) --------
d = C + "Severance.S01.2160p.ATVP.WEB-DL.DDP5.1.HDR.H.265-FLUX/"
for ep in range(1, 10):
    name = f"Severance.S01E{ep:02d}.2160p.ATVP.WEB-DL.DDP5.1.HDR.H.265-FLUX"
    add(d + name + ".mkv", "main", E("Severance", 1, ep))
    add(d + f"Subs/{name}/2_English.srt", "subtitle", E("Severance", 1, ep, lang="en"))

# ---- TV: complete series with Season folders ------------------------------
d = C + "Fawlty.Towers.Complete.Series.1080p.BluRay.x265-PoOlLa/"
for s in (1, 2):
    for ep in range(1, 7):
        add(d + f"Season {s}/Fawlty.Towers.S{s:02d}E{ep:02d}.1080p.BluRay.x265-PoOlLa.mkv",
            "main", E("Fawlty Towers", s, ep))

# ---- TV: multi-episode files (two notations) -----------------------------
add(C + "Friends.S03E01E02.1080p.BluRay.x264-ROVERS.mkv", "main",
    E("Friends", 3, [1, 2]), "SxxEyyEzz double episode")
add(C + "Lost.S01E01-E02.Pilot.720p.BluRay.x264-SiNNERS.mkv", "main",
    E("Lost", 1, [1, 2], episode_title="Pilot"), "SxxEyy-Ezz double episode")

# ---- TV: same title, different years --------------------------------------
add(C + "Battlestar.Galactica.2003.S01E01.33.720p.BluRay.x264-SiNNERS.mkv", "main",
    E("Battlestar Galactica", 1, 1, year=2003, episode_title="33"),
    "episode title is a number")
add(C + "Doctor.Who.2005.S01E01.Rose.DVDRip.XviD-iNTERNAL.avi", "main",
    E("Doctor Who", 1, 1, year=2005, episode_title="Rose"))

# ---- TV: specials (season 0) ---------------------------------------------
add(C + "Sherlock.S00E01.The.Abominable.Bride.1080p.BluRay.x264-SHORTBREHD.mkv", "main",
    E("Sherlock", 0, 1, episode_title="The Abominable Bride"))

# ---- TV: daily / date-based ----------------------------------------------
add(C + "The.Daily.Show.2026.11.20.Some.Guest.720p.WEB.h264-EDITH.mkv", "main",
    {"type": "episode", "show": "The Daily Show", "air_date": "2026-11-20"},
    "date-based, no SxxEyy")

# ---- TV: anime fansub, absolute numbering ---------------------------------
d = C + "[SubsPlease] Sousou no Frieren (01-04) (1080p) [Batch]/"
for ep in range(1, 5):
    add(d + f"[SubsPlease] Sousou no Frieren - {ep:02d} (1080p) [{0xA1B2C3D0 + ep:08X}].mkv",
        "main", {"type": "episode", "show": "Frieren: Beyond Journey's End",
                 "alt_show": "Sousou no Frieren", "absolute_episode": ep},
        "absolute numbering, CRC in brackets")

# ---- TV: old-style 1x01 and 101 numbering ---------------------------------
add(C + "scrubs.1x01.my_first_day.dvdrip-xvid.avi", "main",
    E("Scrubs", 1, 1, episode_title="My First Day"), "NxNN numbering, underscores")
add(C + "the.simpsons.304.hdtv-lol.avi", "main",
    E("The Simpsons", 3, 4), "3-digit SEE numbering (guessable but ambiguous)")

# ---- Junk that lives next to downloads ------------------------------------
add(C + "Thumbs.db", "junk")
add(C + ".DS_Store", "junk")
add(C + "Severance.S01.2160p.ATVP.WEB-DL.DDP5.1.HDR.H.265-FLUX.torrent", "junk")
add(C + "Downloaded from TorrentSite.url", "junk")

# ---- Incomplete downloads (must be ignored) -------------------------------
I = "source/incomplete/"
add(I + "Oppenheimer.2023.1080p.BluRay.x264-SPARKS/oppenheimer.2023.1080p.bluray.x264-sparks.mkv.part",
    "incomplete", M("Oppenheimer", 2023))
add(I + "The.Bear.S03E01.1080p.WEB.h264-ETHEL.mkv.!qB", "incomplete", E("The Bear", 3, 1))
add(I + "Shogun.2024.S01E01.2160p.WEB.H265-SuccessfulCrab.mkv", "incomplete",
    E("Shogun", 1, 1, year=2024), "looks complete but sits in incomplete/")

# ---- Manual / non-torrent names -------------------------------------------
N = "source/manual/"
add(N + "the matrix.mp4", "main", M("The Matrix", 1999),
    "no year, lowercase (duplicate of a torrent copy)")
add(N + "Spirited Away.mkv", "main", M("Spirited Away", 2001), "no year at all")
add(N + "Toy Story 3 (2010).mkv", "main", M("Toy Story 3", 2010), "already Plex-style")
add(N + "Toy Story 3 (2010).en.srt", "subtitle", M("Toy Story 3", 2010, lang="en"))
add(N + "Amelie DVD rip.m4v", "main", M("Amélie", 2001), "accent missing, no year")
add(N + "Seinfeld - Season 4/Seinfeld - 4x01 - The Trip (1).mp4", "main",
    E("Seinfeld", 4, 1, episode_title="The Trip (1)"))
add(N + "Seinfeld - Season 4/Seinfeld - 4x02 - The Trip (2).mp4", "main",
    E("Seinfeld", 4, 2, episode_title="The Trip (2)"))
add(N + "Planet Earth II/Planet Earth II - Ep 1 - Islands.mkv", "main",
    E("Planet Earth II", 1, 1, episode_title="Islands"), "'Ep N', no season")
add(N + "Planet Earth II/Planet Earth II - Ep 2 - Mountains.mkv", "main",
    E("Planet Earth II", 1, 2, episode_title="Mountains"))
add(N + "Kids/Bluey S2 Ep 5 Dance Mode.mp4", "main",
    E("Bluey", 2, 5, year=2018, episode_title="Dance Mode"), "spaces, 'S2 Ep 5'")
add(N + "VTS_01_1.VOB", "junk", note="stray DVD rip piece, no info")
add(N + "holiday video 2023.mp4", "main", {"type": "unknown"},
    "personal video, should end up unmatched")

VIDEO_EXT = {".mkv", ".mp4", ".m4v", ".avi", ".ts", ".wmv", ".webm", ".VOB"}

# ---------------------------------------------------------------------------


def size_for(case, scale):
    role = case["role"]
    ext = Path(case["path"]).suffix
    if role == "sample":
        mib = SIZE["sample"]
    elif role == "extra":
        mib = SIZE["extra"]
    elif role in ("main", "incomplete"):
        exp = case["expected"] or {}
        mib = SIZE["episode"] if exp.get("type") == "episode" else SIZE["movie"]
    elif role == "archive":
        mib = SIZE["movie"] / 4
    else:
        return None  # small text/binary sidecar
    if ext not in VIDEO_EXT and role != "archive":
        mib = 0.1  # .part / .!qB keep a video size below
    if case["path"].endswith((".part", ".!qB")) or role == "incomplete":
        mib = (SIZE["episode"] if (case["expected"] or {}).get("type") == "episode"
               else SIZE["movie"]) * 0.6
    return int(mib * scale * MiB)


def sidecar_bytes(case):
    p = case["path"]
    ext = Path(p).suffix.lower()
    if ext == ".srt":
        return (b"1\n00:00:01,000 --> 00:00:04,000\nFake subtitle line for testing.\n\n"
                b"2\n00:00:05,000 --> 00:00:08,000\nSecond line.\n")
    if ext == ".nfo":
        return f"Fake NFO for {Path(p).parent.name}\nhttps://www.imdb.com/title/tt0000000/\n".encode()
    if ext in (".jpg", ".jpeg", ".png"):
        return bytes.fromhex("FFD8FFE000104A46494600") + b"\x00" * 64 + bytes.fromhex("FFD9")
    if ext == ".url":
        return b"[InternetShortcut]\nURL=https://example.invalid/\n"
    if ext == ".txt":
        return b"Fake release group text file.\n"
    if ext == ".sfv":
        return b"; fake sfv\narrival.r00 00000000\n"
    if ext == ".torrent":
        return b"d8:announce30:udp://tracker.example.invalid4:infod4:name4:fakeee"
    if ext == ".exe":
        return b"MZ" + b"\x00" * 62 + b"fake, harmless, never run"
    return b"\x00" * 16


def make_real_template(ffmpeg, ext, workdir):
    """A tiny real clip per container; we copy it and pad with zeros."""
    out = Path(workdir) / f"tpl{ext.lower()}"
    if out.exists():
        return out
    vcodec = {".avi": "mpeg4", ".wmv": "wmv2", ".webm": "libvpx", ".vob": "mpeg2video"}.get(
        ext.lower(), "libx264")
    fmt = {".vob": ["-f", "vob"], ".m4v": ["-f", "mp4"], ".ts": ["-f", "mpegts"]}.get(ext.lower(), [])
    cmd = [ffmpeg, "-loglevel", "error", "-y", "-f", "lavfi", "-i",
           "testsrc=size=320x180:rate=10:duration=5",
           "-c:v", vcodec, "-pix_fmt", "yuv420p", *fmt]
    if ext.lower() in (".mp4", ".m4v"):
        cmd += ["-movflags", "+faststart"]
    subprocess.run(cmd + [str(out)], check=True)
    return out


def write_video(path, ext, size, real_tpl):
    if real_tpl is not None:
        shutil.copyfile(real_tpl, path)
        cur = path.stat().st_size
        if size > cur:
            with open(path, "r+b") as f:
                f.truncate(size)  # trailing zeros, players/probes ignore them
        return
    with open(path, "wb") as f:
        f.write(HEADERS.get(ext.lower(), b""))
        f.truncate(size)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root", type=Path, help="folder to create (e.g. ./test-media)")
    ap.add_argument("--clean", action="store_true", help="delete a previous generated tree first")
    ap.add_argument("--real", action="store_true", help="make real clips with ffmpeg")
    ap.add_argument("--scale", type=float, default=1.0, help="multiply file sizes (default 1)")
    args = ap.parse_args()

    root = args.root.resolve()
    if root.exists() and any(root.iterdir()):
        if not args.clean:
            sys.exit(f"{root} is not empty; use --clean to rebuild it")
        if not (root / MARKER).exists():
            sys.exit(f"refusing to delete {root}: it has no {MARKER} marker, so it was not made by this script")
        shutil.rmtree(root)

    ffmpeg = shutil.which("ffmpeg") if args.real else None
    if args.real and not ffmpeg:
        sys.exit("--real needs ffmpeg on PATH")

    root.mkdir(parents=True, exist_ok=True)
    (root / MARKER).write_text("created by gen_test_media.py\n")
    for d in ("source/complete", "source/incomplete", "source/manual",
              "destination/Movies", "destination/TV Shows"):
        (root / d).mkdir(parents=True, exist_ok=True)

    total = 0
    with tempfile.TemporaryDirectory() as tmp:
        for case in CASES:
            p = root / case["path"]
            p.parent.mkdir(parents=True, exist_ok=True)
            ext = p.suffix
            size = size_for(case, args.scale)
            if case["role"] == "archive":
                with open(p, "wb") as f:
                    f.write(b"Rar!\x1a\x07\x00" if ext == ".rar" else b"")
                    f.truncate(size)
            elif ext in VIDEO_EXT and size is not None:
                tpl = make_real_template(ffmpeg, ext, tmp) if ffmpeg else None
                write_video(p, ext, size, tpl)
            elif size is not None:  # .part / .!qB
                with open(p, "wb") as f:
                    f.truncate(size)
            else:
                p.write_bytes(sidecar_bytes(case))
            total += p.stat().st_size

    manifest = {
        "generator": "gen_test_media.py",
        "scale": args.scale,
        "real_video": bool(ffmpeg),
        "roles": {
            "main": "the feature or episode to sort",
            "sample": "short preview clip, do not sort as the main file",
            "extra": "featurette/trailer belonging to the main item",
            "subtitle": "sidecar subtitle, move with its video",
            "nfo": "release info, may hold an IMDb id",
            "image": "artwork worth keeping",
            "archive": "RAR set, needs extraction first",
            "junk": "ignore or clean up, never sort",
            "incomplete": "still downloading, never touch",
        },
        "files": CASES,
    }
    (root / "expected.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Created {len(CASES)} files ({total / MiB:.1f} MiB) under {root}")


if __name__ == "__main__":
    main()
