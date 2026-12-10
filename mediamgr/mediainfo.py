"""Technical details read from the video file itself: resolution, codecs, HDR, audio and subtitle tracks.

Uses MediaInfo through pymediainfo (its wheels bundle the library on Linux x86/ARM, Windows and macOS), and falls
back to ffprobe when that is installed instead. Results are cached per file (path, size, modification time)."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

_cache: dict[tuple, dict] = {}

CODECS = {"avc": "H.264", "h264": "H.264", "hevc": "HEVC", "h265": "HEVC", "av1": "AV1", "vp9": "VP9", "vp8": "VP8",
          "mpeg-4 visual": "MPEG-4", "mpeg4": "MPEG-4", "xvid": "XviD", "divx": "DivX", "mpeg video": "MPEG-2",
          "mpeg2video": "MPEG-2", "vc-1": "VC-1", "vc1": "VC-1",
          "aac": "AAC", "ac-3": "AC3", "ac3": "AC3", "e-ac-3": "EAC3", "eac3": "EAC3", "dts": "DTS", "truehd": "TrueHD",
          "mlp fba": "TrueHD", "flac": "FLAC", "opus": "Opus", "vorbis": "Vorbis", "mpeg audio": "MP3", "mp3": "MP3",
          "pcm": "PCM", "utf-8": "SRT", "subrip": "SRT", "ass": "ASS", "ssa": "SSA", "pgs": "PGS",
          "hdmv_pgs_subtitle": "PGS", "vobsub": "VobSub", "dvd_subtitle": "VobSub", "mov_text": "Text"}


def _codec(name: str | None) -> str:
    n = (name or "").lower()
    return CODECS.get(n) or CODECS.get(n.split("/")[0]) or (name or "?")


def resolution_label(width: int | None, height: int | None) -> str:
    if not width or not height:
        return ""
    # by width too, so 1920x800 scope films still count as 1080p
    if width >= 3200 or height >= 1800:
        return "2160p"
    if width >= 1800 or height >= 1000:
        return "1080p"
    if width >= 1200 or height >= 700:
        return "720p"
    return "576p" if height >= 560 else "480p" if height >= 400 else "SD"


def channels_label(n) -> str:
    try:
        n = int(str(n).split("/")[0].strip())
    except (TypeError, ValueError):
        return ""
    return {1: "Mono", 2: "Stereo", 6: "5.1", 7: "6.1", 8: "7.1"}.get(n, f"{n} ch")


def _hdr(text: str) -> str:
    t = (text or "").lower()
    if "dolby vision" in t or t.startswith("dvhe") or "dovi" in t:
        return "Dolby Vision" + (" + HDR10" if "hdr10" in t or "smpte st 2086" in t else "")
    if "hdr10+" in t or "smpte st 2094" in t:
        return "HDR10+"
    if "hdr10" in t or "smpte st 2086" in t or "smpte2084" in t or "pq" == t:
        return "HDR10"
    if "hlg" in t or "arib-std-b67" in t:
        return "HLG"
    return ""


def short_lang(code: str) -> str:
    """'spa' -> 'es', 'en-US' -> 'en'; unknown codes stay as they are."""
    from .organizer import LANGS
    c = (code or "").lower().split("-")[0]
    return LANGS.get(c, c) if len(c) == 3 else c


def _lang(code) -> str:
    c = (code or "").strip()
    return "" if c.lower() in ("und", "zxx", "") else c


def _from_mediainfo(path: Path) -> dict | None:
    try:
        from pymediainfo import MediaInfo
        if not MediaInfo.can_parse():
            return None
        mi = MediaInfo.parse(str(path))
    except Exception:  # noqa: BLE001  library missing or broken: try ffprobe
        return None
    out = {"container": "", "duration": None, "bitrate": None, "video": None, "audio": [], "subtitles": []}
    for t in mi.tracks:
        d = t.to_data()
        if t.track_type == "General":
            out["container"] = d.get("format") or ""
            out["duration"] = round(float(d["duration"]) / 1000) if d.get("duration") else None
            out["bitrate"] = d.get("overall_bit_rate")
        elif t.track_type == "Video" and out["video"] is None:
            hdr = " ".join(str(d.get(k) or "") for k in ("hdr_format", "hdr_format_compatibility", "transfer_characteristics"))
            out["video"] = {"codec": _codec(d.get("format")), "width": d.get("width"), "height": d.get("height"),
                            "fps": d.get("frame_rate"), "bit_depth": d.get("bit_depth"), "hdr": _hdr(hdr),
                            "profile": d.get("format_profile") or ""}
        elif t.track_type == "Audio":
            extra = f"{d.get('format_commercial_if_any') or ''} {d.get('format_additionalfeatures') or ''}".lower()
            out["audio"].append({"codec": _codec(d.get("format")) + (" Atmos" if "atmos" in extra else "") + (
                                     " MA" if "dts" in str(d.get("format")).lower() and "xll" in extra else ""),
                                 "channels": channels_label(d.get("channel_s")), "language": _lang(d.get("language")),
                                 "title": d.get("title") or "", "default": d.get("default") == "Yes"})
        elif t.track_type == "Text":
            out["subtitles"].append({"codec": _codec(d.get("format")), "language": _lang(d.get("language")),
                                     "title": d.get("title") or "", "forced": d.get("forced") == "Yes"})
    return out


def _from_ffprobe(path: Path) -> dict | None:
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                           capture_output=True, timeout=60, check=False)
        data = json.loads(r.stdout or b"{}")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    fmt = data.get("format") or {}
    out = {"container": (fmt.get("format_long_name") or fmt.get("format_name") or "").split(",")[0],
           "duration": round(float(fmt["duration"])) if fmt.get("duration") else None,
           "bitrate": int(fmt["bit_rate"]) if str(fmt.get("bit_rate", "")).isdigit() else None,
           "video": None, "audio": [], "subtitles": []}
    for s in data.get("streams") or []:
        tags, disp = s.get("tags") or {}, s.get("disposition") or {}
        if s.get("codec_type") == "video" and out["video"] is None and not disp.get("attached_pic"):
            side = " ".join(str(x.get("side_data_type", "")) for x in s.get("side_data_list") or [])
            out["video"] = {"codec": _codec(s.get("codec_name")), "width": s.get("width"), "height": s.get("height"),
                            "fps": s.get("avg_frame_rate"), "bit_depth": s.get("bits_per_raw_sample"),
                            "hdr": _hdr(f"{s.get('color_transfer', '')} {side}"), "profile": s.get("profile") or ""}
        elif s.get("codec_type") == "audio":
            out["audio"].append({"codec": _codec(s.get("codec_name")), "channels": channels_label(s.get("channels")),
                                 "language": _lang(tags.get("language")), "title": tags.get("title") or "",
                                 "default": bool(disp.get("default"))})
        elif s.get("codec_type") == "subtitle":
            out["subtitles"].append({"codec": _codec(s.get("codec_name")), "language": _lang(tags.get("language")),
                                     "title": tags.get("title") or "", "forced": bool(disp.get("forced"))})
    return out


def probe(path: str | Path) -> dict:
    """What is inside a video file. Always returns a dict; `error` is set when it can't be read."""
    p = Path(path)
    try:
        st = p.stat()
    except OSError as e:
        return {"error": f"cannot read the file: {e.strerror}"}
    key = (str(p), st.st_size, st.st_mtime_ns)
    if key in _cache:
        return _cache[key]
    info = _from_mediainfo(p) or _from_ffprobe(p)
    if info is None:
        info = {"error": "No video reader available. Install MediaInfo or ffprobe."}
    elif not info["video"] and not info["audio"]:
        info = {**info, "error": "Not a readable video (no video or audio tracks found)."}
    else:
        v = info["video"] or {}
        info["resolution"] = resolution_label(v.get("width"), v.get("height"))
        info["badges"] = badges(info)
    info["size"] = st.st_size
    if len(_cache) > 5000:
        _cache.clear()
    _cache[key] = info
    return info


def badges(info: dict) -> list[str]:
    """Short labels for the list: 1080p, HEVC, HDR10, 10-bit, 5.1, EN/ES audio."""
    v = info.get("video") or {}
    out = [x for x in (info.get("resolution"), v.get("codec"), v.get("hdr")) if x]
    if str(v.get("bit_depth") or "") == "10" and not v.get("hdr"):
        out.append("10-bit")
    if info.get("audio"):
        a = next((x for x in info["audio"] if x.get("default")), info["audio"][0])
        out.append(" ".join(x for x in (a["codec"], a["channels"]) if x))
        langs = list(dict.fromkeys(short_lang(x["language"]).upper() for x in info["audio"] if x["language"]))
        if langs:
            out.append("/".join(langs[:4]))
    return out
