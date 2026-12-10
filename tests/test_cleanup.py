"""Removing the download folder a sort emptied, and never one that still holds something."""
from pathlib import Path

from mediamgr.cleanup import is_junk, named_after
from mediamgr.matcher import make_job

REL = "source/complete/The.Matrix.1999.1080p.BluRay.x264-SPARKS"


def sort_folder(service, path, mode=None):
    res = service.scan_and_match(str(path))
    jobs = [make_job(i, i["match"]) for i in res["items"] if i["match"] and i["confidence"] >= 0.8]
    assert jobs
    return service.execute(jobs, mode)


def files(folder: Path):
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*"))


def test_release_folder_with_only_leftovers_goes_and_undo_brings_it_back(service, media):
    rel = media / REL
    before = files(rel)
    (rel / "Thumbs.db").write_bytes(b"x")
    (rel / "RARBG.txt").write_text("hi")
    before = files(rel)
    results = sort_folder(service, rel)
    assert results[0]["status"] == "done"
    assert not rel.exists()
    assert any("Removed the emptied download folder" in n for n in results[0]["notes"])
    assert (media / "source/complete").is_dir()  # the folder around it stays, leftovers and all
    assert (media / "source/complete/Thumbs.db").exists()
    service.undo(results[0]["id"])
    assert files(rel) == before


def test_folder_keeps_anything_that_is_not_known_junk(service, media):
    rel = media / REL
    for extra in ("notes.docx", "movie.part", "extra.r00", "video.mkv.!qB", "Subs/layout.psd"):
        (rel / extra).write_bytes(b"x")
        results = sort_folder(service, rel)
        assert results[0]["status"] == "done"
        assert rel.is_dir() and (rel / extra).exists(), extra
        assert not results[0]["notes"]
        service.undo(results[0]["id"])
        (rel / extra).unlink()


def test_hardlink_and_copy_leave_the_folder(service, media):
    rel = media / REL
    for mode in ("hardlink", "copy"):
        results = sort_folder(service, rel, mode)
        assert results[0]["status"] == "done" and rel.is_dir()
        service.undo(results[0]["id"])


def test_setting_off_leaves_the_folder(service, media):
    service.settings.cleanup_sources = False
    rel = media / REL
    sort_folder(service, rel)
    assert rel.is_dir()


def test_season_pack_goes_only_with_its_last_episode(service, media):
    pack = media / "source/complete/Severance.S01.2160p.ATVP.WEB-DL.DDP5.1.HDR.H.265-FLUX"
    first = next(pack.glob("*S01E01*.mkv"))
    res = service.scan_and_match(str(pack))
    items = [i for i in res["items"] if i["match"]]
    one = [make_job(i, i["match"]) for i in items if i["path"] == str(first)]
    service.execute(one)
    assert pack.is_dir()  # eight episodes still in it
    rest = [make_job(i, i["match"]) for i in items if i["path"] != str(first)]
    service.execute(rest)
    assert not pack.exists()


def test_loose_file_never_takes_its_generic_folder(service, media, tmp_path):
    root = media / "source"
    complete = root / "complete"
    # sort every loose video sitting straight in "complete": the folder must stay even when only junk is left
    res = service.scan_and_match(str(complete))
    loose = [make_job(i, i["match"]) for i in res["items"]
             if i["match"] and i["confidence"] >= 0.8 and Path(i["path"]).parent == complete]
    assert loose
    service.execute(loose)
    assert complete.is_dir() and root.is_dir()


def test_naming_and_junk_rules(tmp_path):
    root = tmp_path / "in"
    assert named_after(root / "The.Matrix.1999.1080p-GRP", root, ["The Matrix"])
    assert named_after(root / "Amélie.2001.FRENCH", root, ["Amelie"])
    assert not named_after(root / "complete", root, ["The Matrix", "the.matrix"])
    assert not named_after(root / "Season 1", root, ["X"])  # straight under Unsorted: not an inner folder
    assert named_after(root / "Show" / "Season 1", root, ["X"])
    rel = tmp_path / "r"
    (rel / "Sub").mkdir(parents=True)
    for name, junk in [("a.nfo", True), ("b.srt", False), ("c.mkv", False), ("sample.mkv", True),
                       ("Thumbs.db", True), ("cover.jpg", True), ("d.rar", False), ("e.part", False)]:
        f = rel / "Sub" / name
        f.write_bytes(b"x")
        assert is_junk(f, rel) is junk, name
