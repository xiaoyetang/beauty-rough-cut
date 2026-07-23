#!/usr/bin/env python3
"""FALLBACK transcription — only when the user has NO 剪映-exported SRT.

The normal workflow uses the user's own 剪映 SRT (fast, aligned). This is the
offline backup: local FunASR (paraformer-zh) -> SRT that srt_to_speed_edl.py can
consume. UNTESTED on this machine (FunASR not installed by default). First run
downloads models (~1GB) from ModelScope, then works offline.

Setup:  pip3 install funasr modelscope   (reuses the system torch)

Usage:
  transcribe_funasr.py --video IMG.MOV --out edit/IMG.srt
  # for multiple clips concatenated in one timeline, transcribe each and offset
  # the SRT times by the cumulative durations yourself, or transcribe a pre-joined file.
"""
import argparse
import os
import subprocess
import sys
import tempfile

FFMPEG = "/opt/homebrew/bin/ffmpeg" if os.path.exists("/opt/homebrew/bin/ffmpeg") else "ffmpeg"


def extract_audio(video, wav):
    subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                    "-i", video, "-vn", "-ac", "1", "-ar", "16000",
                    "-c:a", "pcm_s16le", wav], check=True)


def ms_to_srt(ms):
    h, ms = divmod(int(ms), 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", required=True, help="output .srt path")
    args = ap.parse_args()

    try:
        from funasr import AutoModel
    except ImportError:
        sys.exit("FunASR not installed. Run: pip3 install funasr modelscope")

    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, "a.wav")
        extract_audio(args.video, wav)
        model = AutoModel(model="paraformer-zh", vad_model="fsmn-vad",
                          vad_kwargs={"max_single_segment_time": 30000},
                          punc_model="ct-punc", disable_update=True)
        res = model.generate(input=wav, batch_size_s=300)

    r = res[0]
    cues = []
    # Prefer sentence_info (per-sentence start/end in ms); else group char timestamps.
    if r.get("sentence_info"):
        for si in r["sentence_info"]:
            cues.append((si["start"], si["end"], si["text"]))
    else:
        text, ts = r.get("text", ""), r.get("timestamp", [])
        chars = [c for c in text if not c.isspace()]
        buf, start = [], None
        for i, ch in enumerate(chars):
            if i >= len(ts):
                break
            if start is None:
                start = ts[i][0]
            buf.append(ch)
            end = ts[i][1]
            # break every ~12 chars or on punctuation
            if len(buf) >= 12 or ch in "，。！？、":
                cues.append((start, end, "".join(buf)))
                buf, start = [], None
        if buf:
            cues.append((start, ts[min(len(chars), len(ts)) - 1][1], "".join(buf)))

    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        for i, (a, b, txt) in enumerate(cues, 1):
            f.write(f"{i}\n{ms_to_srt(a)} --> {ms_to_srt(b)}\n{txt.strip()}\n\n")
    print(f"wrote {len(cues)} cues -> {args.out}")


if __name__ == "__main__":
    main()
