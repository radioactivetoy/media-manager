"""Plan and carry out the rename/move of a matched video plus its subtitles, extras, .nfo files and artwork."""
from __future__ import annotations

import errno
import json
import os
import re
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import naming, nfo
from .config import Settings
from .providers import Providers, ProviderError
from .scanner import SUB_EXTS, VIDEO_EXTS

LANGS = {
    "english": "en", "eng": "en", "spanish": "es", "spa": "es", "castellano": "es", "espanol": "es", "español": "es",
    "latino": "es-419", "french": "fr", "fre": "fr", "fra": "fr", "francais": "fr", "german": "de", "ger": "de",
    "deu": "de", "italian": "it", "ita": "it", "portuguese": "pt", "por": "pt", "brazilian": "pt-BR", "dutch": "nl",
    "nld": "nl", "japanese": "ja", "jpn": "ja", "korean": "ko", "kor": "ko", "chinese": "zh", "chi": "zh",
    "zho": "zh", "russian": "ru", "rus": "ru", "polish": "pl", "pol": "pl", "swedish": "sv", "swe": "sv",
    "norwegian": "no", "nor": "no", "danish": "da", "dan": "da", "finnish": "fi", "fin": "fi", "catalan": "ca",
    "cat": "ca", "arabic": "ar", "ara": "ar", "turkish": "tr", "tur": "tr", "greek": "el", "hebrew": "he",
    "hungarian": "hu", "czech": "cs", "romanian": "ro",
}
TWO_LETTER = set(v for v in LANGS.values() if len(v) == 2) | {"en", "es", "fr", "de", "it", "pt", "nl", "ja"}


_NO_LINK = {errno.EXDEV, errno.EPERM, errno.EMLINK, getattr(errno, "ENOTSUP", errno.EPERM),
            getattr(errno, "EOPNOTSUPP", errno.EPERM)}


def write_atomic(path: Path, text: str):
    """Write a whole file so a crash or a full disk never leaves it half written."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


class PlanError(Exception):
    pass


@dataclass
class Op:
    kind: str  # video | subtitle | extra | nfo | image
    dst: str
    src: str | None = None
    url: str | None = None
    content: bytes | None = None
    shared: bool = False  # show-level file other episodes also want: never overwrite, never undo-delete
    exists: bool = False

    def to_dict(self) -> dict:
        return {"kind": self.kind, "src": self.src, "dst": self.dst, "url": self.url, "exists": self.exists,
                "shared": self.shared}


@dataclass
class Plan:
    job: dict
    title: str
    target: str
    ops: list[Op] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    provider: str = ""
    duplicate: str | None = None  # the library already holds another copy of this movie/episode
    poster: str | None = None  # the poster that will be used (any site, or the user's pick), small size

    @property
    def conflict(self) -> bool:
        video = self.ops[0]
        return bool(self.duplicate) or (video.exists and not _same_file(video.src, video.dst))

    def to_dict(self) -> dict:
        return {"source": self.job["path"], "title": self.title, "target": self.target, "conflict": self.conflict,
                "duplicate": self.duplicate, "poster": self.poster,
                "warnings": self.warnings, "ops": [o.to_dict() for o in self.ops]}


def thumb_url(url: str | None) -> str | None:
    """A smaller version of a poster for lists, where the site offers one."""
    if not url:
        return None
    if "image.tmdb.org/t/p/original/" in url:
        return url.replace("/t/p/original/", "/t/p/w342/")
    if "assets.fanart.tv/fanart/" in url:
        return url.replace("assets.fanart.tv/fanart/", "assets.fanart.tv/preview/")
    return url


def _same_file(a, b) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def subtitle_suffix(sub: Path, video: Path) -> str:
    """'.en', '.en.sdh', '.es.forced' ... taken from what follows the video name or from 'Subs/2_English.srt'."""
    stem = sub.stem
    rest = stem[len(video.stem):] if stem.lower().startswith(video.stem.lower()) else stem
    tokens = [t for t in re.split(r"[\W_]+", rest.lower()) if t]
    lang = next((LANGS.get(t) or (t if t in TWO_LETTER else None) for t in tokens if LANGS.get(t) or t in TWO_LETTER), None)
    flags = [f for f in ("sdh", "forced", "cc") if f in tokens or (f == "sdh" and "hi" in tokens)]
    parts = ([lang] if lang else []) + flags
    return ("." + ".".join(parts)) if parts else ""


def _image_ext(data: bytes) -> str:
    if data.startswith(b"\x89PNG"):
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ".jpg"


class Organizer:
    def __init__(self, settings: Settings, providers: Providers):
        self.s = settings
        self.providers = providers

    # ---------------------------------------------------------------- naming
    def templates(self, preset: str | None) -> tuple[str, str]:
        """(movie, episode) templates of a built-in or saved preset; the Settings ones when none is given."""
        if preset in naming.PRESETS:
            p = naming.PRESETS[preset]
            return p["movie"], p["episode"]
        for p in self.s.custom_presets or []:
            if p.get("id") == preset:
                return p["movie"], p["episode"]
        return self.s.movie_template, self.s.episode_template

    def _media_fields(self, template: str, src: Path, warnings: list[str]) -> dict:
        if not naming.uses_media(template):
            return {}
        from .mediainfo import probe
        info = probe(src)
        if info.get("error"):
            warnings.append(f"Couldn't read the video for the quality part of the name: {info['error']}")
            return {}
        v, a = info.get("video") or {}, (info.get("audio") or [{}])
        main = next((x for x in a if x.get("default")), a[0]) if a else {}
        return {"resolution": info.get("resolution", ""), "vcodec": v.get("codec", ""), "hdr": v.get("hdr", ""),
                "acodec": main.get("codec", ""), "channels": main.get("channels", "")}

    # ---------------------------------------------------------------- planning
    def plan(self, job: dict) -> Plan:
        src = Path(job["path"])
        if not src.is_file():
            raise PlanError(f"source file is gone: {src}")
        provider = self.providers.get(job["provider"])
        if job["kind"] == "movie":
            plan = self._plan_movie(job, src, provider)
        else:
            plan = self._plan_episode(job, src, provider)
        plan.provider = provider.name
        for op in plan.ops:
            op.exists = Path(op.dst).exists()
        if plan.duplicate:
            plan.warnings.append(f"The library already has a copy: {Path(plan.duplicate).name}. Skipped; remove that one first to replace it.")
        elif plan.conflict:
            plan.warnings.append("A different file already exists at the target; it will be skipped.")
        return plan

    def _subs(self, job, src: Path, dst_video: Path, ops: list[Op]):
        used = set()
        for s in job.get("subtitles", []):
            sp = Path(s)
            if not sp.is_file() or sp.suffix.lower() not in SUB_EXTS:
                continue
            suffix = subtitle_suffix(sp, src)
            name, n = f"{dst_video.stem}{suffix}{sp.suffix.lower()}", 1
            while name in used:  # e.g. two "English" subs: second becomes .en.2.srt
                n += 1
                name = f"{dst_video.stem}{suffix}.{n}{sp.suffix.lower()}"
            used.add(name)
            ops.append(Op("subtitle", str(dst_video.with_name(name)), src=str(sp)))

    def library(self, job, kind: str, src: Path) -> Path:
        """Where this video goes: the library it is already in, the one picked for this sort, or the only one."""
        from .config import KIND_NAMES
        libs = [Path(d) for d in self.s.dirs(kind)]
        label = KIND_NAMES[kind]
        if not libs:
            raise PlanError(f"There is no {label} library. Add one in Settings, under Folders.")
        want = job.get("library")
        if want:
            for lib in libs:
                if lib.resolve() == Path(want).resolve():
                    return lib
            raise PlanError(f"{want} is not one of your {label} libraries.")
        rsrc = src.resolve()
        for lib in libs:
            if rsrc.is_relative_to(lib.resolve()):
                return lib
        if len(libs) == 1:
            return libs[0]
        raise PlanError(f"You have {len(libs)} {label} libraries: choose one at the top, next to Sort selected.")

    def _plan_movie(self, job, src: Path, provider) -> Plan:
        m = self.providers.movie(job["provider"], job["id"])
        template = self.templates(job.get("preset"))[0]
        warnings: list[str] = []
        fields = naming.with_extras("movie", {"title": m.title, "year": m.year or "", "edition": job.get("edition") or "",
                                              "collection": m.collection or "",
                                              "tmdb": m.tmdb_id, "imdb": m.imdb_id, **self._media_fields(template, src, warnings)})
        try:
            rel = naming.render(template, **fields)
        except (KeyError, ValueError, IndexError) as e:
            raise PlanError(f"The movie naming doesn't work: {e}. Fix it in Settings.") from None
        lib = self.library(job, "movies", src)
        dst = lib / (rel + src.suffix.lower())
        if job.get("part"):
            dst = dst.with_name(f"{dst.stem} - part{job['part']}{dst.suffix}")
        folder = dst.parent
        plan = Plan(job, f"{m.title} ({m.year})" if m.year else m.title, str(dst), poster=thumb_url(m.poster_url),
                    warnings=warnings)
        flat = folder == lib  # no movie folder: pictures are named after the file
        if folder.is_dir():
            for other in folder.iterdir():
                if (other.is_file() and other.suffix.lower() in VIDEO_EXTS and not _same_file(other, src)
                        and other != dst and not (job.get("part") and " - part" in other.stem)):
                    plan.duplicate = str(other)
                    break
        plan.ops.append(Op("video", str(dst), src=str(src)))
        self._subs(job, src, dst, plan.ops)
        for e in job.get("extras", []):
            ep = Path(e["path"])
            plan.ops.append(Op("extra", str(folder / e["type"] / naming.clean(ep.name)), src=str(ep)))
        if self.s.write_nfo:
            nfo_dst = dst.with_suffix(".nfo") if not job.get("part") else folder / "movie.nfo"
            content = Path(job["id"]).read_bytes() if job["provider"] == "local" else nfo.movie_nfo(m)
            plan.ops.append(Op("nfo", str(nfo_dst), content=content, shared=bool(job.get("part"))))
        if self.s.download_images:
            for kind, url in (("poster", m.poster_url), ("fanart", m.fanart_url), *m.extra_art.items()):
                if url:
                    plan.ops.append(Op("image", str(folder / (f"{dst.stem}-{kind}" if flat else kind)), url=url,
                                       shared=not flat))
        # Saga folder (a template folder made of {collection}): its own poster and background, shared by the saga.
        segs = template.split("/")[:-1]
        cidx = next((i for i, seg in enumerate(segs) if "{collection" in seg), None)
        if cidx is not None and m.collection and self.s.download_images:
            saga = lib / naming.render("/".join(segs[:cidx + 1]), **fields)
            for kind, url in (("poster", m.collection_poster), ("fanart", m.collection_fanart)):
                if url and saga != folder and saga != lib:
                    plan.ops.append(Op("image", str(saga / kind), url=url, shared=True))
        if not m.year:
            plan.warnings.append("The site has no release year for this movie.")
        return plan

    def _plan_episode(self, job, src: Path, provider) -> Plan:
        show = self.providers.show(job["provider"], job["id"])
        season = job.get("season")
        episodes = list(job.get("episodes") or [])
        warnings = []
        if job.get("air_date") and not episodes:
            ep = provider.episode_by_date(show.id, job["air_date"])
            if ep and ep.episode:
                season, episodes = ep.season, [ep.episode]
            else:
                raise PlanError(f"No episode of {show.title} aired on {job['air_date']} (or {provider.name} cannot look up by date).")
        if season is None or not episodes:
            raise PlanError("Season and episode number are needed for TV episodes.")
        metas = [provider.episode(show.id, season, e) for e in episodes]
        if not all(x.title for x in metas):
            warnings.append(f"{provider.name} has no data for some of S{season:02d}E{naming.episode_code(episodes)}; "
                            "check the numbering (anime absolute numbers often need a season).")
        ep_title = " & ".join(dict.fromkeys(x.title for x in metas if x.title))
        template = self.templates(job.get("preset"))[1]
        fields = naming.with_extras("episode", {
            "show": show.title, "year": show.year or "", "season": season, "episode": naming.episode_code(episodes),
            "episode_title": ep_title or "", "tmdb": show.tmdb_id, "tvdb": show.tvdb_id, "imdb": show.imdb_id,
            **self._media_fields(template, src, warnings)})
        try:
            rel = naming.render(template, **fields)
        except (KeyError, ValueError, IndexError) as e:
            raise PlanError(f"The episode naming doesn't work: {e}. Fix it in Settings.") from None
        lib = self.library(job, "tv", src)
        dst = lib / (rel + src.suffix.lower())
        # The show's folder is the first folder named after the show (A to Z presets put a letter folder above it).
        segs = template.split("/")[:-1]
        idx = next((i for i, seg in enumerate(segs) if "{show" in seg), None)
        show_root = lib / naming.render("/".join(segs[:idx + 1]), **fields) if idx is not None else dst.parent
        plan = Plan(job, f"{show.title} S{season:02d}E{naming.episode_code(episodes)}" + (f" {ep_title}" if ep_title else ""),
                    str(dst), warnings=warnings, poster=thumb_url(show.poster_url))
        code = f"S{season:02d}E{episodes[0]:02d}"
        if dst.parent.is_dir():
            for other in dst.parent.iterdir():
                if (other.is_file() and other.suffix.lower() in VIDEO_EXTS and other != dst and code in other.name
                        and not _same_file(other, src)):
                    plan.duplicate = str(other)
                    break
        plan.ops.append(Op("video", str(dst), src=str(src)))
        self._subs(job, src, dst, plan.ops)
        if self.s.write_nfo:
            ep_nfo, show_nfo = nfo.episode_nfo(show, metas), nfo.show_nfo(show)
            if job["provider"] == "local":  # copy the folder's own files rather than rebuilding them
                own = src.with_suffix(".nfo")
                ep_nfo = own.read_bytes() if own.is_file() else ep_nfo
                show_nfo = (Path(job["id"]) / "tvshow.nfo").read_bytes()
            plan.ops.append(Op("nfo", str(dst.with_suffix(".nfo")), content=ep_nfo))
            plan.ops.append(Op("nfo", str(show_root / "tvshow.nfo"), content=show_nfo, shared=True))
        if self.s.download_images:
            for kind, url in (("poster", show.poster_url), ("fanart", show.fanart_url), *show.extra_art.items()):
                if url:
                    plan.ops.append(Op("image", str(show_root / kind), url=url, shared=True))
            if show.season_posters.get(season):
                name = "season-specials-poster" if season == 0 else f"season{season:02d}-poster"
                plan.ops.append(Op("image", str(show_root / name), url=show.season_posters[season], shared=True))
            if metas[0].still_url:
                plan.ops.append(Op("image", str(dst.with_name(dst.stem + "-thumb")), url=metas[0].still_url))
        return plan

    # --------------------------------------------------------------- executing
    def _transfer(self, src: Path, dst: Path, mode: str) -> str:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if mode == "move":
            try:
                os.rename(src, dst)
                return "moved"
            except OSError as e:
                if e.errno != errno.EXDEV:
                    raise
                shutil.move(str(src), str(dst))
                return "moved"
        if mode == "hardlink":
            try:
                os.link(src, dst)
                return "linked"
            except OSError as e:
                if e.errno not in _NO_LINK:  # another disk, or a file system without hard links: copy instead
                    raise
        shutil.copy2(src, dst)
        return "copied"

    def execute(self, plan: Plan, mode: str | None = None) -> dict:
        mode = mode or self.s.mode
        done, warnings = [], list(plan.warnings)
        refresh = bool(plan.job.get("refresh"))
        entry_id = uuid.uuid4().hex[:12]
        backup_dir = Path(self.s.config_dir) / "backup" / entry_id

        def replace(old: Path):
            """Keep a copy of a file we are about to overwrite or remove, so undo can put it back."""
            backup = backup_dir / f"{len(done)}-{old.name}"
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(old, backup)
            done.append({"kind": "backup", "action": "replaced", "dst": str(old), "backup": str(backup)})
        roots = {Path(d).resolve() for d in self.s.dirs()}
        src_video = Path(plan.job["path"])
        # Already in a library (refresh): it moves when it goes to another library or its name changed, whatever
        # the sort mode, together with its own files (nfo, thumb, subtitles); else only its metadata is rewritten.
        relocate = refresh and any(r for r in roots if src_video.resolve().is_relative_to(r)) \
            and Path(plan.target).resolve() != src_video.resolve()

        def carry_sidecars(old: Path, new: Path):
            for f in sorted(old.parent.iterdir()) if old.parent.is_dir() else []:
                rest = f.name[len(old.stem):]
                if (f.is_file() and f != old and f.name.startswith(old.stem) and rest[:1] in (".", "-")
                        and f.suffix.lower() not in VIDEO_EXTS):
                    target = new.with_name(new.stem + rest)
                    if target.exists():
                        continue
                    done.append({"kind": "sidecar", "action": self._transfer(f, target, "move"), "src": str(f),
                                 "dst": str(target)})

        def clear_left(folder: Path):
            """The old folder of a moved title: once no video is left, its artwork goes too (undo restores it)."""
            if not folder.is_dir() or folder.resolve() in roots:
                return
            if any(x.is_file() and x.suffix.lower() in VIDEO_EXTS for x in folder.rglob("*")):
                return
            for f in sorted(folder.iterdir()):
                if f.is_file() and self.ARTWORK_RE.match(f.name):
                    replace(f)
                    f.unlink()
            self._prune(folder)
        if plan.conflict:
            return {"status": "skipped", "title": plan.title, "target": plan.target, "warnings": warnings, "ops": []}
        provider = self.providers.get(plan.provider)
        for op in plan.ops:
            dst = Path(op.dst)
            try:
                if op.kind in ("video", "subtitle", "extra"):
                    if dst.exists():
                        if op.kind == "video" and _same_file(op.src, dst):
                            continue
                        warnings.append(f"kept existing {dst.name}")
                        continue
                    action = self._transfer(Path(op.src), dst, "move" if relocate else mode)
                    done.append({"kind": op.kind, "action": action, "src": op.src, "dst": str(dst)})
                    if relocate and op.kind == "video":
                        carry_sidecars(Path(op.src), dst)
                elif op.kind == "nfo":
                    existed = dst.exists()
                    if existed:
                        if dst.read_bytes() == op.content or (op.shared and not refresh):
                            continue
                        replace(dst)  # undo puts the old one back
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(op.content)
                    if not existed:
                        done.append({"kind": "nfo", "action": "created", "dst": str(dst), "shared": op.shared})
                elif op.kind == "image":
                    olds = [dst.with_name(dst.name + x) for x in (".jpg", ".png", ".webp")]
                    olds = [o for o in olds if o.exists()]
                    if op.url.startswith("local://") and any(_same_file(op.url[8:], o) for o in olds):
                        continue  # the folder's own picture, already in place
                    if olds and not refresh:
                        continue
                    data = self.providers.image(op.url, plan.provider)
                    out = dst.with_name(dst.name + _image_ext(data))
                    if any(o.read_bytes() == data for o in olds):
                        continue
                    for o in olds:
                        replace(o)
                        if o != out:
                            o.unlink()
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(data)
                    if out not in olds:
                        # a refresh's new picture is undone like any other file, even in a shared folder
                        done.append({"kind": "image", "action": "created", "dst": str(out),
                                     "shared": op.shared and not refresh})
            except ProviderError as e:
                warnings.append(str(e))
            except OSError as e:
                if op.kind == "video":
                    return {"status": "error", "title": plan.title, "target": plan.target,
                            "warnings": warnings + [f"{e.strerror}: {op.src}"], "ops": done}
                warnings.append(f"{op.kind} {dst.name}: {e.strerror}")
        cleaned = []
        if (not relocate and not refresh and mode == "move" and getattr(self.s, "cleanup_sources", True)
                and any(d["kind"] == "video" and d["action"] == "moved" for d in done)):
            from .cleanup import clean_source
            cleaned = clean_source(src_video.parent, [Path(d).resolve() for d in self.s.dirs("unsorted")],
                                   [Path(d).resolve() for d in self.s.dirs("movies") + self.s.dirs("tv")],
                                   backup_dir, done, self._source_titles(plan, src_video))
        if relocate:
            clear_left(src_video.parent)
            if plan.job.get("kind") == "tv":
                clear_left(src_video.parent.parent)
        entry = {"id": entry_id, "time": time.time(), "mode": "move" if relocate else mode, "title": plan.title,
                 "refresh": refresh,
                 "source": plan.job["path"], "target": plan.target, "ops": done}
        self._journal(entry)
        return {"status": "done", "id": entry["id"], "title": plan.title, "target": plan.target,
                "warnings": warnings, "ops": done,
                "notes": [f"Removed the emptied download folder {Path(c).name} (only leftovers were in it; Undo "
                          f"brings it back)" for c in cleaned]}

    @staticmethod
    def _source_titles(plan: Plan, video: Path) -> list[str]:
        """Names the download folder may carry: the site's title and the one in the file name."""
        titles = [re.sub(r" \(\d{4}\)$| S\d+E.*$", "", plan.title)]
        try:
            from guessit import guessit
            titles.append(str(guessit(video.name).get("title") or ""))
        except Exception:  # noqa: BLE001 - a name guessit cannot read just gives one name less
            pass
        return [t for t in titles if t]

    # ----------------------------------------------------------------- history
    @property
    def journal_path(self) -> Path:
        return Path(self.s.config_dir) / "history.jsonl"

    def _journal(self, entry: dict):
        self.journal_path.parent.mkdir(parents=True, exist_ok=True)
        with self.journal_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    def history(self, limit: int = 200) -> list[dict]:
        if not self.journal_path.exists():
            return []
        lines = self.journal_path.read_text(encoding="utf-8").splitlines()
        return [json.loads(x) for x in lines[-limit:]][::-1]

    def undo(self, entry_id: str) -> dict:
        entries = self.history(limit=100000)
        entry = next((e for e in entries if e["id"] == entry_id), None)
        if not entry:
            raise PlanError("No such history entry")
        if entry.get("undone"):
            raise PlanError("Already undone")
        problems = []
        for op in reversed(entry["ops"]):
            dst = Path(op["dst"])
            try:
                if op["action"] == "moved":
                    if Path(op["src"]).exists():
                        problems.append(f"not restoring {dst.name}: something is back at the source path")
                        continue
                    Path(op["src"]).parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(dst), op["src"])
                elif op["action"] == "replaced":
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(op["backup"], dst)
                    Path(op["backup"]).unlink(missing_ok=True)
                    continue
                elif op["action"] in ("linked", "copied") or (op["action"] == "created" and not op.get("shared")):
                    dst.unlink(missing_ok=True)
                self._prune(dst.parent)
            except OSError as e:
                problems.append(f"{dst.name}: {e.strerror}")
        # Show/movie artwork and tvshow.nfo are shared by every episode or part; once no video is left
        # in that folder, remove the ones this app writes (whichever sort created them).
        for folder in {Path(op["dst"]).parent for op in entry["ops"] if op.get("shared")}:
            self._remove_orphan_artwork(folder)
        backups = Path(self.s.config_dir) / "backup" / entry_id
        if backups.is_dir() and not any(backups.iterdir()):
            backups.rmdir()
        self._mark_undone(entry_id)
        return {"status": "undone", "title": entry["title"], "problems": problems}

    ARTWORK_RE = re.compile(r"^(poster|fanart|clearlogo|clearart|banner|landscape|season\d+-poster|season-specials-poster)"
                            r"\.(jpg|png|webp)$|^(tvshow|movie)\.nfo$")

    def _remove_orphan_artwork(self, folder: Path):
        if not folder.is_dir() or any(p.is_file() and p.suffix.lower() in VIDEO_EXTS for p in folder.rglob("*")):
            return
        for f in folder.iterdir():
            if f.is_file() and self.ARTWORK_RE.match(f.name):
                f.unlink()
        self._prune(folder)

    def _mark_undone(self, entry_id):
        lines = self.journal_path.read_text(encoding="utf-8").splitlines()
        out = []
        for line in lines:
            e = json.loads(line)
            if e["id"] == entry_id:
                e["undone"] = True
            out.append(json.dumps(e))
        write_atomic(self.journal_path, "\n".join(out) + "\n")

    def _prune(self, folder: Path):
        """Remove now-empty folders up to (not including) the library roots."""
        roots = {Path(d).resolve() for d in self.s.dirs()}
        folder = folder.resolve()
        while folder not in roots and folder != folder.parent and folder.exists():
            try:
                folder.rmdir()
            except OSError:
                break
            folder = folder.parent
