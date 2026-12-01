#!/usr/bin/env python3
"""serve_gallery.py — Zero-dependency HTTP server for the X Dark Audio Atlas
with full HTTP Range (206 Partial Content) support for instant audio seeking.

Routing:
  - /               -> <assets-dir>/web/index.html
  - /styles/*, /js/*, /icons/* -> <assets-dir>/web/*
  - /registry.json, /items/*, /banks/*, /compositions/* -> <assets-dir>/*
"""
from __future__ import annotations

import argparse
import mimetypes
import os
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

MIME_EXTRA = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
    ".flac": "audio/flac",
    ".json": "application/json; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".py": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
}

RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


def _resolve_target(assets_dir: Path, raw_path: str) -> Path | None:
    rel = unquote(urlsplit(raw_path).path).lstrip("/")
    if not rel or rel == "index.html":
        candidate = assets_dir / "web" / "index.html"
    elif rel.startswith(("styles/", "js/", "icons/")):
        candidate = assets_dir / "web" / rel
    elif rel == "registry.json" or rel.startswith(("items/", "banks/", "compositions/")):
        candidate = assets_dir / rel
    else:
        candidate = assets_dir / "web" / rel

    try:
        resolved = candidate.resolve()
        resolved.relative_to(assets_dir.resolve())
    except ValueError:
        return None
    if resolved.is_dir():
        idx = resolved / "index.html"
        return idx if idx.is_file() else None
    return resolved if resolved.is_file() else None


def make_handler(assets_dir: Path):
    class AudioAtlasHandler(BaseHTTPRequestHandler):
        def _send_file(self, send_body: bool) -> None:
            fpath = _resolve_target(assets_dir, self.path)
            if fpath is None:
                self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
                return

            size = fpath.stat().st_size
            ext = fpath.suffix.lower()
            ctype = MIME_EXTRA.get(ext) or mimetypes.guess_type(str(fpath))[0] or "application/octet-stream"

            range_hdr = self.headers.get("Range")
            start = 0
            end = size - 1
            status = HTTPStatus.OK

            if range_hdr and size > 0:
                m = RANGE_RE.match(range_hdr.strip())
                if m:
                    s_str, e_str = m.group(1), m.group(2)
                    if s_str:
                        start = int(s_str)
                        end = int(e_str) if e_str else size - 1
                    elif e_str:
                        suffix_len = int(e_str)
                        start = max(0, size - suffix_len)
                        end = size - 1
                    if start > end or start >= size:
                        self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.end_headers()
                        return
                    end = min(end, size - 1)
                    status = HTTPStatus.PARTIAL_CONTENT

            length = max(0, end - start + 1) if size > 0 else 0
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-cache")
            if status == HTTPStatus.PARTIAL_CONTENT:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()

            if not send_body or length == 0:
                return

            with fpath.open("rb") as fp:
                fp.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fp.read(min(65536, remaining))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except BrokenPipeError:
                        break
                    remaining -= len(chunk)

        def do_GET(self) -> None:
            self._send_file(send_body=True)

        def do_HEAD(self) -> None:
            self._send_file(send_body=False)

        def log_message(self, fmt: str, *args) -> None:
            if os.environ.get("AUDIO_LIB_VERBOSE"):
                super().log_message(fmt, *args)

    return AudioAtlasHandler


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve X Dark Audio Atlas locally with HTTP Range support")
    parser.add_argument(
        "--assets-dir",
        type=Path,
        default=Path(".agents/assets/audio-lib"),
        help="Path to audio-lib asset vault",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18771)
    args = parser.parse_args(argv)

    assets_dir = args.assets_dir.expanduser().resolve()
    srv = ThreadingHTTPServer((args.host, args.port), make_handler(assets_dir))
    print(f"[Audio Atlas] Serving {assets_dir} at http://{args.host}:{args.port}/", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
