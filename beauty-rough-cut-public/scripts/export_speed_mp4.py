#!/usr/bin/env python3
"""Render the speed EDL to a single mp4 (for further editing in 剪映/CapCut).

Per-segment extract -> lossless concat. Talk segments (1x) keep audio with 30ms
edge fades (avoids pops at cuts). Sped process segments are rendered with
setpts=PTS/speed and a silent audio track (uniform streams for concat).
Segments with "cut": true are skipped entirely.

Encoder: auto-picks h264_videotoolbox on macOS (hardware, fast) or libx264
elsewhere; override with --encoder.

Usage:
  export_speed_mp4.py --edl edit/session.edl.json --out edit/session_roughcut.mp4
  # --preview renders 540p at low bitrate for a fast full check
"""
import argparse
import json
import os
import subprocess
import sys

SEC = 1_000_000
FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"


def default_encoder():
    return "h264_videotoolbox" if sys.platform == "darwin" else "libx264"


def vcodec_args(encoder, preview):
    if encoder == "libx264":
        return ["-c:v", "libx264", "-preset", "fast", "-crf", "23" if preview else "18",
                "-pix_fmt", "yuv420p"]
    bitrate = "3M" if preview else "40M"
    return ["-c:v", encoder, "-b:v", bitrate]


def run(cmd):
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if r.returncode != 0:
        sys.exit(f"ffmpeg failed:\n{' '.join(cmd)}\n{r.stderr[-2000:]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--edl", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--preview", action="store_true", help="540p fast render")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--encoder", default=default_encoder(),
                    help="h264_videotoolbox (macOS) / libx264 / any ffmpeg encoder")
    args = ap.parse_args()

    with open(args.edl, "r", encoding="utf-8") as f:
        edl = json.load(f)
    segs = edl["segments"]
    edit_dir = os.path.dirname(os.path.abspath(args.edl))
    seg_dir = os.path.join(edit_dir, "export_segs" + ("_preview" if args.preview else ""))
    os.makedirs(seg_dir, exist_ok=True)

    vcodec = vcodec_args(args.encoder, args.preview)
    scale = "scale=-2:540," if args.preview else ""

    files = []
    total = len(segs)
    n_cut = 0
    for i, s in enumerate(segs):
        if s.get("cut"):
            n_cut += 1
            continue
        src = s["src_path"]
        start = s["src_start_us"] / SEC
        dur = (s["src_end_us"] - s["src_start_us"]) / SEC
        speed = float(s["speed"])
        out_dur = dur / speed
        seg_path = os.path.join(seg_dir, f"seg_{i:03d}.mp4")
        files.append(seg_path)
        if os.path.exists(seg_path):
            continue  # resumable
        if speed <= 1.0:
            afade = (f"afade=t=in:st=0:d=0.03,"
                     f"afade=t=out:st={max(dur-0.03,0):.3f}:d=0.03")
            cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                   "-ss", f"{start:.6f}", "-i", src, "-t", f"{dur:.6f}",
                   "-vf", f"{scale}fps={args.fps}", *vcodec,
                   "-af", afade, "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                   "-movflags", "+faststart", seg_path + ".tmp.mp4"]
        else:
            cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                   "-ss", f"{start:.6f}", "-i", src,
                   "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                   "-t", f"{dur:.6f}",
                   "-filter_complex",
                   f"[0:v]trim=duration={dur:.6f},setpts=PTS/{speed},{scale}fps={args.fps}[v];"
                   f"[1:a]atrim=duration={out_dur:.6f}[a]",
                   "-map", "[v]", "-map", "[a]", *vcodec,
                   "-c:a", "aac", "-b:a", "192k",
                   "-movflags", "+faststart", seg_path + ".tmp.mp4"]
        run(cmd)
        os.replace(seg_path + ".tmp.mp4", seg_path)
        print(f"[{i+1}/{total}] {'1x talk' if speed<=1 else f'{speed:g}x proc'} "
              f"{dur:.1f}s -> {out_dur:.1f}s", flush=True)

    if n_cut:
        print(f"skipped {n_cut} deleted segments", flush=True)
    concat_txt = os.path.join(seg_dir, "_concat.txt")
    with open(concat_txt, "w", encoding="utf-8") as f:
        for p in files:
            f.write(f"file '{p}'\n")
    print("concatenating...", flush=True)
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
         "-f", "concat", "-safe", "0", "-i", concat_txt,
         "-c", "copy", "-movflags", "+faststart", args.out])

    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=noprint_wrappers=1:nokey=1", args.out],
                       stdout=subprocess.PIPE, text=True)
    got = float(r.stdout.strip())
    want = edl["out_total_us"] / SEC
    print(f"done: {args.out}")
    print(f"duration: {got:.1f}s (EDL expects {want:.1f}s, diff {abs(got-want):.1f}s)")


if __name__ == "__main__":
    main()
