#!/usr/bin/env python3
"""Extract tiled contact sheets from a video so Claude can eyeball the content.

Used in the showcase phase to locate good moments (抬眼/睁眼/微笑/抚发…). This
machine's ffmpeg has no drawtext, so there is NO timestamp burned in — read time
from grid position instead:  time_seconds = (row * cols + col) / fps
(0-indexed, left-to-right then top-to-bottom).

Usage:
  make_contact_sheets.py --video VID.MP4 --out edit/showcase/v1 [--fps 1] [--cols 10] [--rows 7] [--h 380]
  # writes v1_sheet_01.png, v1_sheet_02.png, ...  (one row of `rows` per sheet)
"""
import argparse
import math
import os
import subprocess
import sys

FFMPEG = "/opt/homebrew/bin/ffmpeg" if os.path.exists("/opt/homebrew/bin/ffmpeg") else "ffmpeg"
FFPROBE = "/opt/homebrew/bin/ffprobe" if os.path.exists("/opt/homebrew/bin/ffprobe") else "ffprobe"


def duration(path):
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=noprint_wrappers=1:nokey=1", path],
                       stdout=subprocess.PIPE, text=True)
    return float(r.stdout.strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", required=True, help="output path prefix (no extension)")
    ap.add_argument("--fps", type=float, default=1.0, help="frames sampled per second")
    ap.add_argument("--cols", type=int, default=10)
    ap.add_argument("--rows", type=int, default=7, help="rows per sheet")
    ap.add_argument("--h", type=int, default=380, help="cell height px (width auto)")
    args = ap.parse_args()

    dur = duration(args.video)
    n = int(dur * args.fps)
    per_sheet = args.cols * args.rows
    sheets = math.ceil(n / per_sheet)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)

    vf = f"fps={args.fps},scale=-2:{args.h},tile={args.cols}x{args.rows}"
    r = subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                        "-i", args.video, "-vf", vf, args.out + "_sheet_%02d.png"],
                       stderr=subprocess.PIPE, text=True)
    if r.returncode != 0:
        sys.exit(r.stderr[-1000:])
    print(f"{os.path.basename(args.video)}: {dur:.1f}s, ~{n} frames @ {args.fps}fps -> {sheets} sheet(s)")
    print(f"grid: {args.cols} cols. time(s) = (row*{args.cols}+col)/{args.fps:g}  (0-indexed).")
    print(f"sheet k covers seconds [{per_sheet}*(k-1)/{args.fps:g} .. ] ({per_sheet} cells/sheet)")


if __name__ == "__main__":
    main()
