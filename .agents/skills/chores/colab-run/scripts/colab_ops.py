#!/usr/bin/env python3
"""General-purpose Google Colab GPU ops CLI (colab --auth adc + gdrive zero-local-footprint sync)."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

COLAB_BIN = os.environ.get("COLAB_BIN", str(Path.home() / ".local/bin/colab"))
COLAB_PY = os.environ.get(
    "COLAB_CLI_PYTHON",
    str(Path.home() / ".local/share/uv/tools/google-colab-cli/bin/python"),
)
GDRIVE_BIN = os.environ.get("GDRIVE_BIN", "gdrive")

_ADOPT_SNIPPET = r'''
import json, sys
from colab_cli.auth import AuthProvider
from colab_cli.common import state
from colab_cli.state import SessionState

session_name, match_sub = sys.argv[1], sys.argv[2].lower()
state.auth_provider = AuthProvider.ADC
assignments = state.client.list_assignments()
picked = None
for a in assignments:
    acc = str(getattr(a, "accelerator", "")).upper()
    ep = str(getattr(a, "endpoint", ""))
    if not match_sub or match_sub in ep.lower() or match_sub in acc.lower():
        picked = a
        break
if picked is None:
    print(f"No active Colab assignment matching '{match_sub}'", file=sys.stderr)
    sys.exit(2)
acc_name = str(picked.accelerator).split(".")[-1].upper()
var_name = str(picked.variant).split(".")[-1].upper()
shp_name = str(picked.machine_shape).split(".")[-1].upper()
s = SessionState(
    name=session_name,
    token=picked.runtime_proxy_info.token,
    url=picked.runtime_proxy_info.url,
    endpoint=picked.endpoint,
    token_expires_at=picked.runtime_proxy_info.expires_at(),
    variant="GPU" if "GPU" in var_name else ("TPU" if "TPU" in var_name else "DEFAULT"),
    accelerator=acc_name,
    machine_shape="HIGH_RAM" if "HIGH" in shp_name else "STANDARD",
)
state.store.add(s)
print(json.dumps({"session": session_name, "endpoint": picked.endpoint, "accelerator": acc_name}, ensure_ascii=False))
'''

_STATUS_SNIPPET = r'''
import json, os, subprocess, sys
from pathlib import Path

pids_path = Path(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1] else None
info = {"gpu": "", "tasks": {}}
try:
    info["gpu"] = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu", "--format=csv,noheader"],
        text=True,
    ).strip()
except Exception as e:
    info["gpu"] = f"unavailable ({e})"
if pids_path and pids_path.exists():
    data = json.loads(pids_path.read_text(encoding="utf-8"))
    for name, pid in data.get("tasks", {}).items():
        info["tasks"][name] = {"pid": pid, "alive": os.path.exists(f"/proc/{pid}")}
print("COLAB_STATUS_JSON:" + json.dumps(info, ensure_ascii=False))
'''


def _load_state(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _save_state(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def gdrive_upsert(local_path: Path, folder_id: str, remote_key: str, state: dict, state_file: Path) -> str:
    """Upload file to Drive on first sync or update in-place on subsequent syncs."""
    existing = state.get(remote_key)
    fid = existing["id"] if isinstance(existing, dict) else (existing if isinstance(existing, str) else "")
    if fid:
        subprocess.run([GDRIVE_BIN, "mutate", "update", fid, str(local_path)], check=True)
        return fid
    res = subprocess.run(
        [GDRIVE_BIN, "mutate", "upload", str(local_path), "--parent", folder_id],
        capture_output=True,
        text=True,
        check=True,
    )
    m = re.search(r"\(ID:\s*([^)]+)\)", res.stdout)
    if not m:
        raise RuntimeError(f"Unable to parse Drive file ID from: {res.stdout!r}")
    fid = m.group(1).strip()
    state[remote_key] = {"id": fid, "remote_path": remote_key}
    _save_state(state_file, state)
    return fid


def cmd_adopt(args: argparse.Namespace) -> int:
    subprocess.run([COLAB_PY, "-c", _ADOPT_SNIPPET, args.session, args.match], check=True)
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    code = f"import sys\nsys.argv = ['status', {args.pids_json!r}]\n" + _STATUS_SNIPPET
    proc = subprocess.run(
        [COLAB_BIN, "--auth", "adc", "exec", "-s", args.session],
        input=code,
        capture_output=True,
        text=True,
        check=True,
    )
    for line in proc.stdout.splitlines():
        if line.startswith("COLAB_STATUS_JSON:"):
            info = json.loads(line[len("COLAB_STATUS_JSON:"):])
            print(f"GPU: {info['gpu']}")
            for k, v in info["tasks"].items():
                print(f"  {k}: pid={v['pid']} alive={v['alive']}")
            return 0
    print(proc.stdout.strip())
    return 0


def cmd_sync_drive(args: argparse.Namespace) -> int:
    state_file = Path(args.state_file)
    state = _load_state(state_file)
    stage = Path(tempfile.mkdtemp(prefix="colab_drive_sync_"))
    synced = 0
    try:
        for rpath in args.remote_paths:
            safe_name = rpath.strip("/").replace("/", "__")
            tmp_file = stage / safe_name
            r = subprocess.run(
                [COLAB_BIN, "--auth", "adc", "download", "-s", args.session, rpath, str(tmp_file)],
                capture_output=True,
                text=True,
            )
            if r.returncode != 0 or not tmp_file.exists():
                print(f"[SKIP] {rpath}: download failed ({r.stderr.strip() or r.stdout.strip()})", file=sys.stderr)
                continue
            try:
                sz_mb = tmp_file.stat().st_size / (1024 * 1024)
                fid = gdrive_upsert(tmp_file, args.drive_folder_id, rpath, state, state_file)
                print(f"[SYNCED] {rpath} ({sz_mb:.2f} MB) -> Drive ID {fid}")
                synced += 1
            finally:
                tmp_file.unlink(missing_ok=True)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    print(f"Done: {synced}/{len(args.remote_paths)} synced (local temp wiped).")
    return 0


def cmd_restore_drive(args: argparse.Namespace) -> int:
    state = _load_state(Path(args.state_file))
    if not state:
        print("Empty state file; nothing to restore.", file=sys.stderr)
        return 1
    stage = Path(tempfile.mkdtemp(prefix="colab_drive_restore_"))
    restored = 0
    try:
        parents = sorted({str(Path(v["remote_path"]).parent) for v in state.values() if isinstance(v, dict) and v.get("remote_path")})
        if parents:
            mk_code = "from pathlib import Path\n" + "\n".join(f"Path({p!r}).mkdir(parents=True, exist_ok=True)" for p in parents)
            subprocess.run([COLAB_BIN, "--auth", "adc", "exec", "-s", args.session], input=mk_code, text=True, check=True)
        for key, meta in state.items():
            fid = meta["id"] if isinstance(meta, dict) else meta
            rpath = meta["remote_path"] if isinstance(meta, dict) else key
            tmp_file = stage / rpath.strip("/").replace("/", "__")
            try:
                subprocess.run([GDRIVE_BIN, "readonly", "download", fid, "--output", str(tmp_file)], check=True)
                subprocess.run([COLAB_BIN, "--auth", "adc", "upload", "-s", args.session, str(tmp_file), rpath], check=True)
                print(f"[RESTORED] Drive ID {fid} -> {rpath}")
                restored += 1
            finally:
                tmp_file.unlink(missing_ok=True)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    print(f"Done: {restored} files restored (local temp wiped).")
    return 0


def cmd_stop(args: argparse.Namespace) -> int:
    subprocess.run([COLAB_BIN, "--auth", "adc", "stop", "-s", args.session], check=True)
    subprocess.run([COLAB_BIN, "--auth", "adc", "usage"], check=False)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Colab GPU ops & zero-local-footprint Drive checkpoint sync")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_ad = sub.add_parser("adopt", help="Adopt an untracked [?] Colab assignment into sessions.json")
    p_ad.add_argument("--session", "-s", required=True)
    p_ad.add_argument("--match", default="g4", help="Substring to match endpoint/accelerator (e.g. g4, a100)")
    p_ad.set_defaults(func=cmd_adopt)

    p_st = sub.add_parser("status", help="Inspect remote GPU telemetry and optional pids.json")
    p_st.add_argument("--session", "-s", required=True)
    p_st.add_argument("--pids-json", default="")
    p_st.set_defaults(func=cmd_status)

    p_sy = sub.add_parser("sync-drive", help="Stream remote checkpoints to Drive via /tmp (0 local footprint)")
    p_sy.add_argument("--session", "-s", required=True)
    p_sy.add_argument("--drive-folder-id", required=True)
    p_sy.add_argument("--state-file", required=True)
    p_sy.add_argument("--remote-paths", nargs="+", required=True)
    p_sy.set_defaults(func=cmd_sync_drive)

    p_rs = sub.add_parser("restore-drive", help="Restore checkpoints from Drive to a fresh Colab VM")
    p_rs.add_argument("--session", "-s", required=True)
    p_rs.add_argument("--state-file", required=True)
    p_rs.set_defaults(func=cmd_restore_drive)

    p_sp = sub.add_parser("stop", help="Stop Colab session and verify usage rate")
    p_sp.add_argument("--session", "-s", required=True)
    p_sp.set_defaults(func=cmd_stop)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
