#!/usr/bin/env python3
"""Render kept showcase candidates as individual slow-motion clips.

Each candidate with keep=true -> one mp4 at source resolution, slowed to its
`slow` factor (e.g. 0.3-0.5x), muted (music goes over them in the editor).
Files are numbered for easy drag-into-editor ordering.

Default is plain slowdown (fast). --interpolate bakes optical-flow smoothing
here (slow render, can artifact on fast hand/hair motion) — usually better to
enable frame interpolation (智能补帧) in 剪映/CapCut instead.
--original exports the trimmed clips at original speed, if you prefer doing
slow-mo + beat-sync entirely in the editor.

Usage:
  export_showcase.py --json edit/showcase.json --outdir edit/showcase/out
"""
import argparse
import json
import os
import subprocess
import sys

SEC = 1_000_000
FFMPEG = "ffmpeg"


def default_encoder():
    return "h264_videotoolbox" if sys.platform == "darwin" else "libx264"


def vcodec_args(encoder):
    if encoder == "libx264":
        return ["-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p"]
    return ["-c:v", encoder, "-b:v", "40M"]


def run(cmd):
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if r.returncode != 0:
        sys.exit(f"ffmpeg failed:\n{' '.join(cmd)}\n{r.stderr[-1500:]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--interpolate", action="store_true", help="optical-flow smooth (slow)")
    ap.add_argument("--original", action="store_true", help="export at original speed")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--encoder", default=default_encoder())
    args = ap.parse_args()

    with open(args.json, "r", encoding="utf-8") as f:
        data = json.load(f)
    sources = data["sources"]
    kept = [c for c in data["candidates"] if c.get("keep")]
    if not kept:
        sys.exit("no candidates marked keep=true — pick some in the picker first.")
    os.makedirs(args.outdir, exist_ok=True)
    vcodec = vcodec_args(args.encoder)

    print(f"exporting {len(kept)} clips -> {args.outdir}")
    for n, c in enumerate(kept, 1):
        src = sources[c["src_index"]]["path"]
        start = c["start_us"] / SEC
        dur = (c["end_us"] - c["start_us"]) / SEC
        slow = 1.0 if args.original else float(c["slow"])
        safe_label = c["label"].replace("/", "-").replace(" ", "")
        tag = "orig" if args.original else f"{slow:g}x"
        out = os.path.join(args.outdir, f"{n:02d}_{safe_label}_{tag}.mp4")

        if slow >= 1.0:
            vf = f"fps={args.fps}"
        elif args.interpolate:
            vf = (f"setpts=PTS/{slow},"
                  f"minterpolate=fps={args.fps}:mi_mode=mci:mc_mode=aobmc:vsbmc=1")
        else:
            vf = f"setpts=PTS/{slow},fps={args.fps}"

        run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
             "-ss", f"{start:.4f}", "-i", src, "-t", f"{dur:.4f}",
             "-vf", vf, "-an", *vcodec,
             "-movflags", "+faststart", out])
        out_dur = dur / slow
        print(f"[{n}/{len(kept)}] {c['label']}: {dur:.1f}s @ {tag} -> {out_dur:.1f}s  "
              f"{os.path.basename(out)}")

    print("done. Drop the clips at your intro/outro, enable frame interpolation "
          "(智能补帧) for smoother slow-mo, then beat-sync to your music.")


if __name__ == "__main__":
    main()
