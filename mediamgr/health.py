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
from .organizer import PlanError, write_atomic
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
    "missing_saga": "Missing from a saga",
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
    def check(self, names: list[str] | None = None, naming: bool = True, online: bool = False,
              paths: list[str] | None = None) -> dict:
        """paths: only these folders (each inside a library); none = every library."""
        chosen = [str(Path(p).resolve()) for p in paths or []]
        issues: list[dict] = []
        notes: list[str] = []
        counted = 0
        sagas_seen: dict[str, dict] = {}  # saga name -> {"parts", "have", "library", "path"}
        for lib in self.libraries():
            if names and lib["name"] not in names:
                continue
            root = Path(lib["path"]).resolve()
            if chosen:
                targets = [Path(p) for p in chosen if Path(p).is_relative_to(root)]
                targets = [t for t in targets if not any(t != o and t.is_relative_to(o) for o in targets)]
                if not targets:
                    continue
            else:
                targets = [root]
            items, got = [], set()
            for t in targets:
                for it in self.svc.scan_and_match(str(t), auto=False, recursive=True)["items"]:
                    if it["path"] not in got:
                        got.add(it["path"])
                        items.append(it)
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
                if online and local["kind"] == "movie":
                    self._saga_parts(local, lib, sagas_seen, notes)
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
            checked_online = set()
            if online:
                shows = {}
                for (show_id, title, season), eps in seasons.items():
                    shows.setdefault((show_id, title), set()).update((season, e) for e in eps)
                for (show_id, title), have in shows.items():
                    found = self._show_gaps(show_id, title, have, lib, notes)
                    if found is not None:
                        checked_online.add(show_id)
                        issues.extend(found)
            for (show_id, title, season), eps in seasons.items():
                if show_id in checked_online:
                    continue
                if not eps or season == 0 or season > 1900:  # specials, and daily shows numbered by year
                    continue
                gaps = [e for e in range(1, max(eps) + 1) if e not in eps]
                if gaps:
                    issues.append({"type": "missing_episodes", "library": lib["name"], "path": show_id,
                                   "name": f"{title} season {season}", "title": title,
                                   "detail": "Missing " + ", ".join(f"E{e:02d}" for e in gaps[:30])
                                   + (" and more" if len(gaps) > 30 else "") + f" (has up to E{max(eps):02d}).",
                                   "fix": None, "show": title, "season": season, "episodes": gaps[:60]})
            for t in targets:
                issues.extend(self._leftovers(t, lib))
        for name, sg in sagas_seen.items():
            today = time.strftime("%Y-%m-%d")
            missing = [p for p in sg["parts"] if p["released"] and p["released"] <= today
                       and p["id"] not in sg["have_ids"] and (p["title"].lower(), p["year"]) not in sg["have"]]
            if missing:
                issues.append({"type": "missing_saga", "library": sg["library"], "path": sg["path"], "name": name,
                               "title": name, "fix": None,
                               "detail": f"Has {len(sg['parts']) - len(missing)} of {len(sg['parts'])}. Missing: "
                               + ", ".join(f"{p['title']} ({p['year']})" if p["year"] else p["title"] for p in missing)})
        for i in issues:
            i["id"] = _id(i["type"], i["path"], i.get("detail", ""))
            i["label"] = TYPES[i["type"]]
        return {"time": time.time(), "videos": counted, "libraries": [l["name"] for l in self.libraries()],
                "paths": chosen,
                "online": online, "notes": sorted(set(notes)), "issues": issues}

    # ----------------------------------------------------------------- online
    def _site_for(self, ids: dict[str, str], kind: str) -> tuple[str, str] | None:
        """The best site this title has an id for: your chosen site first, then the others that are set up."""
        P = self.svc.providers
        order = [P.choice(kind), "tmdb", "tvdb", "tvmaze", "trakt", "fake"]
        for site in dict.fromkeys(order):
            if ids.get(site) and site in ("tmdb", "tvdb", "tvmaze", "trakt", "fake") and P.configured(site):
                if site == "fake" and not P.sites_include_fake():
                    continue
                return site, ids[site]
        return None

    def _local_ids(self, kind: str, local_id: str) -> dict[str, str]:
        from .providers.local import _ids, parse_nfo
        nfo = Path(local_id) / "tvshow.nfo" if kind == "tv" else Path(local_id)
        r = parse_nfo(nfo)
        return _ids(r) if r is not None else {}

    def _show_gaps(self, show_id, title, have, lib, notes) -> list[dict] | None:
        site = self._site_for(self._local_ids("tv", show_id), "tv")
        if not site:
            notes.append(f"{title}: its .nfo has no id for a site you have set up, so only gaps inside seasons are shown.")
            return None
        try:
            eps = self.svc.providers.get(site[0]).episode_list(site[1])
        except (ProviderError, Exception) as e:  # one show's site trouble must not stop the check
            notes.append(f"{title}: {e}")
            return None
        today = time.strftime("%Y-%m-%d")
        aired = [e for e in eps if e.season > 0 and e.episode and (e.aired and e.aired <= today)]
        by_season: dict[int, list[int]] = defaultdict(list)
        for e in aired:
            if (e.season, e.episode) not in have:
                by_season[e.season].append(e.episode)
        totals = defaultdict(int)
        for e in aired:
            totals[e.season] += 1
        out = []
        for season, miss in sorted(by_season.items()):
            miss = sorted(set(miss))
            whole = len(miss) == totals[season]
            detail = (f"The whole season is missing ({len(miss)} episodes)." if whole else
                      "Missing " + ", ".join(f"E{e:02d}" for e in miss[:30]) + (" and more" if len(miss) > 30 else "")
                      + f" of {totals[season]} aired.")
            out.append({"type": "missing_episodes", "library": lib["name"], "path": show_id,
                        "name": f"{title} season {season}", "title": f"{title} · Season {season}", "detail": detail,
                        "fix": None, "show": title, "season": season, "episodes": [] if whole else miss[:60]})
        return out

    def _saga_parts(self, local, lib, sagas_seen, notes):
        ids = self._local_ids("movie", local["id"])
        site = self._site_for(ids, "movie")
        title_key = (local["title"].lower(), local.get("year"))
        for sg in sagas_seen.values():  # already known as part of a saga: just tick it off
            if title_key in {(p["title"].lower(), p["year"]) for p in sg["parts"]} or (site and site[1] in {p["id"] for p in sg["parts"]}):
                sg["have"].add(title_key)
                if site:
                    sg["have_ids"].add(site[1])
                return
        if not site:
            return
        try:
            name, parts = self.svc.providers.get(site[0]).collection_parts(site[1])
        except (ProviderError, Exception) as e:
            if "no sagas" not in str(e):
                notes.append(f"{local['title']}: {e}")
            return
        if not name:
            return
        sg = sagas_seen.setdefault(name, {"parts": parts, "have": set(), "have_ids": set(), "library": lib["name"],
                                          "path": str(Path(local["id"]).parent.parent)})
        sg["have"].add(title_key)
        sg["have_ids"].add(site[1])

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

    def _leftovers(self, start: Path, lib: dict) -> list[dict]:
        root = Path(lib["path"]).resolve()
        out = []
        dirs = sorted((d for d in start.rglob("*") if d.is_dir()), key=lambda d: -len(d.parts))
        for d in [start, *dirs]:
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
    def repair(self, ids: list[str], paths: list[str] | None = None) -> dict:
        with self.svc.lock:
            return self._repair(ids, paths)

    def _repair(self, ids: list[str], paths: list[str] | None) -> dict:
        report = self.check(paths=paths)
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
            n = 0
            for f in map(Path, i.get("files", [])):
                if not f.is_file():
                    continue
                b = backup_dir / f"{len(entry_ops)}-{f.name}"
                try:
                    b.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(f), b)
                except OSError as e:  # keep going: what was already moved must still reach History for undo
                    problems.append(f"{f.name}: {e.strerror or e}")
                    continue
                entry_ops.append({"kind": "backup", "action": "replaced", "dst": str(f), "backup": str(b)})
                removed.append(str(f))
                n += 1
            d = Path(i["path"])
            try:
                if i["type"] == "empty_folder" or (d.is_dir() and not any(d.iterdir())):
                    self.svc.organizer._prune(d)
            except OSError:
                pass
            done.append({"id": i["id"], "what": f"removed {n} file(s) in {i['name']}"})
        if entry_ops:
            self.svc.organizer._journal({"id": uuid.uuid4().hex[:12], "time": time.time(), "mode": "repair",
                                         "title": f"Library health: removed {len(removed)} leftover file(s)",
                                         "source": "", "target": str(Path(removed[0]).parent), "ops": entry_ops})
        return {"done": done, "problems": problems}

    def save_last(self, report: dict):
        p = Path(self.s.config_dir) / "health.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(p, json.dumps(report))

    def last(self) -> dict | None:
        p = Path(self.s.config_dir) / "health.json"
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
