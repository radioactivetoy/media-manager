"""Library health: a check you run by hand over the Movies and TV shows libraries.

Finds videos without .nfo or poster, names that don't follow your naming, duplicates, gaps in seasons and
leftovers (pictures, .nfo and subtitles whose video is gone, empty folders). Two repairs are safe to do for you:
renaming to your naming, and removing leftovers. Both go to History, so Undo puts things back.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
import uuid
from collections import defaultdict
from pathlib import Path

from .matcher import make_job
from .organizer import PlanError
from .providers import ProviderError
from .scanner import SUB_EXTS, VIDEO_EXTS

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".tbn"}
FOLDER_ART = re.compile(r"^(poster|fanart|folder|clearlogo|clearart|banner|landscape|logo|thumb|disc|"
                        r"season\d+-(poster|fanart|banner)|season-specials-poster|season-all-poster)"
                        r"\.(jpg|jpeg|png|webp|tbn)$|^(tvshow|movie|season)\.nfo$", re.I)
SIDE_SUFFIX = re.compile(r"(-(poster|fanart|thumb|landscape|clearlogo|banner|clearart|disc))?$")

TYPES = {
    "bad_name": "Not named like your naming",
    "no_nfo": "No .nfo file",
    "no_poster": "No poster",
    "duplicate": "Same title twice",
    "missing_episodes": "Missing episodes",
    "leftover": "Leftover files",
    "empty_folder": "Empty folders",
}


def _id(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:12]


class Health:
    def __init__(self, service):
        self.svc = service

    @property
    def s(self):
        return self.svc.settings

    def libraries(self) -> list[dict]:
        return [f for f in self.s.folder_list() if f["kind"] in ("movies", "tv") and Path(f["path"]).is_dir()]

    # ------------------------------------------------------------------ check
    def check(self, names: list[str] | None = None, naming: bool = True) -> dict:
        issues: list[dict] = []
        counted = 0
        for lib in self.libraries():
            if names and lib["name"] not in names:
                continue
            root = Path(lib["path"])
            res = self.svc.scan_and_match(str(root), auto=False, recursive=True)
            items = res["items"]
            counted += len(items)
            seen = defaultdict(list)
            titles = {}
            seasons = defaultdict(set)
            for it in items:
                p = Path(it["path"])
                local = it.get("local")
                where = {"library": lib["name"], "path": it["path"], "name": p.name}
                if not local:
                    issues.append({"type": "no_nfo", **where, "detail": "Sort it again from Sort (Change, pick the "
                                   "title, Sort selected) to write the .nfo and pictures.", "fix": "open"})
                    continue
                if not local.get("poster_url"):
                    issues.append({"type": "no_poster", **where, "title": local["title"],
                                   "detail": "Pick a poster in Details and sort it again.", "fix": "open"})
                g = it["guess"]
                if local["kind"] == "movie":
                    part = g.get("part") or (int(m.group(1)) if (m := re.search(r"[ ._-]part ?(\d+)$", p.stem, re.I)) else None)
                    key = ("movie", local["title"].lower(), local.get("year"), part, g.get("edition"))
                else:
                    eps = tuple(g.get("episodes") or [])
                    key = ("tv", local["id"], g.get("season"), eps)
                    if g.get("season") is not None:
                        seasons[(local["id"], local["title"], g["season"])].update(eps)
                seen[key].append(it["path"])
                titles[key] = local["title"]
                if naming and len(g.get("episodes") or []) < 2:  # a double episode's .nfo has one title only
                    issues.extend(self._name_issue(it, local, lib, where))
            for key, paths in seen.items():
                if len(paths) > 1:
                    what = f"{titles[key]} ({key[2]})" if key[0] == "movie" else titles[key] + (
                        f" S{key[2]:02d}E{'-'.join(f'{e:02d}' for e in key[3])}" if key[2] is not None else "")
                    issues.append({"type": "duplicate", "library": lib["name"], "path": paths[0], "paths": paths,
                                   "name": Path(paths[0]).name, "title": what,
                                   "detail": "Keep the one you want and delete the other yourself.", "fix": "open"})
            for (show_id, title, season), eps in seasons.items():
                if not eps or season == 0 or season > 1900:  # specials, and daily shows numbered by year
                    continue
                gaps = [e for e in range(1, max(eps) + 1) if e not in eps]
                if gaps:
                    issues.append({"type": "missing_episodes", "library": lib["name"], "path": show_id,
                                   "name": f"{title} season {season}", "title": title,
                                   "detail": "Missing " + ", ".join(f"E{e:02d}" for e in gaps[:30])
                                   + (" and more" if len(gaps) > 30 else "") + f" (has up to E{max(eps):02d}).",
                                   "fix": None})
            issues.extend(self._leftovers(root, lib))
        for i in issues:
            i["id"] = _id(i["type"], i["path"], i.get("detail", ""))
            i["label"] = TYPES[i["type"]]
        return {"time": time.time(), "videos": counted, "libraries": [l["name"] for l in self.libraries()],
                "issues": issues}

    def _job(self, it, local, lib) -> dict:
        job = make_job(it, local)
        job.update(refresh=True, library=lib["path"])
        return job

    def _name_issue(self, it, local, lib, where) -> list[dict]:
        try:
            plan = self.svc.organizer.plan(self._job(it, local, lib))
        except (PlanError, ProviderError, KeyError, ValueError, OSError):
            return []  # not enough local data to tell; the other checks still apply
        if Path(plan.target) == Path(it["path"]) or plan.conflict or plan.duplicate:
            return []
        return [{**where, "type": "bad_name", "title": local["title"], "target": plan.target,
                 "detail": f"Would be {Path(plan.target).relative_to(lib['path'])}", "fix": "rename"}]

    def _leftovers(self, root: Path, lib: dict) -> list[dict]:
        out = []
        dirs = sorted((d for d in root.rglob("*") if d.is_dir()), key=lambda d: -len(d.parts))
        for d in [root, *dirs]:
            files = [f for f in d.iterdir() if f.is_file()]
            videos = {f.stem for f in files if f.suffix.lower() in VIDEO_EXTS}
            if len(videos) == 1:  # a renamed video still owns the folder's one .nfo and its pictures
                lone = [f.stem for f in files if f.suffix.lower() == ".nfo" and f.name.lower() not in ("tvshow.nfo", "season.nfo")]
                if len(lone) == 1:
                    videos.add(lone[0])
            has_video_below = videos or any(x.is_file() and x.suffix.lower() in VIDEO_EXTS for x in d.rglob("*"))
            loose = []
            for f in files:
                ext = f.suffix.lower()
                if ext in VIDEO_EXTS or f.name.startswith("."):
                    continue
                if FOLDER_ART.match(f.name):
                    if not has_video_below and d != root:
                        loose.append(f)
                    continue
                if ext in SUB_EXTS or ext == ".nfo" or ext in IMAGE_EXTS:
                    stem = f.stem
                    if ext in SUB_EXTS:
                        stem = re.sub(r"(\.[a-z]{2,3}(-[a-z]{2})?)?(\.(forced|sdh|cc|default|\d+))*$", "", stem, flags=re.I)
                    elif ext in IMAGE_EXTS:
                        stem = SIDE_SUFFIX.sub("", stem)
                    if stem not in videos and not any(v.startswith(stem) for v in videos):
                        loose.append(f)
            if loose:
                out.append({"type": "leftover", "library": lib["name"], "path": str(d), "name": d.name or str(d),
                            "files": [str(f) for f in loose],
                            "detail": ", ".join(f.name for f in loose[:6]) + (f" and {len(loose) - 6} more" if len(loose) > 6 else ""),
                            "fix": "remove"})
            if d != root and not any(d.iterdir()):
                out.append({"type": "empty_folder", "library": lib["name"], "path": str(d), "name": d.name,
                            "detail": str(d.relative_to(root)), "fix": "remove", "files": []})
        return out

    # ----------------------------------------------------------------- repair
    def repair(self, ids: list[str]) -> dict:
        report = self.check()
        chosen = [i for i in report["issues"] if i["id"] in set(ids) and i["fix"] in ("rename", "remove")]
        done, problems = [], []
        removed, entry_ops = [], []
        backup_dir = Path(self.s.config_dir) / "backup" / ("health-" + uuid.uuid4().hex[:8])
        for i in [x for x in chosen if x["fix"] == "rename"]:
            try:
                res = self.svc.scan_and_match(i["path"], auto=False)
                it = res["items"][0]
                lib = next(l for l in self.libraries() if l["name"] == i["library"])
                out = self.svc.execute([self._job(it, it["local"], lib)], "move")[0]
                if out["status"] == "done":
                    done.append({"id": i["id"], "what": f"renamed {i['name']}"})
                else:
                    problems.append(f"{i['name']}: {'; '.join(out.get('warnings') or [out['status']])}")
            except (IndexError, StopIteration, KeyError, PermissionError, FileNotFoundError) as e:
                problems.append(f"{i['name']}: {e}")
        for i in [x for x in chosen if x["fix"] == "remove"]:
            for f in map(Path, i.get("files", [])):
                if not f.is_file():
                    continue
                b = backup_dir / f"{len(entry_ops)}-{f.name}"
                b.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), b)
                entry_ops.append({"kind": "backup", "action": "replaced", "dst": str(f), "backup": str(b)})
                removed.append(str(f))
            d = Path(i["path"])
            try:
                if i["type"] == "empty_folder" or (d.is_dir() and not any(d.iterdir())):
                    self.svc.organizer._prune(d)
            except OSError:
                pass
            done.append({"id": i["id"], "what": f"removed {len(i.get('files', []))} file(s) in {i['name']}"})
        if entry_ops:
            self.svc.organizer._journal({"id": uuid.uuid4().hex[:12], "time": time.time(), "mode": "repair",
                                         "title": f"Library health: removed {len(removed)} leftover file(s)",
                                         "source": "", "target": str(Path(removed[0]).parent), "ops": entry_ops})
        return {"done": done, "problems": problems}

    def save_last(self, report: dict):
        p = Path(self.s.config_dir) / "health.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(report), encoding="utf-8")

    def last(self) -> dict | None:
        p = Path(self.s.config_dir) / "health.json"
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
