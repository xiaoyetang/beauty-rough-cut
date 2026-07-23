#!/usr/bin/env python3
"""Two-level cleanup for a beauty-rough-cut session directory.

Level 1 — regenerable intermediates (safe; Claude may run with --yes after user asks):
    edit/export_segs*/          per-segment render temp (resumable cache)
    edit/proxy/                 preview proxies
    edit/showcase/thumbs/       picker thumbnails
    edit/showcase/*_sheet_*.png contact sheets
    edit/showcase/_*.png        misc check frames
  Never touches: *.json, *.md, *.srt (decision records), exports, sources.

Level 2 — source-level files (IRREVERSIBLE; Claude must NOT run this for the user —
  print the command and let the user execute it themselves):
    every sources[].path found in edit/*.edl.json and edit/showcase.json
    edit/*_粗剪.mp4  (referenced by the 剪映 project: final export unaffected,
                      but the episode can no longer be re-edited in 剪映)

Default is a DRY RUN (list + sizes only). Add --yes to actually delete.
Level 2 additionally requires --i-understand-originals-are-gone-forever.

Usage:
  cleanup.py --dir <videos_dir> --level 1
  cleanup.py --dir <videos_dir> --level 1 --yes
  cleanup.py --dir <videos_dir> --level 2            # list only
"""
import argparse
import glob
import json
import os
import shutil
import sys


def du(path):
    if os.path.isfile(path):
        return os.path.getsize(path)
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def human(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f}{unit}" if unit != "B" else f"{n}B"
        n /= 1024


def level1_targets(d):
    pats = ["edit/export_segs", "edit/export_segs_preview", "edit/proxy",
            "edit/showcase/thumbs"]
    out = [os.path.join(d, p) for p in pats if os.path.exists(os.path.join(d, p))]
    out += glob.glob(os.path.join(d, "edit/showcase/*_sheet*.png"))
    out += glob.glob(os.path.join(d, "edit/showcase/_*.png"))
    return out


def level2_targets(d):
    srcs, exports = [], []
    for jp in glob.glob(os.path.join(d, "edit/*.json")):
        if jp.endswith(".bak"):
            continue
        try:
            data = json.load(open(jp, encoding="utf-8"))
        except Exception:
            continue
        for s in data.get("sources", []):
            p = s.get("path")
            if p and os.path.exists(p) and p not in srcs:
                srcs.append(p)
    exports = [p for p in glob.glob(os.path.join(d, "edit/*_粗剪.mp4"))]
    return srcs, exports


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--level", type=int, choices=[1, 2], required=True)
    ap.add_argument("--yes", action="store_true", help="actually delete (default: dry run)")
    ap.add_argument("--i-understand-originals-are-gone-forever", action="store_true")
    args = ap.parse_args()
    d = os.path.abspath(args.dir)

    if args.level == 1:
        targets = level1_targets(d)
        if not targets:
            print("level 1: nothing to clean.")
            return
        total = 0
        for t in targets:
            sz = du(t)
            total += sz
            print(f"  {human(sz):>8}  {t}")
        print(f"level 1 total: {human(total)}")
        if not args.yes:
            print("dry run — rerun with --yes to delete.")
            return
        for t in targets:
            if os.path.isdir(t):
                shutil.rmtree(t, ignore_errors=True)
            else:
                try:
                    os.remove(t)
                except OSError:
                    pass
        print(f"deleted. freed ~{human(total)}.")
    else:
        srcs, exports = level2_targets(d)
        total = 0
        print("SOURCE VIDEOS (gone forever if deleted):")
        for p in srcs:
            sz = du(p)
            total += sz
            print(f"  {human(sz):>8}  {p}")
        print("EXPORTS still referenced by 剪映 (final export unaffected; re-edit impossible):")
        for p in exports:
            sz = du(p)
            total += sz
            print(f"  {human(sz):>8}  {p}")
        print(f"level 2 total: {human(total)}")
        if not (args.yes and args.i_understand_originals_are_gone_forever):
            print("dry run — level 2 requires BOTH --yes AND "
                  "--i-understand-originals-are-gone-forever.")
            print("This script is meant to be run BY THE USER, not by the agent.")
            return
        for p in srcs + exports:
            try:
                os.remove(p)
                print(f"deleted {p}")
            except OSError as e:
                print(f"FAILED {p}: {e}")


if __name__ == "__main__":
    main()
