#!/usr/bin/env python3
"""scaffold_gallery.py — Scaffold zero-build X Dark Audio Atlas web host into
<assets-dir>/web/ by orthogonally reusing chores/frontend-style L1/L3 assets.

Zero hardcoded visual literals outside styles/tokens.css; passes
`frontend_style.py lint <web-dir> --check-js` cleanly.
"""
from __future__ import annotations

import argparse
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_STYLE_ROOT = SKILL_ROOT.parent / "frontend-style"
TPL_DIR = SKILL_ROOT / "references" / "templates" / "web-x-dark"

AUDIO_SEMANTIC_TOKENS = """
/* audio-lib 语义扩展令牌（仅允许存在于 tokens.css，保证其余 CSS/JS 零硬编码字面量） */
:root {
  --fs-bg-panel: #0a0c0e;
  --fs-bg-row-active: rgba(29, 155, 240, 0.10);
  --fs-accent-soft: rgba(29, 155, 240, 0.16);
  --fs-success-soft: rgba(0, 186, 124, 0.16);
  --fs-warn-soft: rgba(255, 212, 0, 0.16);
  --fs-scrollbar-thumb: rgba(231, 233, 234, 0.18);
  --fs-wave-idle: #38444d;
  --fs-wave-hover: #536471;
  --fs-wave-played: #1d9bf0;
  --fs-wave-cursor: #eff3f4;
  --fs-wave-anchor: #ffd400;
  --fs-wave-stem: #00ba7c;
  --fs-r-wave: 8px;
  --fs-z-sticky: 15;
}
"""


def scaffold_gallery(
    assets_dir: Path,
    theme: str = "x-dark",
    title: str = "音频与音乐资产图鉴",
    overwrite: bool = False,
) -> Path:
    assets_dir = assets_dir.expanduser().resolve()
    web_dir = assets_dir / "web"

    tokens_src = FRONTEND_STYLE_ROOT / "assets" / "themes" / theme / "tokens.css"
    components_src = FRONTEND_STYLE_ROOT / "assets" / "core" / "components.css"
    bridge_src = FRONTEND_STYLE_ROOT / "assets" / "core" / "theme_bridge.js"
    icons_src = FRONTEND_STYLE_ROOT / "assets" / "icons" / "fs-icon.js"

    for p in (tokens_src, components_src, bridge_src, icons_src):
        if not p.is_file():
            raise FileNotFoundError(f"Missing frontend-style dependency: {p}")

    (web_dir / "styles").mkdir(parents=True, exist_ok=True)
    (web_dir / "icons").mkdir(parents=True, exist_ok=True)
    (web_dir / "js").mkdir(parents=True, exist_ok=True)

    def write_file(dst: Path, text: str) -> None:
        if dst.exists() and not overwrite:
            return
        dst.write_text(text, encoding="utf-8")

    # L1 Design Tokens + audio semantic extensions (the ONLY file with color literals)
    tokens_text = tokens_src.read_text(encoding="utf-8").rstrip() + "\n" + AUDIO_SEMANTIC_TOKENS
    write_file(web_dir / "styles" / "tokens.css", tokens_text)

    # L3 Components, Icon Runtime, and L1->L4 Canvas Bridge from sibling frontend-style
    write_file(web_dir / "styles" / "components.css", components_src.read_text(encoding="utf-8"))
    write_file(web_dir / "icons" / "fs-icon.js", icons_src.read_text(encoding="utf-8"))
    write_file(web_dir / "js" / "theme_bridge.js", bridge_src.read_text(encoding="utf-8"))

    # L2 Layout + L3 Audio Workbench Styles + L4 Audio Host Scripts
    for tpl in sorted(TPL_DIR.rglob("*")):
        if not tpl.is_file():
            continue
        rel = tpl.relative_to(TPL_DIR)
        dst = web_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        content = tpl.read_text(encoding="utf-8")
        if tpl.suffix == ".html":
            content = content.replace("__TITLE__", title)
        write_file(dst, content)

    return web_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scaffold X Dark Audio Atlas web frontend")
    parser.add_argument(
        "--assets-dir",
        type=Path,
        default=Path(".agents/assets/audio-lib"),
        help="Path to audio-lib asset vault (default: .agents/assets/audio-lib)",
    )
    parser.add_argument("--theme", default="x-dark", help="frontend-style theme (default: x-dark)")
    parser.add_argument("--title", default="音频与音乐资产图鉴", help="HTML page title")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing generated files")
    args = parser.parse_args(argv)

    web_dir = scaffold_gallery(
        assets_dir=args.assets_dir,
        theme=args.theme,
        title=args.title,
        overwrite=args.overwrite,
    )
    print(f"[OK] Scaffolded X Dark Audio Atlas into {web_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
