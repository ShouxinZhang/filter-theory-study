#!/usr/bin/env python3
"""
scaffold_gallery.py — 在任意目标 Web 目录一键生成 X Dark (frontend-style) 独立 3D 资产图鉴工作台
正交复用 chores/frontend-style 的 L1 主题令牌、L3 components.css 与 ChatGPT Minimal 图标运行时 fs-icon.js，
零硬编码字面量，开箱通过 frontend_style.py lint --check-js。
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_STYLE_ROOT = SKILL_ROOT.parents[1] / "frontend-style"
TPL_GAL = SKILL_ROOT / "assets" / "templates" / "gallery-x-dark"
TPL_KITS = SKILL_ROOT / "assets" / "templates" / "kits"
TPL_CORE = SKILL_ROOT / "assets" / "templates" / "core"
TPL_MANIFEST = SKILL_ROOT.parent / "asset-pipeline" / "assets" / "templates" / "manifest.schema.json"

GALLERY_SEMANTIC_TOKENS = """
/* 3d-viz 语义补充令牌（仅允许存在于 tokens.css，保证其余 CSS 零字面量） */
:root {
  --fs-bg-panel: rgba(0, 0, 0, 0.84);
  --fs-bg-panel-solid: rgba(0, 0, 0, 0.88);
  --fs-bg-glass: rgba(0, 0, 0, 0.72);
  --fs-bg-dock: rgba(0, 0, 0, 0.78);
  --fs-scrollbar-thumb: rgba(231, 233, 234, 0.18);
  --fs-accent-bg: rgba(29, 155, 240, 0.14);
  --fs-accent-soft: rgba(29, 155, 240, 0.14);
  --fs-accent-ring: rgba(29, 155, 240, 0.45);
  --fs-success-bg: rgba(0, 186, 124, 0.14);
  --fs-success-ring: rgba(0, 186, 124, 0.48);
  --fs-warn-bg: rgba(255, 212, 0, 0.14);
  --fs-rig-bone: #38bdf8;
  --fs-rig-bone-bg: rgba(56, 189, 248, 0.14);
  --fs-rig-bone-ring: rgba(56, 189, 248, 0.45);
  --fs-rig-mech: #f472b6;
  --fs-rig-mech-bg: rgba(244, 114, 182, 0.14);
  --fs-rig-mech-ring: rgba(244, 114, 182, 0.45);
  --fs-rig-socket: #22c55e;
  --fs-rig-socket-bg: rgba(34, 197, 94, 0.14);
  --fs-rig-socket-ring: rgba(34, 197, 94, 0.45);
  --fs-r-xs: 4px;
  --fs-r-dock: 20px;
  --fs-z-canvas: 2;
  --fs-z-toolbar: 12;
  --fs-z-hud: 15;
  --fs-z-panel: 15;
  --fs-z-toast: 50;
}
"""


def scaffold(
    target_dir: Path,
    theme: str = "x-dark",
    title: str = "3D 资产图鉴与模型检视器",
    home_url: str = "./",
    home_label: str = "返回主场景",
    with_core: bool = False,
    overwrite: bool = False,
) -> Path:
    target_dir = target_dir.expanduser().resolve()
    tokens_src = FRONTEND_STYLE_ROOT / "assets" / "themes" / theme / "tokens.css"
    components_src = FRONTEND_STYLE_ROOT / "assets" / "core" / "components.css"
    icons_js_src = FRONTEND_STYLE_ROOT / "assets" / "icons" / "fs-icon.js"
    if not tokens_src.is_file():
        raise FileNotFoundError(f"frontend-style theme '{theme}' not found: {tokens_src}")
    if not components_src.is_file():
        raise FileNotFoundError(f"frontend-style components.css not found: {components_src}")
    if not icons_js_src.is_file():
        raise FileNotFoundError(f"frontend-style fs-icon.js not found: {icons_js_src}")

    styles_dir = target_dir / "styles"
    icons_dir = target_dir / "icons"
    gal_src_dir = target_dir / "src" / "gallery"
    assets_dir = target_dir / "assets"
    styles_dir.mkdir(parents=True, exist_ok=True)
    icons_dir.mkdir(parents=True, exist_ok=True)
    gal_src_dir.mkdir(parents=True, exist_ok=True)
    assets_dir.mkdir(parents=True, exist_ok=True)

    def write_checked(dst: Path, content: str):
        if dst.exists() and not overwrite:
            return
        dst.write_text(content, encoding="utf-8")

    # 1. Single-source L1 tokens.css, L3 components.css, and ChatGPT Minimal fs-icon.js from sibling frontend-style
    tokens_body = tokens_src.read_text(encoding="utf-8").rstrip() + "\n" + GALLERY_SEMANTIC_TOKENS
    write_checked(styles_dir / "tokens.css", tokens_body)
    write_checked(styles_dir / "components.css", components_src.read_text(encoding="utf-8"))
    write_checked(icons_dir / "fs-icon.js", icons_js_src.read_text(encoding="utf-8"))

    # 2. L3 gallery.css + gallery.html
    write_checked(styles_dir / "gallery.css", (TPL_GAL / "gallery.css").read_text(encoding="utf-8"))
    html = (TPL_GAL / "gallery.html").read_text(encoding="utf-8")
    html = (
        html.replace("__TITLE__", title)
        .replace("__HOME_URL__", home_url)
        .replace("__HOME_LABEL__", home_label)
    )
    write_checked(target_dir / "gallery.html", html)

    # 2b. Optional Playtest Sandbox page + styles + ES modules
    if (TPL_GAL / "playtest.html").is_file():
        write_checked(styles_dir / "playtest.css", (TPL_GAL / "playtest.css").read_text(encoding="utf-8"))
        write_checked(target_dir / "playtest.html", (TPL_GAL / "playtest.html").read_text(encoding="utf-8"))
        pt_dst = target_dir / "src" / "playtest"
        pt_dst.mkdir(parents=True, exist_ok=True)
        for js_file in sorted((TPL_GAL / "src" / "playtest").rglob("*.js")):
            rel_js = js_file.relative_to(TPL_GAL / "src" / "playtest")
            (pt_dst / rel_js).parent.mkdir(parents=True, exist_ok=True)
            write_checked(pt_dst / rel_js, js_file.read_text(encoding="utf-8"))

    # 3. Gallery ES Modules
    for js_file in sorted((TPL_GAL / "src" / "gallery").glob("*.js")):
        write_checked(gal_src_dir / js_file.name, js_file.read_text(encoding="utf-8"))

    # 3b. Native ESM @viz3d/kit-* behavior packages + importmap.json
    if TPL_KITS.is_dir():
        kits_dst = target_dir / "kits"
        kits_dst.mkdir(parents=True, exist_ok=True)
        for kit_file in sorted(TPL_KITS.rglob("*")):
            if not kit_file.is_file():
                continue
            rel_kit = kit_file.relative_to(TPL_KITS)
            dst_kit = kits_dst / rel_kit
            dst_kit.parent.mkdir(parents=True, exist_ok=True)
            write_checked(dst_kit, kit_file.read_text(encoding="utf-8"))

    # 4. Optional L0 core modules
    if with_core:
        core_dir = target_dir / "src" / "core"
        core_dir.mkdir(parents=True, exist_ok=True)
        for js_file in sorted(TPL_CORE.glob("*.js")):
            write_checked(core_dir / js_file.name, js_file.read_text(encoding="utf-8"))

    # 5. Starter manifest.json if missing
    manifest_dst = assets_dir / "manifest.json"
    if not manifest_dst.exists():
        shutil.copy2(TPL_MANIFEST, manifest_dst)

    return target_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成基于 frontend-style X Dark 的独立 Web 3D 资产图鉴")
    parser.add_argument("target", help="目标 Web 根目录（将创建 gallery.html、styles/ 与 src/gallery/）")
    parser.add_argument("--theme", default="x-dark", help="frontend-style 主题包名（默认 x-dark）")
    parser.add_argument("--title", default="3D 资产图鉴与模型检视器", help="页面标题")
    parser.add_argument("--home-url", default="./", help="返回主场景链接")
    parser.add_argument("--home-label", default="返回主场景", help="返回按钮悬浮提示与 aria-label 文案")
    parser.add_argument("--with-core", action="store_true", help="同时生成 L0 core/{math,geometry,asset_registry}.js")
    parser.add_argument("--overwrite", action="store_true", help="覆盖已存在文件")
    args = parser.parse_args(argv)

    out = scaffold(
        Path(args.target),
        theme=args.theme,
        title=args.title,
        home_url=args.home_url,
        home_label=args.home_label,
        with_core=args.with_core,
        overwrite=args.overwrite,
    )
    print(f"[PASS] 3D Asset Gallery ({args.theme}) scaffolded at {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
