#!/usr/bin/env python3
"""
viz3d.py — chores/3d-viz 二级路由薄转发 CLI
转发至三个独立子技能:
  blender/        (须 --user-confirmed): env | run
  asset-pipeline/                      : sync | registry | anims | split-glb (须 --user-confirmed)
  web-gallery/                         : scaffold-gallery | lint
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

VIZ_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_STYLE_CLI = VIZ_ROOT.parent / "frontend-style" / "scripts" / "frontend_style.py"

USAGE = """用法: python3 viz3d.py <subcommand> [args...]

子命令:
  env               [blender/, 须 --user-confirmed] 检查本机 Blender 环境与配置
  run               [blender/, 须 --user-confirmed] 运行 Blender 后台脚本并落盘日志
  split-glb         [asset-pipeline/, 须 --user-confirmed] 按 JSON 规格无损拆包 GLB
  sync              [asset-pipeline/] 校验 manifest.json v2 <-> GLB 契约 <-> 脚本/预览
  registry          [asset-pipeline/] 初始化或聚合 items/*/*/asset.json -> 只读 registry.json v3
  sources           [asset-pipeline/] 按资产或模块查询生成源码、核对配方及产物
  anims             [asset-pipeline/] 扫描 animations/*/clips/*.anim.json -> 只读 animations/registry.json
  scaffold-gallery  [web-gallery/] 一键生成 X Dark 独立 Web 3D 资产图鉴与 @viz3d/kit-* 宿主
  lint              [web-gallery/] 调用 frontend-style lint 校验目标 styles/ 目录
"""


def run_py(script: Path, rest: list[str]) -> int:
    return subprocess.run([sys.executable, str(script), *rest]).returncode


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(USAGE)
        return 0

    cmd, rest = args[0], args[1:]
    if cmd == "env":
        return run_py(VIZ_ROOT / "blender" / "scripts" / "operations" / "inspect_env.py", rest)
    if cmd == "run":
        return run_py(VIZ_ROOT / "blender" / "scripts" / "development" / "run.py", rest)
    if cmd == "sync":
        return run_py(VIZ_ROOT / "asset-pipeline" / "scripts" / "manifest_sync.py", rest)
    if cmd == "registry":
        return run_py(VIZ_ROOT / "asset-pipeline" / "scripts" / "build_registry.py", rest)
    if cmd == "sources":
        return run_py(VIZ_ROOT / "asset-pipeline" / "scripts" / "source_recipes.py", rest)
    if cmd == "anims":
        return run_py(VIZ_ROOT / "asset-pipeline" / "scripts" / "build_anim_registry.py", rest)
    if cmd == "scaffold-gallery":
        return run_py(VIZ_ROOT / "web-gallery" / "scripts" / "scaffold_gallery.py", rest)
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
        split_script = VIZ_ROOT / "asset-pipeline" / "scripts" / "split_atomic_glbs.py"
        return subprocess.run([blender_bin, "--background", "--python", str(split_script), "--", *rest]).returncode

    sys.stderr.write(f"未知子命令: {cmd}\n\n{USAGE}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
