"""Reading resolution, codecs and tracks from the video file."""
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from mediamgr import mediainfo
from mediamgr.web import create_app


def test_labels():
    assert mediainfo.resolution_label(1920, 800) == "1080p"
    assert mediainfo.resolution_label(3840, 1600) == "2160p"
    assert mediainfo.resolution_label(1280, 720) == "720p"
    assert mediainfo.channels_label(6) == "5.1" and mediainfo.channels_label("2") == "Stereo"
    assert mediainfo._hdr("SMPTE ST 2086, HDR10 compatible") == "HDR10"
    assert mediainfo._hdr("Dolby Vision, Version 1.0, dvhe.08.06, BL+RPU, HDR10 compatible") == "Dolby Vision + HDR10"
    assert mediainfo.short_lang("spa") == "es" and mediainfo.short_lang("en-US") == "en"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg to make a real clip")
def test_probe_real_clip_and_api(service, media):
    clip = media / "source/manual/Real Clip.mkv"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=24",
                    "-f", "lavfi", "-i", "sine", "-f", "lavfi", "-i", "sine", "-t", "1", "-map", "0", "-map", "1", "-map", "2",
                    "-c:v", "libx264", "-c:a", "aac", "-ac:a:1", "6", "-metadata:s:a:0", "language=spa",
                    "-metadata:s:a:1", "language=eng", str(clip)], check=True)
    info = mediainfo.probe(clip)
    assert info["resolution"] == "1080p" and info["video"]["codec"] == "H.264"
    assert [a["channels"] for a in info["audio"]] == ["Mono", "5.1"]
    assert info["badges"][:2] == ["1080p", "H.264"] and "ES/EN" in info["badges"]
    c = TestClient(create_app(service))
    c.post("/api/auth/setup", json={"user": "u", "password": "password123"})
    fake = media / "source/manual/Spirited Away.mkv"
    res = c.post("/api/mediainfo", json={"paths": [str(clip), str(fake), "/etc/passwd"]}).json()
    assert res[str(clip)]["resolution"] == "1080p"
    assert "error" in res[str(fake)] and "outside" in res["/etc/passwd"]["error"]
