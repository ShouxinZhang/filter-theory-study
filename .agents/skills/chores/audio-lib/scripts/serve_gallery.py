#!/usr/bin/env python3
"""serve_gallery.py — Local HTTP server for the X Dark Audio Atlas with:
- Full HTTP Range (206 Partial Content) support for instant audio seeking
- GET  /api/presets                  -> venues, distances, aesthetics catalog
- GET  /api/venue-ir/<venue_id>.wav  -> physical stereo venue IR WAV (48 kHz)
- POST /api/save-composition         -> validate, write composition JSON, sync registry
- POST /api/render-composition       -> offline 48 kHz mastered MP3/WAV download

Static routing:
  - /               -> <assets-dir>/web/index.html
  - /styles/*, /js/*, /icons/* -> <assets-dir>/web/*
  - /registry.json, /items/*, /banks/*, /compositions/* -> <assets-dir>/*
"""
from __future__ import annotations

import argparse
import importlib
import io
import json
import mimetypes
import os
import re
import sys
import tempfile
import threading
import wave
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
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
VENUE_IR_ROUTE_RE = re.compile(r"^/api/venue-ir/([a-z0-9_]+)\.wav$")
SLUG_FORBIDDEN_RE = re.compile(r"(\.\.|/|\\|\x00)")
SLUG_CLEAN_RE = re.compile(r"[^a-z0-9-]+")
FILENAME_CLEAN_RE = re.compile(r"[^A-Za-z0-9._-]+")

MAX_JSON_BODY_BYTES = 2 * 1024 * 1024
MAX_RENDER_DURATION_S = 300.0
IR_SAMPLE_RATE = 48_000

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
_SAVE_LOCK = threading.Lock()
_IR_CACHE_LOCK = threading.Lock()
_VENUE_IR_WAV_CACHE: dict[tuple[str, int], bytes] = {}


def _import_sibling(module_name: str) -> Any:
    if _SCRIPTS_DIR not in sys.path:
        sys.path.insert(0, _SCRIPTS_DIR)
    return importlib.import_module(module_name)


def _encode_venue_ir_wav(venue_id: str, sr: int = IR_SAMPLE_RATE) -> bytes:
    """Generate (and cache) peak-normalized 16-bit stereo 48 kHz WAV bytes for a venue IR."""
    cache_key = (venue_id, int(sr))
    with _IR_CACHE_LOCK:
        cached = _VENUE_IR_WAV_CACHE.get(cache_key)
    if cached is not None:
        return cached

    import numpy as np

    ir_vault = _import_sibling("ir_vault")
    ir = ir_vault.generate_venue_ir(venue_id, int(sr))
    arr = np.asarray(ir, dtype=np.float64)
    if arr.ndim == 1:
        arr = np.column_stack([arr, arr])
    peak = float(np.max(np.abs(arr))) if arr.size else 0.0
    if peak > 1e-12:
        arr = arr * (0.95 / peak)
    pcm = np.clip(np.round(arr * 32767.0), -32768, 32767).astype("<i2")

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(int(sr))
        wf.writeframes(pcm.tobytes())
    raw = buf.getvalue()

    with _IR_CACHE_LOCK:
        _VENUE_IR_WAV_CACHE[cache_key] = raw
    return raw


def _get_presets_payload() -> dict[str, Any]:
    ir_vault = _import_sibling("ir_vault")
    render_comp = _import_sibling("render_composition")
    return {
        "venues": list(ir_vault.VENUES.values()),
        "distances": list(ir_vault.DISTANCES.values()),
        "aesthetics": list(render_comp.AESTHETICS.values()),
    }


def _sanitize_slug(raw_slug: Any, comps_dir: Path) -> tuple[str | None, str | None]:
    """Validate/normalize composition slug. Rejects path traversal tokens strictly."""
    if raw_slug is not None and str(raw_slug).strip():
        s = str(raw_slug).strip()
        if SLUG_FORBIDDEN_RE.search(s):
            return None, "Invalid slug: path traversal characters ('..', '/', '\\') are forbidden"
        cleaned = SLUG_CLEAN_RE.sub("-", s.lower()).strip("-")[:72]
        if cleaned:
            return cleaned, None

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = f"custom-mix-{stamp}"
    candidate = base
    suffix = 2
    while (comps_dir / f"{candidate}.json").exists():
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate, None


def _sanitize_tracks(
    raw_tracks: Any,
    keep_mix_flags: bool = False,
) -> tuple[list[dict[str, Any]] | None, str | None]:
    if not isinstance(raw_tracks, list) or len(raw_tracks) == 0:
        return None, "tracks must be a non-empty list"
    norm: list[dict[str, Any]] = []
    for idx, tr in enumerate(raw_tracks):
        if not isinstance(tr, dict):
            return None, f"tracks[{idx}] must be an object"
        src = str(tr.get("source_item") or "").strip()
        if not src or SLUG_FORBIDDEN_RE.search(src.replace("/", "", 1)):
            return None, f"tracks[{idx}] has invalid source_item"
        if ".." in src or src.startswith(("/", "\\")):
            return None, f"tracks[{idx}] source_item contains forbidden path segment"
        stem_val = tr.get("stem")
        stem = str(stem_val).strip() if stem_val is not None else ""
        if stem and (".." in stem or "/" in stem or "\\" in stem):
            return None, f"tracks[{idx}] stem contains forbidden path segment"
        try:
            offset_s = float(tr.get("offset_s", 0.0) or 0.0)
            gain_db = float(tr.get("gain_db", 0.0) or 0.0)
        except (TypeError, ValueError):
            return None, f"tracks[{idx}] offset_s / gain_db must be numeric"
        entry: dict[str, Any] = {
            "source_item": src,
            "stem": stem or None,
            "offset_s": round(max(0.0, offset_s), 3),
            "gain_db": round(max(-60.0, min(24.0, gain_db)), 2),
            "loop": bool(tr.get("loop", False)),
        }
        if keep_mix_flags:
            if tr.get("muted"):
                entry["muted"] = True
            if tr.get("solo"):
                entry["solo"] = True
        norm.append(entry)
    return norm, None


def _sanitize_mastering(raw_mastering: Any) -> tuple[dict[str, Any] | None, str | None]:
    if raw_mastering is None:
        return {
            "venue_ir": "none",
            "reverb_mix": 0.0,
            "distance": "close",
            "aesthetic": "neutral",
            "target_lufs": -14.0,
        }, None
    if not isinstance(raw_mastering, dict):
        return None, "mastering must be an object"

    ir_vault = _import_sibling("ir_vault")
    render_comp = _import_sibling("render_composition")

    venue_ir = str(raw_mastering.get("venue_ir") or "none").strip()
    if venue_ir not in ("none", "dry") and venue_ir not in ir_vault.VENUES:
        return None, f"Unknown venue_ir: {venue_ir}"

    distance = str(raw_mastering.get("distance") or "close").strip()
    if distance not in ("none",) and distance not in ir_vault.DISTANCES:
        return None, f"Unknown distance: {distance}"

    aesthetic = str(raw_mastering.get("aesthetic") or "neutral").strip().lower()
    if aesthetic not in render_comp.AESTHETICS:
        return None, f"Unknown aesthetic: {aesthetic}"

    try:
        reverb_mix = float(raw_mastering.get("reverb_mix", 0.0) or 0.0)
        target_lufs = float(raw_mastering.get("target_lufs", -14.0))
    except (TypeError, ValueError):
        return None, "mastering reverb_mix and target_lufs must be numeric"

    return {
        "venue_ir": venue_ir,
        "reverb_mix": round(max(0.0, min(1.0, reverb_mix)), 3),
        "distance": distance,
        "aesthetic": aesthetic,
        "target_lufs": round(max(-36.0, min(-6.0, target_lufs)), 2),
    }, None


def _sanitize_download_name(raw_name: Any, ext: str) -> str:
    stem = "custom-mix"
    if raw_name is not None and str(raw_name).strip():
        base = Path(str(raw_name).strip()).name
        base = base.replace("..", "")
        cleaned = FILENAME_CLEAN_RE.sub("-", base).strip(".-")[:64]
        if cleaned:
            stem = cleaned
    suffix = f".{ext}"
    if stem.lower().endswith(suffix):
        return stem
    stem = re.sub(r"\.(mp3|wav)$", "", stem, flags=re.IGNORECASE).strip(".-") or "custom-mix"
    return f"{stem}{suffix}"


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
        def _send_json(self, status: HTTPStatus | int, payload: Any, send_body: bool = True) -> None:
            raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if send_body:
                try:
                    self.wfile.write(raw)
                except BrokenPipeError:
                    pass

        def _send_bytes(
            self,
            status: HTTPStatus | int,
            data: bytes,
            content_type: str,
            extra_headers: dict[str, str] | None = None,
            send_body: bool = True,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            if send_body and data:
                try:
                    self.wfile.write(data)
                except BrokenPipeError:
                    pass

        def _read_json_body(self) -> tuple[dict[str, Any] | None, str | None]:
            raw_len = self.headers.get("Content-Length")
            try:
                length = int(raw_len) if raw_len is not None else 0
            except ValueError:
                return None, "Invalid Content-Length header"
            if length <= 0:
                return None, "Empty request body"
            if length > MAX_JSON_BODY_BYTES:
                return None, f"Request body exceeds limit ({MAX_JSON_BODY_BYTES} bytes)"
            body = self.rfile.read(length)
            try:
                parsed = json.loads(body.decode("utf-8"))
            except Exception as exc:
                return None, f"Invalid JSON payload: {exc}"
            if not isinstance(parsed, dict):
                return None, "JSON body must be an object"
            return parsed, None

        def _handle_api_get(self, path_only: str, send_body: bool) -> bool:
            if path_only == "/api/presets":
                try:
                    payload = _get_presets_payload()
                except Exception as exc:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)}, send_body)
                    return True
                self._send_json(HTTPStatus.OK, payload, send_body)
                return True

            m = VENUE_IR_ROUTE_RE.match(path_only)
            if m:
                venue_id = m.group(1)
                try:
                    ir_vault = _import_sibling("ir_vault")
                    if venue_id not in ir_vault.VENUES:
                        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": f"Unknown venue: {venue_id}"}, send_body)
                        return True
                    wav_bytes = _encode_venue_ir_wav(venue_id, sr=IR_SAMPLE_RATE)
                except Exception as exc:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)}, send_body)
                    return True
                self._send_bytes(
                    HTTPStatus.OK,
                    wav_bytes,
                    "audio/wav",
                    extra_headers={"Cache-Control": "public, max-age=3600"},
                    send_body=send_body,
                )
                return True

            if path_only.startswith("/api/"):
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Unknown API endpoint"}, send_body)
                return True
            return False

        def _handle_save_composition(self) -> None:
            payload, err = self._read_json_body()
            if err or payload is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": err or "Bad Request"})
                return

            tracks, terr = _sanitize_tracks(payload.get("tracks"))
            if terr or tracks is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": terr or "Invalid tracks"})
                return

            try:
                mastering, merr = _sanitize_mastering(payload.get("mastering"))
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})
                return
            if merr or mastering is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": merr or "Invalid mastering"})
                return

            try:
                duration_s = float(payload.get("duration_s", 20.0) or 20.0)
            except (TypeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "duration_s must be numeric"})
                return
            if duration_s <= 0.0 or duration_s > MAX_RENDER_DURATION_S:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"ok": False, "error": f"duration_s must be in (0, {MAX_RENDER_DURATION_S}]"},
                )
                return

            comps_dir = (assets_dir / "compositions").resolve()
            comps_dir.mkdir(parents=True, exist_ok=True)
            slug, serr = _sanitize_slug(payload.get("slug"), comps_dir)
            if serr or not slug:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": serr or "Invalid slug"})
                return

            target_path = (comps_dir / f"{slug}.json").resolve()
            if target_path.parent != comps_dir:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Forbidden composition path"})
                return

            title = str(payload.get("title") or "").strip() or slug
            description = str(payload.get("description") or "").strip() or f"自定义组合配方（{len(tracks)} 轨）"
            comp_id = f"comp/{slug}"
            comp_doc = {
                "schema": "audiolib.composition/1.0",
                "id": comp_id,
                "title": title,
                "description": description,
                "duration_s": round(duration_s, 3),
                "tracks": tracks,
                "mastering": mastering,
            }

            build_registry = _import_sibling("build_registry")
            with _SAVE_LOCK:
                prev_bytes = target_path.read_bytes() if target_path.exists() else None
                try:
                    target_path.write_text(
                        json.dumps(comp_doc, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8",
                    )
                    _reg, reg_errors = build_registry.scan_and_build(assets_dir, sync=True)
                    if reg_errors:
                        if prev_bytes is not None:
                            target_path.write_bytes(prev_bytes)
                        else:
                            target_path.unlink(missing_ok=True)
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": "; ".join(reg_errors)},
                        )
                        return
                except Exception as exc:
                    if prev_bytes is not None:
                        target_path.write_bytes(prev_bytes)
                    else:
                        target_path.unlink(missing_ok=True)
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})
                    return

            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "id": comp_id,
                    "file": f"compositions/{slug}.json",
                    "title": title,
                },
            )

        def _handle_render_composition(self) -> None:
            payload, err = self._read_json_body()
            if err or payload is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": err or "Bad Request"})
                return

            fmt = str(payload.get("format") or "mp3").strip().lower()
            if fmt not in ("mp3", "wav"):
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "format must be 'mp3' or 'wav'"})
                return

            raw_comp = payload.get("composition")
            if raw_comp is None and "tracks" in payload:
                raw_comp = payload
            if not isinstance(raw_comp, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Missing composition object"})
                return

            tracks, terr = _sanitize_tracks(raw_comp.get("tracks"), keep_mix_flags=True)
            if terr or tracks is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": terr or "Invalid tracks"})
                return

            try:
                mastering, merr = _sanitize_mastering(raw_comp.get("mastering"))
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})
                return
            if merr or mastering is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": merr or "Invalid mastering"})
                return

            dur_raw = raw_comp.get("duration_s")
            duration_s: float | None = None
            if dur_raw is not None:
                try:
                    duration_s = float(dur_raw)
                except (TypeError, ValueError):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "duration_s must be numeric"})
                    return
                if duration_s <= 0.0 or duration_s > MAX_RENDER_DURATION_S:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"ok": False, "error": f"duration_s must be in (0, {MAX_RENDER_DURATION_S}]"},
                    )
                    return

            comp_clean: dict[str, Any] = {
                "schema": "audiolib.composition/1.0",
                "id": str(raw_comp.get("id") or "comp/live-render"),
                "title": str(raw_comp.get("title") or "Live Render"),
                "tracks": tracks,
                "mastering": mastering,
            }
            if duration_s is not None:
                comp_clean["duration_s"] = duration_s

            dl_name = _sanitize_download_name(payload.get("filename") or raw_comp.get("title"), fmt)
            ctype = "audio/mpeg" if fmt == "mp3" else "audio/wav"

            try:
                render_comp = _import_sibling("render_composition")
                with tempfile.TemporaryDirectory(prefix="audiolib_render_") as tmpdir:
                    out_path = Path(tmpdir) / f"render.{fmt}"
                    meta = render_comp.render_composition_dict(
                        comp=comp_clean,
                        assets_dir=assets_dir,
                        out_wav=out_path if fmt == "wav" else None,
                        out_mp3=out_path if fmt == "mp3" else None,
                        sr=IR_SAMPLE_RATE,
                    )
                    audio_bytes = out_path.read_bytes()
            except FileNotFoundError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": str(exc)})
                return
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})
                return

            self._send_bytes(
                HTTPStatus.OK,
                audio_bytes,
                ctype,
                extra_headers={
                    "Content-Disposition": f'attachment; filename="{dl_name}"',
                    "Cache-Control": "no-store",
                    "X-Audio-LUFS": str(meta.get("lufs", "")),
                    "X-Audio-TruePeak-dB": str(meta.get("true_peak_db", "")),
                    "X-Audio-Clipped": str(meta.get("clipped_samples", 0)),
                },
                send_body=True,
            )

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
            path_only = unquote(urlsplit(self.path).path)
            if self._handle_api_get(path_only, send_body=True):
                return
            self._send_file(send_body=True)

        def do_HEAD(self) -> None:
            path_only = unquote(urlsplit(self.path).path)
            if self._handle_api_get(path_only, send_body=False):
                return
            self._send_file(send_body=False)

        def do_POST(self) -> None:
            path_only = unquote(urlsplit(self.path).path)
            if path_only == "/api/save-composition":
                self._handle_save_composition()
                return
            if path_only == "/api/render-composition":
                self._handle_render_composition()
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Unknown POST endpoint"})

        def log_message(self, fmt: str, *args) -> None:
            if os.environ.get("AUDIO_LIB_VERBOSE"):
                super().log_message(fmt, *args)

    return AudioAtlasHandler


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve X Dark Audio Atlas locally with HTTP Range and Mastering APIs")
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
