#!/usr/bin/env python3
"""
viz3d.py — chores/3d-viz 统一黑盒 CLI 入口
四层命令调度:
  L1 Blender (须用户授权 --user-confirmed): env | run | split-glb
  L2 原子资产管线:                           sync
  L3 Web 3D 图鉴与风格校验:                  scaffold-gallery | lint
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPTS_DIR.parent
FRONTEND_STYLE_CLI = SKILL_ROOT.parent / "frontend-style" / "scripts" / "frontend_style.py"

USAGE = """用法: python3 viz3d.py <subcommand> [args...]

子命令:
  env               [L1 Blender, 须 --user-confirmed] 检查本机 Blender 环境与配置
  run               [L1 Blender, 须 --user-confirmed] 运行 Blender 后台脚本并落盘日志
  split-glb         [L1 Blender, 须 --user-confirmed] 按 JSON 规格无损拆包 GLB 生成原子资产
  sync              [L2 资产管线] 校验 manifest.json v2 <-> GLB 节点契约 <-> 脚本/渲染图
  scaffold-gallery  [L3 Web 图鉴] 在目标目录一键生成 X Dark 独立 Web 3D 资产图鉴
  lint              [L3 风格护栏] 调用 frontend-style lint 校验目标 styles/ 目录零硬编码
"""


def run_py(script: Path, rest: list[str]) -> int:
    proc = subprocess.run([sys.executable, str(script), *rest])
    return proc.returncode


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(USAGE)
        return 0

    cmd, rest = args[0], args[1:]
    if cmd == "env":
        return run_py(SCRIPTS_DIR / "blender" / "operations" / "inspect_env.py", rest)
    if cmd == "run":
        return run_py(SCRIPTS_DIR / "blender" / "development" / "run.py", rest)
    if cmd == "sync":
        return run_py(SCRIPTS_DIR / "pipeline" / "manifest_sync.py", rest)
    if cmd == "scaffold-gallery":
        return run_py(SCRIPTS_DIR / "web" / "scaffold_gallery.py", rest)
    if cmd == "lint":
        return run_py(FRONTEND_STYLE_CLI, ["lint", *rest])
    if cmd == "split-glb":
        if "--user-confirmed" not in rest:
            sys.stderr.write("split-glb 调用 Blender 执行拆包，须先询问用户并传入 --user-confirmed。\n")
            return 2
        rest = [a for a in rest if a != "--user-confirmed"]
        blender_bin = "blender"
        if "--blender" in rest:
            i = rest.index("--blender")
            blender_bin = rest[i + 1]
            rest = rest[:i] + rest[i + 2:]
        split_script = SCRIPTS_DIR / "pipeline" / "split_atomic_glbs.py"
        proc = subprocess.run([blender_bin, "--background", "--python", str(split_script), "--", *rest])
        return proc.returncode

    sys.stderr.write(f"未知子命令: {cmd}\n\n{USAGE}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
