import time
import zipfile

import pytest

from mediamgr import extract as ex
from mediamgr.extract import ExtractError, command, main_archive


def test_main_archive_picks_the_first_volume(tmp_path):
    for n in ("x.part02.rar", "x.part01.rar", "x.part03.rar"):
        (tmp_path / n).write_bytes(b"")
    assert main_archive(tmp_path).name == "x.part01.rar"
    old = tmp_path / "old"; old.mkdir()
    for n in ("rel.r00", "rel.r01", "rel.rar", "rel.sfv"):
        (old / n).write_bytes(b"")
    assert main_archive(old).name == "rel.rar"


def test_commands_never_overwrite(tmp_path):
    a = tmp_path / "x.rar"
    assert "-o-" in command(("unrar", "unrar"), a, tmp_path)
    assert "-aos" in command(("7z", "7z"), a, tmp_path)
    assert "-k" in command(("bsdtar", "bsdtar"), a, tmp_path)


def test_zip_extracts_without_any_program(tmp_path, monkeypatch):
    monkeypatch.setattr(ex, "find_tool", lambda: None)
    rel = tmp_path / "Movie.2020.1080p"; rel.mkdir()
    with zipfile.ZipFile(rel / "movie.zip", "w") as z:
        z.writestr("Movie.2020.1080p.mkv", b"x" * 100)
        z.writestr("../escape.txt", b"no")
    out = ex.extract(rel)
    assert (rel / "Movie.2020.1080p.mkv").is_file() and not (tmp_path / "escape.txt").exists()
    assert out["tool"] == "Python zipfile"
    with pytest.raises(ExtractError):
        ex.extract(rel)  # nothing new the second time
    (rel / "x.rar").write_bytes(b"Rar!")
    (rel / "movie.zip").unlink()
    with pytest.raises(ExtractError, match="No program"):
        ex.extract(rel)


def test_extract_job_then_scan_finds_the_video(service, media, monkeypatch):
    monkeypatch.setattr(ex, "find_tool", lambda: None)
    rel = media / "source/complete/Zipped.Movie.2019.1080p"; rel.mkdir()
    with zipfile.ZipFile(rel / "zipped.zip", "w") as z:
        z.writestr("Zipped.Movie.2019.1080p.mkv", b"x" * 100)
    assert any(a["folder"] == str(rel) for a in service.scan_and_match(str(rel.parent), auto=False)["archives"])
    job = service.jobs.submit_extract(str(rel))
    end = time.time() + 10
    while service.jobs.get(job["id"])["state"] in ("queued", "running") and time.time() < end:
        time.sleep(0.05)
    done = service.jobs.get(job["id"])
    assert done["state"] == "done" and done["results"][0]["status"] == "done"
    names = [i["name"] for i in service.scan_and_match(str(rel), auto=False)["items"]]
    assert names == ["Zipped.Movie.2019.1080p.mkv"]
