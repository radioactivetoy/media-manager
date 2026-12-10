"""Command line: `mediamgr serve | scan | sort | history | undo`."""
from __future__ import annotations

import argparse
import json
import os
import sys

from .matcher import make_job
from .service import Service


def _fmt_guess(g: dict) -> str:
    if g["kind"] == "movie":
        return f"{g['title']} ({g['year'] or '?'})" + (f" part {g['part']}" if g.get("part") else "")
    if g.get("air_date"):
        return f"{g['title']} {g['air_date']}"
    eps = "-".join(f"E{e:02d}" for e in g["episodes"])
    return f"{g['title']} S{(g['season'] or 0):02d}{eps}"


def cmd_serve(args):
    import uvicorn

    from .web import create_app

    uvicorn.run(create_app(worker=True), host=args.host, port=args.port, log_level="info")


def cmd_scan(args):
    svc = Service()
    res = svc.scan_and_match(args.path, auto=not args.no_match, recursive=not args.no_recursive)
    if args.json:
        print(json.dumps(res, indent=2, default=str))
        return
    for it in res["items"]:
        m = it["match"]
        match = f"{m['title']} ({m['year']}) [{m['provider']}:{m['id']}] {it['confidence']:.0%}" if m else (it["error"] or "no match")
        print(f"{it['name']}\n    guess: {_fmt_guess(it['guess'])}\n    match: {match}")
    for a in res["archives"]:
        print(f"! {a['folder']}: {a['note']}")
    for e in res["errors"]:
        print(f"! {e}", file=sys.stderr)


def cmd_sort(args):
    """Auto-sort everything matched with enough confidence. Dry run unless --yes. Handy as a torrent 'on complete' hook."""
    svc = Service()
    res = svc.scan_and_match(args.path, recursive=not args.no_recursive)
    jobs, skipped = [], []
    for it in res["items"]:
        if it["match"] and it["confidence"] >= args.min_confidence:
            job = make_job(it, it["match"])
            pick = args.movies if job["kind"] == "movie" else args.tv
            if pick:
                job["library"] = svc.settings.find_folder(pick, "movies" if job["kind"] == "movie" else "tv")
            jobs.append(job)
        else:
            skipped.append(f"{it['name']}: " + (f"low confidence {it['confidence']:.0%}" if it["match"] else (it["error"] or "no match")))
    if not args.yes:
        for p in svc.plan(jobs):
            if p["ok"]:
                print(f"{p['source']}\n -> {p['target']}" + ("  [EXISTS, will skip]" if p["conflict"] else ""))
                for w in p["warnings"]:
                    print(f"    ! {w}")
            else:
                print(f"{p['source']}\n !! {p['error']}")
        print(f"\nDry run: {len(jobs)} to sort. Re-run with --yes to do it.")
    else:
        for r in svc.execute(jobs, args.mode):
            print(f"[{r['status']}] {r.get('title') or r.get('source')} -> {r.get('target', '')}")
            for w in r.get("warnings", []):
                print(f"    ! {w}")
    for s in skipped:
        print(f"skipped {s}")
    for a in res["archives"]:
        print(f"! {a['folder']}: {a['note']}")


def cmd_info(args):
    from .mediainfo import probe
    for path in args.paths:
        info = probe(path)
        if args.json:
            print(json.dumps({path: info}, indent=2))
            continue
        print(path)
        if info.get("error"):
            print(f"  ! {info['error']}")
            continue
        v = info.get("video") or {}
        mins = f"{info['duration'] // 60} min" if info.get("duration") else ""
        print(f"  {info['container']}  {mins}  {info['size'] / 1e9:.2f} GB")
        if v:
            print(f"  video: {v['codec']} {v.get('width')}x{v.get('height')} {info.get('resolution', '')} {v.get('hdr', '')}".rstrip())
        for a in info["audio"]:
            print(f"  audio: {a['codec']} {a['channels']} {a['language']} {a['title']}".rstrip())
        for s in info["subtitles"]:
            print(f"  subtitle: {s['codec']} {s['language']} {'forced' if s['forced'] else ''} {s['title']}".rstrip())


def cmd_history(args):
    for e in Service().organizer.history(args.limit):
        flag = " (undone)" if e.get("undone") else ""
        print(f"{e['id']}  {e['mode']:8} {e['title']}{flag}\n    {e['source']} -> {e['target']}")


def cmd_auto(args):
    """One run of the automatic sorting (watch folders and tagged torrents), e.g. from cron."""
    svc = Service()
    if not svc.auto.enabled():
        sys.exit("Automatic sorting is off: tick Watch on a folder or set up a torrent client in Settings.")
    for r in svc.auto.run_once():
        print(f"{r['source']}: {len(r.get('sorted', []))} sorted, {len(r.get('waiting', []))} waiting"
              + (f", tagged {r['tagged']}" if r.get("tagged") else ""))
        for w in r.get("waiting", []):
            print(f"  ? {w['name']}: {w['why']}")
        for e in r.get("errors", []):
            print(f"  ! {e}")


def cmd_undo(args):
    r = Service().organizer.undo(args.id)
    print(f"undone: {r['title']}")
    for p in r["problems"]:
        print(f"  ! {p}")


def cmd_password(args):
    import getpass

    from .auth import Auth
    from .config import load_settings

    pw = args.password or getpass.getpass("New password: ")
    Auth(load_settings().config_dir).set_password(args.user, pw)
    print(f"Saved. Sign in as {args.user!r}.")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mediamgr", description="Sort downloaded movies and TV episodes into a library.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("serve", help="run the web interface")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8080)
    p.set_defaults(func=cmd_serve)
    p = sub.add_parser("scan", help="show what is in a folder and what it matches")
    p.add_argument("path")
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-match", action="store_true", help="only parse names, no metadata lookups")
    p.add_argument("--no-recursive", action="store_true", help="only files directly in this folder")
    p.set_defaults(func=cmd_scan)
    p = sub.add_parser("sort", help="auto-sort confident matches (dry run unless --yes)")
    p.add_argument("path")
    p.add_argument("--yes", action="store_true")
    p.add_argument("--mode", choices=["move", "copy", "hardlink"])
    p.add_argument("--min-confidence", type=float, default=0.8)
    p.add_argument("--movies", metavar="LIBRARY", help="name or path of the Movies library (needed when there are several)")
    p.add_argument("--tv", metavar="LIBRARY", help="name or path of the TV shows library (needed when there are several)")
    p.add_argument("--no-recursive", action="store_true", help="only files directly in this folder")
    p.set_defaults(func=cmd_sort)
    p = sub.add_parser("info", help="show resolution, codecs and audio/subtitle tracks of video files")
    p.add_argument("paths", nargs="+")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_info)
    p = sub.add_parser("history", help="list past sorts")
    p.add_argument("--limit", type=int, default=50)
    p.set_defaults(func=cmd_history)
    p = sub.add_parser("auto", help="run the watch folders and tagged torrents once")
    p.set_defaults(func=cmd_auto)
    p = sub.add_parser("undo", help="put a sorted item back where it came from")
    p.add_argument("id")
    p.set_defaults(func=cmd_undo)
    p = sub.add_parser("set-password", help="create or reset the web login")
    p.add_argument("user")
    p.add_argument("--password", help="omit to be asked")
    p.set_defaults(func=cmd_password)
    args = ap.parse_args(argv)
    os.umask(int(os.environ.get("UMASK", "002"), 8))  # group-writable files by default, like most NAS apps
    try:
        args.func(args)
    except (PermissionError, FileNotFoundError) as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
