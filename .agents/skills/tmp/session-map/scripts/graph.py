#!/usr/bin/env python3
"""PromptGraph Rust GUI launcher & incremental release builder for session-map."""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent / "app"
BIN_NAME = "prompt-graph.exe" if sys.platform == "win32" else "prompt-graph"
BIN_PATH = APP_DIR / "target" / "release" / BIN_NAME


def newest_source_mtime(app_dir: Path = APP_DIR) -> float:
    candidates = [app_dir / "Cargo.toml", app_dir / "Cargo.lock"]
    src_dir = app_dir / "src"
    if src_dir.is_dir():
        candidates.extend(src_dir.rglob("*.rs"))
    for crate in (app_dir / "vendor").glob("*/Cargo.toml"):
        candidates.extend((crate, crate.parent / "build.rs"))
        candidates.extend((crate.parent / "src").rglob("*.rs"))
    mtimes = [p.stat().st_mtime for p in candidates if p.is_file()]
    return max(mtimes, default=0.0)


def needs_build(app_dir: Path = APP_DIR, bin_path: Path | None = None) -> bool:
    target_bin = bin_path or (app_dir / "target" / "release" / BIN_NAME)
    if not target_bin.is_file():
        return True
    return target_bin.stat().st_mtime < newest_source_mtime(app_dir)


def ensure_binary(app_dir: Path = APP_DIR, rebuild: bool = False) -> Path:
    target_bin = app_dir / "target" / "release" / BIN_NAME
    if rebuild or needs_build(app_dir, target_bin):
        cargo = shutil.which("cargo")
        if not cargo:
            raise RuntimeError("未找到 cargo，请先安装 Rust 工具链后重试")
        print(f"[prompt-graph] building release binary in {app_dir} ...", file=sys.stderr)
        subprocess.run([cargo, "build", "--release"], cwd=str(app_dir), check=True)
    return target_bin


def run_gui(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="sync.py gui",
        description="按需增量编译并启动 PromptGraph 会话图谱桌面应用",
    )
    parser.add_argument("sid", nargs="?", help="可选：启动时直接定位的会话 ID 或前缀")
    parser.add_argument("--rebuild", action="store_true", help="强制重新执行 cargo build --release")
    parser.add_argument("--build-only", action="store_true", help="仅编译并打印二进制路径，不启动窗口")
    parser.add_argument("--foreground", action="store_true", help="前台阻塞运行（默认后台启动）")
    args = parser.parse_args(argv)

    try:
        binary = ensure_binary(APP_DIR, rebuild=args.rebuild)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    if args.build_only:
        print(binary)
        return 0

    cmd = [str(binary)]
    if args.sid:
        cmd.extend(["--session", args.sid])

    if args.foreground:
        return subprocess.call(cmd)

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    print(f"PromptGraph started (pid={proc.pid}): {' '.join(cmd)}")
    return 0


if __name__ == "__main__":
    sys.exit(run_gui(sys.argv[1:]))
