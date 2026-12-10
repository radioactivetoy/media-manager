import os
from pathlib import Path

from mediamgr.matcher import make_job
from mediamgr.naming import clean, episode_code
from mediamgr.organizer import subtitle_suffix


def sort_all(service, path, min_conf=0.8, mode=None):
    res = service.scan_and_match(path)
    jobs = [make_job(i, i["match"]) for i in res["items"] if i["match"] and i["confidence"] >= min_conf]
    return service.execute(jobs, mode)


def test_naming_helpers():
    assert clean("Mad Max: Fury Road") == "Mad Max - Fury Road"
    assert clean('What? "Why" <now>.') == "What Why now"
    assert episode_code([1, 2]) == "01-E02"
    v = Path("Movie.mkv")
    assert subtitle_suffix(Path("Subs/2_English.srt"), v) == ".en"
    assert subtitle_suffix(Path("Movie.en.forced.srt"), v) == ".en.forced"
    assert subtitle_suffix(Path("Subs/14_French.srt"), v) == ".fr"


def test_end_to_end_sort_and_undo(service, media):
    results = sort_all(service, str(media / "source"))
    assert results and all(r["status"] in ("done", "skipped") for r in results), [r for r in results if r["status"] == "error"]
    lib = media / "destination"
    must_exist = [
        "Movies/The Matrix (1999)/The Matrix (1999).mkv",
        "Movies/The Matrix (1999)/The Matrix (1999).en.srt",
        "Movies/The Matrix (1999)/The Matrix (1999).es.srt",
        "Movies/The Matrix (1999)/The Matrix (1999).nfo",
        "Movies/Mad Max - Fury Road (2015)/Mad Max - Fury Road (2015).mkv",
        "Movies/The Godfather (1972)/The Godfather (1972) - part1.avi",
        "Movies/The Godfather (1972)/The Godfather (1972) - part2.avi",
        "Movies/Interstellar (2014)/featurettes/The Science of Interstellar.mkv",
        "Movies/Dune (1984)/Dune (1984).mkv",
        "Movies/Dune (2021)/Dune (2021).mkv",
        "TV Shows/Severance (2022)/tvshow.nfo",
        "TV Shows/Severance (2022)/Season 01/Severance - S01E09 - Roots.en.srt",
        "TV Shows/Friends (1994)/Season 03/Friends - S03E01-E02 - Pilot & Signals.mkv",
        "TV Shows/Sherlock (2010)/Season 00/Sherlock - S00E01 - The Abominable Bride.mkv",
        "TV Shows/Seinfeld (1989)/Season 04/Seinfeld - S04E01 - The Trip (1).mp4",
    ]
    missing = [p for p in must_exist if not (lib / p).exists()]
    assert not missing, missing
    assert any((lib / "Movies/The Matrix (1999)").glob("poster.*"))
    # The second Matrix copy is refused, not stacked next to the first.
    assert (media / "source/manual/the matrix.mp4").exists()
    # Junk never goes to the library; a release folder left with only junk is cleared (Undo brings it back).
    br = media / "source/complete/Blade.Runner.2049.2017.1080p.BluRay.x265-RARBG"
    assert not any(lib.rglob("RARBG*")) and not br.exists()
    assert (media / "source/complete/Thumbs.db").exists() and (media / "source/manual").is_dir()
    assert (media / "source/incomplete/Shogun.2024.S01E01.2160p.WEB.H265-SuccessfulCrab.mkv").exists()

    for entry in service.organizer.history():
        service.organizer.undo(entry["id"])
    assert (media / "source/complete/The.Matrix.1999.1080p.BluRay.x264-SPARKS/the.matrix.1999.1080p.bluray.x264-sparks.mkv").exists()
    assert (media / "source/complete/The.Matrix.1999.1080p.BluRay.x264-SPARKS/Subs/English.srt").exists()
    assert (br / "RARBG_DO_NOT_MIRROR.exe").exists() and (br / "RARBG.txt").exists()
    leftovers = [p for p in lib.rglob("*") if p.is_file()]
    assert not leftovers, leftovers


def test_hardlink_keeps_source(service, media):
    src = media / "source/complete/Inception.2010.2160p.UHD.BluRay.x265.10bit.HDR.DTS-HD.MA.5.1-SWTYH.mkv"
    sort_all(service, str(src), mode="hardlink")
    dst = media / "destination/Movies/Inception (2010)/Inception (2010).mkv"
    assert src.exists() and dst.exists()
    assert os.path.samefile(src, dst)


def test_rerun_is_idempotent(service, media):
    sort_all(service, str(media / "source/complete"))
    again = sort_all(service, str(media / "source/complete"))
    assert all(r["status"] != "error" for r in again)
