#!/usr/bin/env python3
"""Detect no-narration process spans from an SRT and emit a speed EDL.

Input : one SRT whose timeline is the CONCATENATION of the given source videos
        (in the order they are passed), plus the ordered source video files.
Logic : gaps between subtitle cues that are >= --min-speedup seconds are treated
        as "process" spans (silent 上妆/晕染) and get sped up; everything else
        stays 1x. Segments are then split at video boundaries so each references
        exactly one source file (with source-local timestamps).
Output: <out>.edl.json  (machine)  and  <out>.review.md  (human calibration view).

Speed tiers (all configurable):
  process length  4s..15s  -> 5x
  process length  > 15s    -> 10x
A small inward pad protects speech at the edges of each process span.

Usage:
  srt_to_speed_edl.py --srt session.srt \
      --sources A.MOV B.MOV C.MOV \
      --out edit/session
"""
import argparse
import json
import os
import re
import sys

SEC = 1_000_000

TIME_RE = re.compile(r"(\d\d):(\d\d):(\d\d)[,.](\d\d\d)")


def parse_srt(path):
    """Return list of (start_us, end_us, text)."""
    with open(path, "r", encoding="utf-8-sig") as f:
        raw = f.read()
    cues = []
    # Split on blank lines between cue blocks.
    for block in re.split(r"\n\s*\n", raw):
        block = block.strip()
        if not block:
            continue
        times = TIME_RE.findall(block)
        if len(times) < 2:
            continue
        (h1, m1, s1, ms1), (h2, m2, s2, ms2) = times[0], times[1]
        start = ((int(h1) * 3600 + int(m1) * 60 + int(s1)) * 1000 + int(ms1)) * 1000
        end = ((int(h2) * 3600 + int(m2) * 60 + int(s2)) * 1000 + int(ms2)) * 1000
        # text = everything after the second timestamp line
        lines = [ln for ln in block.splitlines()]
        text_lines = []
        seen_arrow = False
        for ln in lines:
            if "-->" in ln:
                seen_arrow = True
                continue
            if seen_arrow:
                text_lines.append(ln.strip())
        text = " ".join(t for t in text_lines if t)
        cues.append((start, end, text))
    cues.sort(key=lambda c: c[0])
    return cues


def probe_duration_us(path):
    """Duration in microseconds via pyJianYingDraft's VideoMaterial (pymediainfo)."""
    import pyJianYingDraft as d
    return d.VideoMaterial(os.path.abspath(path)).duration


def fmt(us):
    s = us / SEC
    m, sec = divmod(s, 60)
    return f"{int(m):02d}:{sec:06.3f}"


def compute_gaps(cues, total_us):
    """Gaps (no-speech spans) as [start_us, end_us], including head and tail."""
    gaps = []
    covered_end = 0
    for start, end, _ in cues:
        if start > covered_end:
            gaps.append([covered_end, start])
        covered_end = max(covered_end, end)
    if covered_end < total_us:
        gaps.append([covered_end, total_us])
    return gaps


def cue_text_before(cues, t_us):
    best = None
    for s, e, txt in cues:
        if e <= t_us:
            best = txt
    return best or ""


def cue_text_after(cues, t_us):
    for s, e, txt in cues:
        if s >= t_us:
            return txt
    return ""


def build_segments(gaps, total_us, boundaries, min_speedup_us, tier10_us,
                   speed_mid, speed_high, pad_us):
    """Return flat 1x/process partition of [0,total], then split at boundaries.

    Each output segment: dict(concat_start, concat_end, speed, kind).
    """
    # 1) select process gaps and apply inward pad
    process = []
    for g0, g1 in gaps:
        if (g1 - g0) < min_speedup_us:
            continue
        length = g1 - g0
        p0, p1 = g0 + pad_us, g1 - pad_us
        if p1 - p0 < min(min_speedup_us, 2 * SEC):
            # padding ate too much; shrink pad symmetrically
            p0, p1 = g0, g1
        speed = speed_high if length > tier10_us else speed_mid
        process.append((p0, p1, speed))
    process.sort()

    # 2) tile [0,total] with alternating 1x / process
    segs = []
    t = 0
    for p0, p1, spd in process:
        if p0 > t:
            segs.append(dict(concat_start=t, concat_end=p0, speed=1.0, kind="talk"))
        segs.append(dict(concat_start=p0, concat_end=p1, speed=float(spd), kind="process"))
        t = p1
    if t < total_us:
        segs.append(dict(concat_start=t, concat_end=total_us, speed=1.0, kind="talk"))

    # 3) split each seg at video boundaries (absolute concat times)
    cut_points = sorted(set(boundaries))
    out = []
    for s in segs:
        a, b = s["concat_start"], s["concat_end"]
        edges = [a] + [c for c in cut_points if a < c < b] + [b]
        for i in range(len(edges) - 1):
            out.append(dict(concat_start=edges[i], concat_end=edges[i + 1],
                            speed=s["speed"], kind=s["kind"]))
    return out


def map_to_source(seg, offsets, sources):
    """Attach src_index + source-local timerange to a segment fully inside one source."""
    a = seg["concat_start"]
    # find source index: largest offset <= a
    idx = 0
    for i, off in enumerate(offsets):
        if a >= off:
            idx = i
    off = offsets[idx]
    seg2 = dict(seg)
    seg2["src_index"] = idx
    seg2["src_path"] = sources[idx]
    seg2["src_start_us"] = a - off
    seg2["src_end_us"] = seg["concat_end"] - off
    return seg2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--srt", required=True)
    ap.add_argument("--sources", nargs="+", required=True,
                    help="source video files IN CONCATENATION ORDER")
    ap.add_argument("--out", required=True, help="output path prefix (no extension)")
    ap.add_argument("--min-speedup", type=float, default=4.0)
    ap.add_argument("--tier10", type=float, default=15.0,
                    help="process spans longer than this get 10x")
    ap.add_argument("--speed-mid", type=float, default=5.0)
    ap.add_argument("--speed-high", type=float, default=10.0)
    ap.add_argument("--pad", type=float, default=0.15)
    args = ap.parse_args()

    sources = [os.path.abspath(p) for p in args.sources]
    durations = [probe_duration_us(p) for p in sources]
    offsets = []
    acc = 0
    for dur in durations:
        offsets.append(acc)
        acc += dur
    total_us = acc
    boundaries = offsets[1:]  # internal cut points

    cues = parse_srt(args.srt)
    srt_end = max((e for _, e, _ in cues), default=0)

    gaps = compute_gaps(cues, total_us)
    segs = build_segments(gaps, total_us, boundaries,
                          int(args.min_speedup * SEC), int(args.tier10 * SEC),
                          args.speed_mid, args.speed_high, int(args.pad * SEC))
    segs = [map_to_source(s, offsets, sources) for s in segs]

    # output-timeline durations
    out_total = 0
    for s in segs:
        src_dur = s["src_end_us"] - s["src_start_us"]
        s["out_dur_us"] = round(src_dur / s["speed"])
        s["out_start_us"] = out_total
        out_total += s["out_dur_us"]

    edl = dict(
        srt=os.path.abspath(args.srt),
        total_us=total_us,
        out_total_us=out_total,
        sources=[dict(path=p, duration_us=d) for p, d in zip(sources, durations)],
        params=dict(min_speedup_s=args.min_speedup, tier10_s=args.tier10,
                    speed_mid=args.speed_mid, speed_high=args.speed_high, pad_s=args.pad),
        segments=segs,
    )
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    edl_path = args.out + ".edl.json"
    with open(edl_path, "w", encoding="utf-8") as f:
        json.dump(edl, f, ensure_ascii=False, indent=2)

    # review.md
    proc = [s for s in segs if s["kind"] == "process"]
    review = []
    review.append(f"# 变速方案 review — {os.path.basename(args.srt)}\n")
    review.append(f"- 源视频拼接总时长: **{fmt(total_us)}** ({total_us/SEC:.1f}s)")
    review.append(f"- SRT 最后字幕结束: {fmt(srt_end)} (与总时长差 {(total_us-srt_end)/SEC:.1f}s = 片尾静音)")
    review.append(f"- 变速后输出时长: **{fmt(out_total)}** ({out_total/SEC:.1f}s), 省下 {(total_us-out_total)/SEC:.1f}s")
    review.append(f"- 检测到 **{len(proc)}** 个加速过程段 (min={args.min_speedup}s, 5x/10x分界={args.tier10}s, pad={args.pad}s)")
    review.append(f"- 总片段数(含1x, 已按视频边界拆分): {len(segs)}\n")
    review.append("## 加速过程段清单\n")
    review.append("（# 为全局段编号，与审核网页里的行号一致）\n")
    review.append("| # | 拼接时间(起-止) | 时长 | 倍速 | 源文件 | 前文 → 后文 |")
    review.append("|---|---|---|---|---|---|")
    proc_rows = [(gi, s) for gi, s in enumerate(segs, 1) if s["kind"] == "process"]
    for i, s in proc_rows:
        length = (s["concat_end"] - s["concat_start"]) / SEC
        before = cue_text_before(cues, s["concat_start"])[-14:]
        after = cue_text_after(cues, s["concat_end"])[:14]
        src = os.path.basename(s["src_path"])
        review.append(f"| {i} | {fmt(s['concat_start'])}-{fmt(s['concat_end'])} | "
                      f"{length:.1f}s | {int(s['speed'])}x | {src} | …{before} → {after}… |")
    review_path = args.out + ".review.md"
    with open(review_path, "w", encoding="utf-8") as f:
        f.write("\n".join(review) + "\n")

    print(f"EDL   -> {edl_path}")
    print(f"review-> {review_path}")
    print(f"total {total_us/SEC:.1f}s -> output {out_total/SEC:.1f}s "
          f"(saved {(total_us-out_total)/SEC:.1f}s), {len(proc)} process spans, {len(segs)} segments")


if __name__ == "__main__":
    main()
