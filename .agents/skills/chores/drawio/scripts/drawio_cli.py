#!/usr/bin/env python3
"""
Unified CLI for chores/drawio skill.

Subcommands:
  themes    List installed theme token packs
  stencils  List native draw.io <mxlibrary> stencil packs and shapes
  list      List diagram examples from references/examples/manifest.json
  search    Search diagram examples by keyword/tag/category
  init      Scaffold a new dual-state .drawio.svg generator script
  lint      Validate .drawio.svg files (dual-state XML + text overflow), stencils, and manifest
  render    Rasterize .drawio.svg to high-DPI PNG via headless Chrome/Chromium
  gallery   Build a self-contained static HTML gallery page for examples, themes & stencils
"""

from __future__ import annotations

import argparse
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from drawio_lib import (  # noqa: E402
    EXAMPLES_DIR,
    SKILL_DIR,
    STENCILS_DIR,
    TEMPLATES_DIR,
    THEMES_DIR,
    list_stencils,
    list_themes,
    load_theme,
    validate_drawio_svg,
    validate_stencil_library,
)

MANIFEST_PATH = EXAMPLES_DIR / "manifest.json"
REPO_ROOT = SKILL_DIR
while REPO_ROOT != REPO_ROOT.parent and not (REPO_ROOT / ".git").exists():
    REPO_ROOT = REPO_ROOT.parent


def _rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT.resolve()))
    except Exception:
        return str(path)


def _load_manifest() -> dict[str, Any]:
    if not MANIFEST_PATH.is_file():
        return {"schema_version": "1.0", "examples": []}
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Subcommand: themes
# ---------------------------------------------------------------------------

def cmd_themes(args: argparse.Namespace) -> int:
    themes = list_themes()
    if args.json:
        print(json.dumps(themes, ensure_ascii=False, indent=2))
        return 0
    if not themes:
        print("No themes found.")
        return 0
    print(f"Installed themes ({len(themes)}):")
    for t in themes:
        pals = ", ".join(t["palettes"])
        print(f"  - {t['name']:<15} [{t['mode']:<5}] {t['display_name']} — {t['description']}")
        print(f"    palettes: {pals}")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: stencils
# ---------------------------------------------------------------------------

def cmd_stencils(args: argparse.Namespace) -> int:
    items = list_stencils(args.library)
    if args.json:
        clean = [
            {
                "library": it["library"],
                "slug": it["slug"],
                "full_id": it["full_id"],
                "title": it["title"],
                "w": it["w"],
                "h": it["h"],
                "shape": it["shape"],
            }
            for it in items
        ]
        print(json.dumps(clean, ensure_ascii=False, indent=2))
        return 0
    if not items:
        print("No stencils found.")
        return 0
    grouped: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        grouped.setdefault(it["library"], []).append(it)
    for lib, entries in grouped.items():
        print(f"[{lib}.xml] ({len(entries)} stencils — native draw.io <mxlibrary>):")
        for it in entries:
            print(f"  - {it['full_id']:<26} {int(it['w']):>3}x{int(it['h']):<3} ({it['shape']:<8}) {it['title']}")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: list & search
# ---------------------------------------------------------------------------

def _print_examples(examples: list[dict[str, Any]], as_json: bool) -> int:
    if as_json:
        print(json.dumps(examples, ensure_ascii=False, indent=2))
        return 0
    if not examples:
        print("No diagram examples indexed yet (references/examples/manifest.json is empty or missing).")
        return 0
    print(f"Diagram examples ({len(examples)}):")
    for ex in examples:
        tags = ", ".join(ex.get("tags", []))
        print(f"  - {ex['id']:<18} [{ex.get('category', 'general'):<14}] theme={ex.get('theme', 'slate-light')}")
        print(f"    {ex.get('title', '')}: {ex.get('description', '')}")
        if tags:
            print(f"    tags: {tags}")
        if ex.get("svg"):
            print(f"    svg:  {_rel(EXAMPLES_DIR / ex['svg'])}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    data = _load_manifest()
    examples = list(data.get("examples", []))
    if args.category:
        examples = [e for e in examples if e.get("category", "").lower() == args.category.lower()]
    if args.theme:
        examples = [e for e in examples if e.get("theme", "").lower() == args.theme.lower()]
    return _print_examples(examples, args.json)


def cmd_search(args: argparse.Namespace) -> int:
    q = args.query.strip().lower()
    data = _load_manifest()
    matched: list[dict[str, Any]] = []
    for ex in data.get("examples", []):
        haystack = " ".join([
            str(ex.get("id", "")),
            str(ex.get("title", "")),
            str(ex.get("category", "")),
            str(ex.get("theme", "")),
            str(ex.get("description", "")),
            " ".join(ex.get("tags", [])),
        ]).lower()
        if q in haystack:
            matched.append(ex)
    return _print_examples(matched, args.json)


# ---------------------------------------------------------------------------
# Subcommand: init
# ---------------------------------------------------------------------------

def cmd_init(args: argparse.Namespace) -> int:
    out_path = Path(args.output_script)
    if out_path.exists() and not args.force:
        print(f"Error: {out_path} already exists (use --force to overwrite).", file=sys.stderr)
        return 1

    # Validate theme exists
    load_theme(args.theme)

    # Optionally copy an existing example script if requested and available
    if args.example:
        data = _load_manifest()
        ex_map = {e["id"]: e for e in data.get("examples", [])}
        if args.example in ex_map and ex_map[args.example].get("script"):
            src_script = EXAMPLES_DIR / ex_map[args.example]["script"]
            if src_script.is_file():
                out_path.parent.mkdir(parents=True, exist_ok=True)
                text = src_script.read_text(encoding="utf-8")
                out_path.write_text(text, encoding="utf-8")
                out_path.chmod(0o755)
                print(f"Initialized from example '{args.example}': {out_path}")
                return 0

    tmpl_path = TEMPLATES_DIR / "diagram_script.py.tmpl"
    if not tmpl_path.is_file():
        print(f"Error: Template missing at {tmpl_path}", file=sys.stderr)
        return 1

    title = args.title or out_path.stem.replace("_", " ").replace("-", " ").title()
    svg_name = args.output_svg or f"{out_path.stem}.drawio.svg"
    tmpl = tmpl_path.read_text(encoding="utf-8")
    rendered = (
        tmpl.replace("{{THEME}}", args.theme)
        .replace("{{TITLE}}", title)
        .replace("{{OUTPUT_SVG}}", svg_name)
        .replace("{{EXAMPLE_REF}}", args.example or "layered-arch")
        .replace("{{DRAWIO_SCRIPTS_DIR}}", str(SCRIPT_DIR))
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
    out_path.chmod(0o755)
    print(f"Created diagram script scaffold: {out_path} (theme={args.theme})")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: lint
# ---------------------------------------------------------------------------

def _collect_svg_files(targets: list[str]) -> list[Path]:
    found: list[Path] = []
    for t in targets:
        p = Path(t)
        if p.is_file():
            found.append(p)
        elif p.is_dir():
            found.extend(sorted(p.rglob("*.drawio.svg")))
        else:
            found.append(p)  # let validator report missing file
    return found


def _lint_manifest() -> tuple[bool, list[str], int]:
    errors: list[str] = []
    if not MANIFEST_PATH.is_file():
        return True, ["manifest.json not yet created (skipped)"], 0
    try:
        data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, [f"manifest.json parse error: {exc}"], 0
    examples = data.get("examples", [])
    if not isinstance(examples, list):
        return False, ["manifest.json 'examples' must be a list"], 0
    seen: set[str] = set()
    for idx, ex in enumerate(examples):
        eid = ex.get("id", f"#{idx}")
        if eid in seen:
            errors.append(f"Duplicate example id '{eid}' in manifest.json")
        seen.add(eid)
        for req in ("id", "title", "category", "theme", "svg", "script"):
            if not ex.get(req):
                errors.append(f"Example '{eid}' missing field '{req}'")
        if ex.get("svg") and not (EXAMPLES_DIR / ex["svg"]).is_file():
            errors.append(f"Example '{eid}' svg not found: {ex['svg']}")
        if ex.get("script") and not (EXAMPLES_DIR / ex["script"]).is_file():
            errors.append(f"Example '{eid}' script not found: {ex['script']}")
    return len(errors) == 0, errors, len(examples)


def cmd_lint(args: argparse.Namespace) -> int:
    report: dict[str, Any] = {"ok": True, "svg_results": [], "stencil_results": [], "manifest": None}

    if args.check_stencils:
        xml_files = sorted(STENCILS_DIR.glob("*.xml")) if STENCILS_DIR.is_dir() else []
        if not xml_files:
            report["ok"] = False
            report["stencil_results"].append({"ok": False, "errors": ["No stencil XML files found"]})
        for fp in xml_files:
            res = validate_stencil_library(fp)
            summary = {
                "library": res["library"],
                "path": _rel(fp),
                "ok": res["ok"],
                "count": res["count"],
                "errors": res["errors"],
            }
            report["stencil_results"].append(summary)
            if not res["ok"]:
                report["ok"] = False

    if args.check_manifest:
        m_ok, m_errs, m_cnt = _lint_manifest()
        report["manifest"] = {"ok": m_ok, "count": m_cnt, "errors": m_errs}
        if not m_ok:
            report["ok"] = False

    svg_files = _collect_svg_files(args.paths) if args.paths else []
    if not args.paths and not args.check_stencils and not args.check_manifest:
        # Default: lint all examples + stencils + manifest
        svg_files = _collect_svg_files([str(EXAMPLES_DIR)])
        args.check_stencils = True
        for fp in sorted(STENCILS_DIR.glob("*.xml")):
            res = validate_stencil_library(fp)
            report["stencil_results"].append({
                "library": res["library"],
                "path": _rel(fp),
                "ok": res["ok"],
                "count": res["count"],
                "errors": res["errors"],
            })
            if not res["ok"]:
                report["ok"] = False

    for fp in svg_files:
        res = validate_drawio_svg(fp)
        passed = len(res["errors"]) == 0 and (args.allow_overflow or len(res["overflow_warnings"]) == 0)
        res["ok"] = passed
        res["rel_path"] = _rel(fp)
        report["svg_results"].append(res)
        if not passed:
            report["ok"] = False

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1

    # Human-readable summary
    for sr in report["stencil_results"]:
        tag = "PASS" if sr["ok"] else "FAIL"
        print(f"[{tag}] stencil {sr.get('path', '?')} ({sr.get('count', 0)} shapes)")
        for err in sr.get("errors", []):
            print(f"       ERROR: {err}")

    if report["manifest"] is not None:
        m = report["manifest"]
        tag = "PASS" if m["ok"] else "FAIL"
        print(f"[{tag}] manifest.json ({m['count']} examples)")
        for err in m["errors"]:
            print(f"       NOTE: {err}")

    for vr in report["svg_results"]:
        tag = "PASS" if vr["ok"] else "FAIL"
        print(
            f"[{tag}] {vr['rel_path']}  "
            f"({int(vr['width'])}x{int(vr['height'])}, mx={vr['mx_vertices']}v/{vr['mx_edges']}e, "
            f"svg={vr['svg_nodes']}n/{vr['svg_edges']}e, overflows={len(vr['overflow_warnings'])})"
        )
        for err in vr["errors"]:
            print(f"       ERROR: {err}")
        for ow in vr["overflow_warnings"]:
            print(
                f"       OVERFLOW [{ow['id']}]: '{ow['text']}' "
                f"(est {ow['estimated_px']}px > box {ow['box_width_px']}px, +{ow['overflow_px']}px)"
            )

    if not report["svg_results"] and not report["stencil_results"] and report["manifest"] is None:
        print("Nothing to lint.")
    return 0 if report["ok"] else 1


# ---------------------------------------------------------------------------
# Subcommand: render (Headless Chrome 2x PNG rasterizer)
# ---------------------------------------------------------------------------

def _find_browser(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    for cand in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
        found = shutil.which(cand)
        if found:
            return found
    raise FileNotFoundError(
        "Headless Chrome/Chromium not found in PATH. Install google-chrome or pass --browser /path/to/chrome."
    )


def _extract_svg_size(svg_path: Path) -> tuple[int, int, str]:
    svg_text = svg_path.read_text(encoding="utf-8")
    root = ET.fromstring(svg_text)
    vb = root.attrib.get("viewBox", "")
    w = h = 0
    if vb:
        parts = vb.replace(",", " ").split()
        if len(parts) == 4:
            w = int(round(float(parts[2])))
            h = int(round(float(parts[3])))
    if not w:
        w = int(round(float(root.attrib.get("width", "1600").replace("px", ""))))
    if not h:
        h = int(round(float(root.attrib.get("height", "1000").replace("px", ""))))
    return max(100, w), max(100, h), svg_text


def cmd_render(args: argparse.Namespace) -> int:
    svg_path = Path(args.svg_path).resolve()
    if not svg_path.is_file():
        print(f"Error: SVG file not found: {svg_path}", file=sys.stderr)
        return 1
    out_png = Path(args.output).resolve()
    out_png.parent.mkdir(parents=True, exist_ok=True)

    browser = _find_browser(args.browser)
    w, h, svg_text = _extract_svg_size(svg_path)
    scale = float(args.scale)

    with tempfile.TemporaryDirectory(prefix="drawio_render_") as tmpdir:
        html_file = Path(tmpdir) / "canvas.html"
        html_file.write_text(
            f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0; padding: 0;
    width: {w}px; height: {h}px;
    overflow: hidden; background: transparent;
  }}
  svg {{ display: block; width: {w}px; height: {h}px; }}
</style>
</head>
<body>
{svg_text}
</body></html>
""",
            encoding="utf-8",
        )
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--hide-scrollbars",
            f"--force-device-scale-factor={scale:g}",
            f"--window-size={w},{h}",
            f"--screenshot={out_png}",
            html_file.as_uri(),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0 or not out_png.is_file():
            # Fallback to legacy --headless if --headless=new fails
            cmd[1] = "--headless"
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if proc.returncode != 0 or not out_png.is_file():
                print(f"Error: Chrome render failed (rc={proc.returncode}):\n{proc.stderr}", file=sys.stderr)
                return 1

    print(f"Rendered: {out_png} ({int(w * scale)}x{int(h * scale)} px @ {scale:g}x from {w}x{h} viewBox)")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: gallery (Static HTML Gallery Generator)
# ---------------------------------------------------------------------------

def _resolve_x_dark_tokens_css() -> Path:
    """Resolve L1 X Dark tokens.css from sibling chores/frontend-style skill (with local fallback)."""
    sibling = SKILL_DIR.parent / "frontend-style" / "assets" / "themes" / "x-dark" / "tokens.css"
    if sibling.is_file():
        return sibling
    fallback = TEMPLATES_DIR / "tokens.css"
    if fallback.is_file():
        return fallback
    raise FileNotFoundError(
        f"X Dark tokens.css not found at {sibling} or {fallback}."
    )


def cmd_gallery(args: argparse.Namespace) -> int:
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    tmpl_path = TEMPLATES_DIR / "gallery.html.tmpl"
    css_tmpl_path = TEMPLATES_DIR / "gallery.css.tmpl"
    if not tmpl_path.is_file():
        print(f"Error: Gallery template not found at {tmpl_path}", file=sys.stderr)
        return 1
    if not css_tmpl_path.is_file():
        print(f"Error: Gallery CSS template not found at {css_tmpl_path}", file=sys.stderr)
        return 1

    tokens_src = _resolve_x_dark_tokens_css()
    styles_out_dir = out_dir / "styles"
    styles_out_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(tokens_src, styles_out_dir / "tokens.css")
    shutil.copy2(css_tmpl_path, styles_out_dir / "gallery.css")

    manifest = _load_manifest()
    themes_payload: list[dict[str, Any]] = []
    for t in list_themes():
        raw = load_theme(t["name"])
        themes_payload.append({
            "name": raw["name"],
            "display_name": raw.get("display_name", raw["name"]),
            "mode": raw.get("mode", "light"),
            "description": raw.get("description", ""),
            "canvas": raw.get("canvas", {}),
            "palettes": raw.get("palettes", {}),
            "path": _rel(THEMES_DIR / f"{raw['name']}.json"),
        })

    stencils_payload: list[dict[str, Any]] = []
    if STENCILS_DIR.is_dir():
        for fp in sorted(STENCILS_DIR.glob("*.xml")):
            res = validate_stencil_library(fp)
            stencils_payload.append({
                "library": res["library"],
                "path": _rel(fp),
                "count": res["count"],
                "items": [
                    {
                        "slug": it["slug"],
                        "full_id": it["full_id"],
                        "title": it["title"],
                        "w": it["w"],
                        "h": it["h"],
                        "shape": it["shape"],
                        "fill": it["style_map"].get("fillColor", "#FFFFFF"),
                        "stroke": it["style_map"].get("strokeColor", "#475569"),
                    }
                    for it in res["items"]
                ],
            })

    examples_payload: list[dict[str, Any]] = []
    svg_out_dir = out_dir / "diagrams"
    svg_out_dir.mkdir(parents=True, exist_ok=True)

    for ex in manifest.get("examples", []):
        svg_rel = ex.get("svg", "")
        svg_src = EXAMPLES_DIR / svg_rel if svg_rel else None
        svg_inline = ""
        copied_rel = ""
        stats: dict[str, Any] = {}
        if svg_src and svg_src.is_file():
            svg_inline = svg_src.read_text(encoding="utf-8")
            dst_name = f"{ex['id']}.drawio.svg"
            (svg_out_dir / dst_name).write_text(svg_inline, encoding="utf-8")
            copied_rel = f"diagrams/{dst_name}"
            stats = validate_drawio_svg(svg_src)
        examples_payload.append({
            "id": ex.get("id", ""),
            "title": ex.get("title", ""),
            "category": ex.get("category", "general"),
            "theme": ex.get("theme", "slate-light"),
            "description": ex.get("description", ""),
            "summary": ex.get("summary", ""),
            "tags": ex.get("tags", []),
            "stencils_used": ex.get("stencils_used", []),
            "svg_repo_path": _rel(svg_src) if svg_src else "",
            "script_repo_path": _rel(EXAMPLES_DIR / ex["script"]) if ex.get("script") else "",
            "local_svg": copied_rel,
            "width": stats.get("width", 0),
            "height": stats.get("height", 0),
            "mx_vertices": stats.get("mx_vertices", 0),
            "mx_edges": stats.get("mx_edges", 0),
            "svg_inline": svg_inline,
        })

    gallery_data = {
        "title": args.title or "Draw.io 双态架构图鉴与素材库",
        "skill_path": _rel(SKILL_DIR),
        "examples": examples_payload,
        "themes": themes_payload,
        "stencils": stencils_payload,
    }

    # Prevent </script> injection inside JSON payload
    safe_json = json.dumps(gallery_data, ensure_ascii=False).replace("</", "<\\/")
    tmpl_html = tmpl_path.read_text(encoding="utf-8")
    rendered_html = (
        tmpl_html.replace("/*__GALLERY_DATA__*/", safe_json)
        .replace("{{GALLERY_TITLE}}", html.escape(gallery_data["title"]))
    )

    index_html = out_dir / "index.html"
    index_html.write_text(rendered_html, encoding="utf-8")
    print(
        f"Generated gallery: {index_html} "
        f"({len(examples_payload)} examples, {len(themes_payload)} themes, "
        f"{sum(s['count'] for s in stencils_payload)} stencils; styles/tokens.css + styles/gallery.css)"
    )
    return 0


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="drawio_cli.py", description="chores/drawio 双态架构图与图鉴素材库 CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_themes = sub.add_parser("themes", help="列出全部主题令牌包")
    p_themes.add_argument("--json", action="store_true", help="输出 JSON 格式")
    p_themes.set_defaults(func=cmd_themes)

    p_stencils = sub.add_parser("stencils", help="列出全部原生 <mxlibrary> 素材库及图元")
    p_stencils.add_argument("library", nargs="?", help="指定库名（如 infra / agent / badges）")
    p_stencils.add_argument("--json", action="store_true", help="输出 JSON 格式")
    p_stencils.set_defaults(func=cmd_stencils)

    p_list = sub.add_parser("list", help="列出范例图鉴")
    p_list.add_argument("--category", help="按类别筛选")
    p_list.add_argument("--theme", help="按主题筛选")
    p_list.add_argument("--json", action="store_true", help="输出 JSON 格式")
    p_list.set_defaults(func=cmd_list)

    p_search = sub.add_parser("search", help="按关键词搜索范例图鉴")
    p_search.add_argument("query", help="搜索词（匹配 id/标题/标签/描述）")
    p_search.add_argument("--json", action="store_true", help="输出 JSON 格式")
    p_search.set_defaults(func=cmd_search)

    p_init = sub.add_parser("init", help="生成新的双态出图脚本脚手架")
    p_init.add_argument("output_script", help="目标 .py 脚本路径")
    p_init.add_argument("--theme", default="slate-light", help="主题名（默认 slate-light）")
    p_init.add_argument("--example", help="参考范例 id（如 layered-arch）")
    p_init.add_argument("--title", help="图表主标题")
    p_init.add_argument("--output-svg", help="默认输出 .drawio.svg 文件名")
    p_init.add_argument("--force", action="store_true", help="覆盖已存在脚本")
    p_init.set_defaults(func=cmd_init)

    p_lint = sub.add_parser("lint", help="校验 .drawio.svg 双态一致性、文本溢出与素材库")
    p_lint.add_argument("paths", nargs="*", help="文件或目录路径（递归扫描 *.drawio.svg）")
    p_lint.add_argument("--check-stencils", action="store_true", help="同时校验 assets/stencils/*.xml")
    p_lint.add_argument("--check-manifest", action="store_true", help="同时校验 references/examples/manifest.json")
    p_lint.add_argument("--allow-overflow", action="store_true", help="将文本溢出降级为警告而非失败")
    p_lint.add_argument("--json", action="store_true", help="输出 JSON 报告")
    p_lint.set_defaults(func=cmd_lint)

    p_render = sub.add_parser("render", help="使用无头 Chrome 将 .drawio.svg 渲染为高分 PNG")
    p_render.add_argument("svg_path", help="输入 .drawio.svg 路径")
    p_render.add_argument("-o", "--output", required=True, help="输出 PNG 路径")
    p_render.add_argument("--scale", type=float, default=2.0, help="缩放倍率（默认 2.0）")
    p_render.add_argument("--browser", help="显式指定 Chrome/Chromium 路径")
    p_render.set_defaults(func=cmd_render)

    p_gallery = sub.add_parser("gallery", help="生成自包含静态 HTML 图鉴浏览页")
    p_gallery.add_argument("-o", "--output-dir", required=True, help="输出目录（写入 index.html 与 diagrams/）")
    p_gallery.add_argument("--title", help="图鉴页标题")
    p_gallery.set_defaults(func=cmd_gallery)

    return ap


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
