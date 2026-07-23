#!/usr/bin/env python3
"""Local review server for speed-EDL editing.

Zero-dependency (stdlib only). Serves:
  GET  /            -> review_ui.html (alongside this script)
  GET  /api/edl     -> the EDL JSON from disk
  GET  /api/cues    -> parsed SRT cues [{start_us, end_us, text}]
  POST /api/save    -> overwrite the EDL JSON (previous version kept as .bak)
  GET  /video/<i>   -> i-th source video, with HTTP Range support

Usage:
  review_server.py --edl "/path/to/xxx.edl.json" [--port 8765]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FFMPEG = "/opt/homebrew/bin/ffmpeg" if os.path.exists("/opt/homebrew/bin/ffmpeg") else "ffmpeg"

TIME_RE = re.compile(r"(\d\d):(\d\d):(\d\d)[,.](\d\d\d)")
CHUNK = 1024 * 1024

EDL_PATH = None
UI_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "review_ui.html")
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def load_edl():
    with open(EDL_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def parse_srt(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        raw = f.read()
    cues = []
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
        lines = block.splitlines()
        text_lines, seen = [], False
        for ln in lines:
            if "-->" in ln:
                seen = True
                continue
            if seen:
                text_lines.append(ln.strip())
        cues.append(dict(start_us=start, end_us=end, text=" ".join(t for t in text_lines if t)))
    cues.sort(key=lambda c: c["start_us"])
    return cues


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quiet
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            self._route_get()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_HEAD(self):
        try:
            self._route_get(head=True)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _route_get(self, head=False):
        if self.path == "/" or self.path.startswith("/index"):
            with open(UI_PATH, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head:
                self.wfile.write(body)
        elif self.path == "/api/edl":
            self._json(load_edl())
        elif self.path == "/api/cues":
            edl = load_edl()
            srt = edl.get("srt")
            if srt and os.path.exists(srt):
                self._json(parse_srt(srt))
            else:
                self._json([])
        elif self.path.startswith("/video/"):
            idx = int(self.path.split("/")[2].split("?")[0])
            self._serve_file(self._resolve_source(idx), head=head)
        elif self.path.startswith("/thumb/"):
            parts = self.path.split("/")
            idx, sec = int(parts[2]), float(parts[3].split("?")[0])
            self._serve_thumb(idx, sec, head=head)
        else:
            self._json({"error": "not found"}, 404)

    def _resolve_source(self, idx):
        """Return the proxy path (edit/proxy/<stem>.mp4) if it exists, else original."""
        path = load_edl()["sources"][idx]["path"]
        stem = os.path.splitext(os.path.basename(path))[0]
        proxy = os.path.join(os.path.dirname(EDL_PATH), "proxy", stem + ".mp4")
        return proxy if os.path.exists(proxy) else path

    def _serve_thumb(self, idx, sec, head=False):
        cache_dir = os.path.join(os.path.dirname(EDL_PATH), "showcase", "thumbs")
        os.makedirs(cache_dir, exist_ok=True)
        tp = os.path.join(cache_dir, f"{idx}_{sec:.1f}.jpg")
        if not os.path.exists(tp):
            subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                            "-ss", f"{sec:.2f}", "-i", self._resolve_source(idx),
                            "-frames:v", "1", "-vf", "scale=-2:180", tp],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not os.path.exists(tp):
            self._json({"error": "thumb failed"}, 500)
            return
        with open(tp, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=3600")
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _serve_file(self, path, head=False):
        size = os.path.getsize(path)
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        partial = False
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng.strip())
            if m:
                partial = True
                if m.group(1):
                    start = int(m.group(1))
                    if m.group(2):
                        end = min(int(m.group(2)), size - 1)
                elif m.group(2):  # suffix range: last N bytes
                    start = max(0, size - int(m.group(2)))
        if start >= size:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        length = end - start + 1
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(length))
        self.end_headers()
        if head:
            return
        with open(path, "rb") as f:
            f.seek(start)
            remaining = length
            while remaining > 0:
                chunk = f.read(min(CHUNK, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def do_POST(self):
        try:
            if self.path == "/api/save":
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                if "sources" not in data:
                    self._json({"error": "invalid EDL"}, 400)
                    return
                bak = EDL_PATH + ".bak"
                if not os.path.exists(bak):
                    shutil.copyfile(EDL_PATH, bak)
                tmp = EDL_PATH + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                os.replace(tmp, EDL_PATH)
                self._json({"ok": True})
            else:
                self._json({"error": "not found"}, 404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            self._json({"error": str(e)}, 500)


def main():
    global EDL_PATH, UI_PATH
    ap = argparse.ArgumentParser()
    ap.add_argument("--edl", required=True)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--ui", default="review_ui.html",
                    help="HTML file (in scripts/) served at /")
    args = ap.parse_args()
    EDL_PATH = os.path.abspath(args.edl)
    UI_PATH = args.ui if os.path.isabs(args.ui) else os.path.join(SCRIPT_DIR, args.ui)
    if not os.path.exists(EDL_PATH):
        sys.exit(f"EDL not found: {EDL_PATH}")
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"review server on http://127.0.0.1:{args.port}  edl={EDL_PATH}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
