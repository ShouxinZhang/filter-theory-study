#!/usr/bin/env python3
"""chores/frontend-style CLI：主题令牌包管理、四层解耦脚手架与硬编码字面量自动体检。"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = SKILL_DIR / "assets"
THEMES_DIR = ASSETS_DIR / "themes"
LAYOUTS_DIR = ASSETS_DIR / "layouts"
CORE_DIR = ASSETS_DIR / "core"
STARTER_HTML = SKILL_DIR / "references" / "templates" / "starter" / "index.html"

CSS_LITERAL_RE = re.compile(
    r"#[0-9a-fA-F]{3,8}\b"
    r"|rgba?\("
    r"|border-radius\s*:[^;]*\d+px"
    r"|z-index\s*:\s*-?\d+"
)
JS_HEX_RE = re.compile(r"""["'`]#[0-9a-fA-F]{3,8}["'`]""")
THEME_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


def list_themes() -> list[tuple[str, dict[str, object]]]:
    items: list[tuple[str, dict[str, object]]] = []
    if not THEMES_DIR.is_dir():
        return items
    for d in sorted(THEMES_DIR.iterdir()):
        if not d.is_dir() or not (d / "tokens.css").is_file():
            continue
        meta_path = d / "meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
        items.append((d.name, meta))
    return items


def list_layouts() -> list[str]:
    if not LAYOUTS_DIR.is_dir():
        return []
    return sorted(p.stem for p in LAYOUTS_DIR.glob("*.css"))


def cmd_themes(_args: argparse.Namespace) -> int:
    themes = list_themes()
    if not themes:
        print("暂无已安装主题包。")
        return 0
    for name, meta in themes:
        title = meta.get("title", name)
        mode = meta.get("mode", "unknown")
        desc = meta.get("description", "")
        print(f"- {name} ({title}, mode={mode}): {desc}")
    return 0


def cmd_layouts(_args: argparse.Namespace) -> int:
    layouts = list_layouts()
    if not layouts:
        print("暂无已安装布局骨架。")
        return 0
    for name in layouts:
        print(f"- {name} ({LAYOUTS_DIR / f'{name}.css'})")
    return 0


def cmd_init_theme(args: argparse.Namespace) -> int:
    name = args.name.strip()
    if not THEME_NAME_RE.match(name):
        print(f"错误：主题名仅支持小写字母/数字/连字符（1-40 字符）：{name}", file=sys.stderr)
        return 2
    base_dir = THEMES_DIR / args.source_theme
    if not (base_dir / "tokens.css").is_file():
        print(f"错误：源主题不存在：{args.source_theme}", file=sys.stderr)
        return 2
    out_dir = THEMES_DIR / name
    if out_dir.exists() and not args.force:
        print(f"错误：目标主题已存在（可加 --force 覆盖）：{out_dir}", file=sys.stderr)
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(base_dir / "tokens.css", out_dir / "tokens.css")
    meta = {
        "name": name,
        "title": args.title or name,
        "mode": args.mode,
        "recommended_layouts": ["stage-drawer"],
        "description": f"基于 {args.source_theme} 派生的主题令牌包。",
        "canvas_ready": True,
    }
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已创建主题包：{out_dir}")
    return 0


def cmd_scaffold(args: argparse.Namespace) -> int:
    theme_dir = THEMES_DIR / args.theme
    layout_file = LAYOUTS_DIR / f"{args.layout}.css"
    if not (theme_dir / "tokens.css").is_file():
        print(f"错误：未知主题 {args.theme}，可用：{', '.join(n for n, _ in list_themes())}", file=sys.stderr)
        return 2
    if not layout_file.is_file():
        print(f"错误：未知布局 {args.layout}，可用：{', '.join(list_layouts())}", file=sys.stderr)
        return 2
    target = Path(args.target).resolve()
    css_dir = target / "css"
    js_dir = target / "js"
    css_dir.mkdir(parents=True, exist_ok=True)
    js_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(theme_dir / "tokens.css", css_dir / "00_tokens.css")
    shutil.copy2(layout_file, css_dir / "10_layout.css")
    shutil.copy2(CORE_DIR / "components.css", css_dir / "20_components.css")
    shutil.copy2(CORE_DIR / "theme_bridge.js", js_dir / "theme_bridge.js")

    html_out = target / "index.html"
    if not html_out.exists() or args.force:
        tpl = STARTER_HTML.read_text(encoding="utf-8")
        rendered = (
            tpl.replace("{{TITLE}}", args.title)
            .replace("{{THEME}}", args.theme)
            .replace("{{LAYOUT}}", args.layout)
        )
        html_out.write_text(rendered, encoding="utf-8")
    print(f"已生成四层解耦前端脚手架（theme={args.theme}, layout={args.layout}）：{target}")
    return 0


def _strip_css_comments(text: str) -> str:
    return re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)


def lint_directory(target: Path, check_js: bool = False) -> list[str]:
    errors: list[str] = []
    if not target.exists():
        return [f"路径不存在：{target}"]
    files = [target] if target.is_file() else sorted(target.rglob("*"))
    for path in files:
        if not path.is_file():
            continue
        rel = path if target.is_file() else path.relative_to(target)
        if path.suffix == ".css":
            if "tokens" in path.stem.lower():
                continue
            cleaned = _strip_css_comments(path.read_text(encoding="utf-8"))
            for idx, line in enumerate(cleaned.splitlines(), 1):
                m = CSS_LITERAL_RE.search(line)
                if m:
                    errors.append(f"[CSS] {rel}:{idx} 禁止在非 tokens 样式中使用字面量 `{m.group(0)}` -> {line.strip()[:80]}")
        elif check_js and path.suffix == ".js":
            if path.name in {"theme_bridge.js", "source-data.js", "source_data.js"}:
                continue
            for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                stripped = line.strip()
                if stripped.startswith("//") or stripped.startswith("*"):
                    continue
                m = JS_HEX_RE.search(line)
                if m:
                    errors.append(f"[JS] {rel}:{idx} 禁止在逻辑/渲染器中硬编码色值 {m.group(0)}，请改用 FrontendStyleTheme.readTokens()")
    return errors


def cmd_lint(args: argparse.Namespace) -> int:
    target = Path(args.target).resolve()
    errors = lint_directory(target, check_js=args.check_js)
    if errors:
        for err in errors:
            print(err)
        print(f"体检失败：发现 {len(errors)} 处硬编码视觉字面量。", file=sys.stderr)
        return 1
    print(f"体检通过（0 违规）：{target}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="chores/frontend-style 四层前端风格体系 CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("themes", help="列出已安装的 L1 主题令牌包").set_defaults(func=cmd_themes)
    sub.add_parser("layouts", help="列出已安装的 L2 布局骨架").set_defaults(func=cmd_layouts)

    p_init = sub.add_parser("init-theme", help="派生新主题令牌包到 assets/themes/<name>/")
    p_init.add_argument("name", help="新主题 slug（如 linear-dark / swiss-paper）")
    p_init.add_argument("--from", dest="source_theme", default="x-dark", help="基础源主题（默认 x-dark）")
    p_init.add_argument("--title", default="", help="展示名称")
    p_init.add_argument("--mode", choices=["dark", "light"], default="dark", help="明暗模式")
    p_init.add_argument("--force", action="store_true", help="允许覆盖已存在主题")
    p_init.set_defaults(func=cmd_init_theme)

    p_scaf = sub.add_parser("scaffold", help="在目标目录生成四层解耦前端脚手架")
    p_scaf.add_argument("target", help="目标目录路径")
    p_scaf.add_argument("--theme", default="x-dark", help="L1 主题包名（默认 x-dark）")
    p_scaf.add_argument("--layout", default="stage-drawer", help="L2 布局骨架名（默认 stage-drawer）")
    p_scaf.add_argument("--title", default="Frontend Style App", help="页面标题")
    p_scaf.add_argument("--force", action="store_true", help="覆盖已存在的 index.html")
    p_scaf.set_defaults(func=cmd_scaffold)

    p_lint = sub.add_parser("lint", help="检查非 tokens 样式与（可选）JS 是否泄露硬编码视觉字面量")
    p_lint.add_argument("target", help="待体检目录或文件路径")
    p_lint.add_argument("--check-js", action="store_true", help="同时拦截 JS 渲染器中的硬编码 #hex 色值")
    p_lint.set_defaults(func=cmd_lint)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
