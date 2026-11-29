#!/usr/bin/env python3
"""chores/frontend-style CLI：主题令牌包管理、ChatGPT Minimal 图标构建与图鉴、四层脚手架与硬编码字面量自动体检。"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape, quoteattr

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = SKILL_DIR / "assets"
THEMES_DIR = ASSETS_DIR / "themes"
LAYOUTS_DIR = ASSETS_DIR / "layouts"
CORE_DIR = ASSETS_DIR / "core"
ICONS_DIR = ASSETS_DIR / "icons"
ICONS_SVG_DIR = ICONS_DIR / "svg"
ICONS_CATALOG = ICONS_DIR / "catalog.json"
ICONS_MANIFEST = ICONS_DIR / "manifest.json"
ICONS_SPRITE = ICONS_DIR / "sprite.svg"
ICONS_JS = ICONS_DIR / "fs-icon.js"
STARTER_HTML = SKILL_DIR / "references" / "templates" / "starter" / "index.html"
GALLERY_TPL_DIR = SKILL_DIR / "references" / "templates" / "icons-gallery"

CSS_LITERAL_RE = re.compile(
    r"#[0-9a-fA-F]{3,8}\b"
    r"|rgba?\("
    r"|border-radius\s*:[^;]*\d+px"
    r"|z-index\s*:\s*-?\d+"
)
JS_HEX_RE = re.compile(r"""["'`]#[0-9a-fA-F]{3,8}["'`]""")
SVG_COLOR_LITERAL_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", re.IGNORECASE)
THEME_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
ALLOWED_SVG_TAGS = {"path", "circle", "rect", "line", "polyline", "polygon", "ellipse"}
ALLOWED_SVG_PAINT = {"none", "currentColor"}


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


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def parse_and_validate_icons() -> tuple[dict[str, Any], dict[str, list[tuple[str, dict[str, str]]]], list[str]]:
    errors: list[str] = []
    elements_map: dict[str, list[tuple[str, dict[str, str]]]] = {}

    if not ICONS_CATALOG.is_file():
        return {}, {}, [f"缺少图标目录真源：{ICONS_CATALOG}"]
    if not ICONS_SVG_DIR.is_dir():
        return {}, {}, [f"缺少 SVG 目录：{ICONS_SVG_DIR}"]

    try:
        catalog = json.loads(ICONS_CATALOG.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {}, {}, [f"catalog.json 解析失败：{exc}"]

    for req_key in ("style", "strokeWidth", "viewBox", "categories", "icons"):
        if req_key not in catalog:
            errors.append(f"catalog.json 缺少必填字段：{req_key}")
    if errors:
        return catalog, {}, errors

    expected_viewbox = str(catalog["viewBox"])
    expected_stroke = float(catalog["strokeWidth"])
    category_ids = {str(c["id"]) for c in catalog["categories"] if isinstance(c, dict) and "id" in c}

    catalog_names: list[str] = []
    seen_names: set[str] = set()
    for item in catalog["icons"]:
        name = str(item.get("name", "")).strip()
        if not name:
            errors.append("catalog.json 存在空 name 项")
            continue
        if name in seen_names:
            errors.append(f"catalog.json 存在重复图标名：{name}")
            continue
        seen_names.add(name)
        catalog_names.append(name)
        cat = str(item.get("category", ""))
        if cat not in category_ids:
            errors.append(f"图标 `{name}` 引用了未定义分类：{cat}")

    svg_files = {p.stem: p for p in sorted(ICONS_SVG_DIR.glob("*.svg"))}
    missing_svgs = sorted(set(catalog_names) - set(svg_files))
    extra_svgs = sorted(set(svg_files) - set(catalog_names))
    for name in missing_svgs:
        errors.append(f"catalog.json 中的图标缺少对应 SVG 文件：svg/{name}.svg")
    for name in extra_svgs:
        errors.append(f"svg/{name}.svg 未在 catalog.json 中登记")

    for name in catalog_names:
        svg_path = svg_files.get(name)
        if svg_path is None:
            continue
        raw = svg_path.read_text(encoding="utf-8")
        if SVG_COLOR_LITERAL_RE.search(raw):
            errors.append(f"[SVG] {svg_path.name} 包含禁止的硬编码色值（仅允许 currentColor / none）")
        if "<style" in raw.lower() or "<script" in raw.lower():
            errors.append(f"[SVG] {svg_path.name} 禁止包含 <style> 或 <script> 标签")

        try:
            root = ET.fromstring(raw)
        except ET.ParseError as exc:
            errors.append(f"[SVG] {svg_path.name} XML 不合法：{exc}")
            continue

        if _local_tag(root.tag) != "svg":
            errors.append(f"[SVG] {svg_path.name} 根节点必须为 <svg>")
            continue
        if root.attrib.get("viewBox") != expected_viewbox:
            errors.append(f"[SVG] {svg_path.name} viewBox 必须为 {expected_viewbox}")
        if root.attrib.get("fill") != "none":
            errors.append(f"[SVG] {svg_path.name} 根节点必须声明 fill=\"none\"")
        if root.attrib.get("stroke") != "currentColor":
            errors.append(f"[SVG] {svg_path.name} 根节点必须声明 stroke=\"currentColor\"")
        try:
            sw = float(root.attrib.get("stroke-width", ""))
        except ValueError:
            sw = -1.0
        if abs(sw - expected_stroke) > 1e-6:
            errors.append(f"[SVG] {svg_path.name} stroke-width 必须为 {catalog['strokeWidth']}")
        if root.attrib.get("stroke-linecap") != "round" or root.attrib.get("stroke-linejoin") != "round":
            errors.append(f"[SVG] {svg_path.name} 必须声明 stroke-linecap=\"round\" 且 stroke-linejoin=\"round\"")
        if "style" in root.attrib:
            errors.append(f"[SVG] {svg_path.name} 根节点禁止内联 style 属性")

        primitives: list[tuple[str, dict[str, str]]] = []
        children = list(root)
        if not children:
            errors.append(f"[SVG] {svg_path.name} 不含任何几何图元")
            continue
        for child in children:
            tag = _local_tag(child.tag)
            if tag not in ALLOWED_SVG_TAGS:
                errors.append(f"[SVG] {svg_path.name} 包含不支持的子元素 <{tag}>")
                continue
            if list(child):
                errors.append(f"[SVG] {svg_path.name} 禁止嵌套子元素 <{tag}>")
                continue
            attrs: dict[str, str] = {}
            for k, v in child.attrib.items():
                attr_name = _local_tag(k)
                if attr_name == "style":
                    errors.append(f"[SVG] {svg_path.name} <{tag}> 禁止内联 style 属性")
                    continue
                if attr_name in {"fill", "stroke"} and v not in ALLOWED_SVG_PAINT:
                    errors.append(f"[SVG] {svg_path.name} <{tag}> 属性 {attr_name}={v!r} 仅允许 none 或 currentColor")
                    continue
                attrs[attr_name] = v
            primitives.append((tag, attrs))
        elements_map[name] = primitives

    return catalog, elements_map, errors


def build_manifest(catalog: dict[str, Any]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for icon in catalog["icons"]:
        cat = str(icon["category"])
        counts[cat] = counts.get(cat, 0) + 1

    categories = []
    for cat in sorted(catalog["categories"], key=lambda c: int(c.get("order", 999))):
        cid = str(cat["id"])
        categories.append(
            {
                "id": cid,
                "label": str(cat["label"]),
                "order": int(cat.get("order", 999)),
                "count": counts.get(cid, 0),
            }
        )

    icons = []
    for icon in catalog["icons"]:
        name = str(icon["name"])
        icons.append(
            {
                "name": name,
                "label": str(icon["label"]),
                "category": str(icon["category"]),
                "keywords": list(icon.get("keywords", [])),
                "navIconOnly": bool(icon.get("navIconOnly", False)),
                "file": f"svg/{name}.svg",
                "symbolId": f"fs-icon-{name}",
            }
        )

    return {
        "style": str(catalog["style"]),
        "strokeWidth": catalog["strokeWidth"],
        "viewBox": str(catalog["viewBox"]),
        "totalIcons": len(icons),
        "categories": categories,
        "icons": icons,
    }


def _render_primitive_xml(tag: str, attrs: dict[str, str]) -> str:
    attr_str = " ".join(f"{k}={quoteattr(str(v))}" for k, v in attrs.items())
    return f"<{tag} {attr_str} />" if attr_str else f"<{tag} />"


def build_sprite_svg(
    catalog: dict[str, Any],
    elements_map: dict[str, list[tuple[str, dict[str, str]]]],
) -> str:
    viewbox = str(catalog["viewBox"])
    lines = ['<svg xmlns="http://www.w3.org/2000/svg" style="display:none">']
    for icon in catalog["icons"]:
        name = str(icon["name"])
        lines.append(f'  <symbol id={quoteattr(f"fs-icon-{name}")} viewBox={quoteattr(viewbox)}>')
        for tag, attrs in elements_map[name]:
            lines.append(f"    {_render_primitive_xml(tag, attrs)}")
        lines.append("  </symbol>")
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def _build_icon_defs_payload(
    catalog: dict[str, Any],
    elements_map: dict[str, list[tuple[str, dict[str, str]]]],
) -> dict[str, dict[str, Any]]:
    viewbox = str(catalog["viewBox"])
    stroke_width = catalog["strokeWidth"]
    payload: dict[str, dict[str, Any]] = {}
    for icon in catalog["icons"]:
        name = str(icon["name"])
        payload[name] = {
            "viewBox": viewbox,
            "strokeWidth": stroke_width,
            "elements": [[tag, attrs] for tag, attrs in elements_map[name]],
        }
    return payload


def build_fs_icon_js(
    catalog: dict[str, Any],
    elements_map: dict[str, list[tuple[str, dict[str, str]]]],
) -> str:
    payload = _build_icon_defs_payload(catalog, elements_map)
    icons_json = json.dumps(payload, ensure_ascii=False, indent=2)
    style = json.dumps(str(catalog["style"]), ensure_ascii=False)
    viewbox = json.dumps(str(catalog["viewBox"]), ensure_ascii=False)
    stroke_width = json.dumps(catalog["strokeWidth"])

    return f"""/* 自动生成：chores/frontend-style 零构建图标运行时（ChatGPT Minimal，纯 currentColor，纯 DOM API 构建） */
const SVG_NS = "http://www.w3.org/2000/svg";

export const STYLE = {style};
export const DEFAULT_VIEWBOX = {viewbox};
export const DEFAULT_STROKE_WIDTH = {stroke_width};
export const DEFAULT_SIZE = 18;

export const ICONS = Object.freeze({icons_json});

function escapeXml(value) {{
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}}

export function listIcons() {{
  return Object.keys(ICONS);
}}

export function createIcon(name, opts = {{}}) {{
  const def = ICONS[name];
  if (!def) {{
    return null;
  }}
  if (typeof document === "undefined") {{
    throw new Error("createIcon() requires a DOM document; use getIconSvg() in non-DOM environments.");
  }}
  const size = opts.size != null ? opts.size : DEFAULT_SIZE;
  const strokeWidth = opts.strokeWidth != null ? opts.strokeWidth : (def.strokeWidth || DEFAULT_STROKE_WIDTH);
  const className = opts.className ? "fs-icon " + String(opts.className).trim() : "fs-icon";
  const label = opts.label ? String(opts.label).trim() : "";

  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("xmlns", SVG_NS);
  svg.setAttribute("viewBox", def.viewBox || DEFAULT_VIEWBOX);
  svg.setAttribute("width", String(size));
  svg.setAttribute("height", String(size));
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", String(strokeWidth));
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("class", className);
  if (label) {{
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", label);
  }} else {{
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
  }}

  for (const [tag, attrs] of def.elements) {{
    const el = document.createElementNS(SVG_NS, tag);
    for (const [key, val] of Object.entries(attrs)) {{
      el.setAttribute(key, String(val));
    }}
    svg.appendChild(el);
  }}
  return svg;
}}

export function getIconSvg(name, opts = {{}}) {{
  const def = ICONS[name];
  if (!def) {{
    return "";
  }}
  const size = opts.size != null ? opts.size : DEFAULT_SIZE;
  const strokeWidth = opts.strokeWidth != null ? opts.strokeWidth : (def.strokeWidth || DEFAULT_STROKE_WIDTH);
  const className = opts.className ? "fs-icon " + String(opts.className).trim() : "fs-icon";
  const label = opts.label ? String(opts.label).trim() : "";
  const aria = label
    ? 'role="img" aria-label="' + escapeXml(label) + '"'
    : 'aria-hidden="true" focusable="false"';
  const body = def.elements
    .map(([tag, attrs]) => {{
      const attrStr = Object.entries(attrs)
        .map(([k, v]) => k + '="' + escapeXml(v) + '"')
        .join(" ");
      return "<" + tag + " " + attrStr + " />";
    }})
    .join("");
  return (
    '<svg xmlns="' +
    SVG_NS +
    '" viewBox="' +
    escapeXml(def.viewBox || DEFAULT_VIEWBOX) +
    '" width="' +
    escapeXml(size) +
    '" height="' +
    escapeXml(size) +
    '" fill="none" stroke="currentColor" stroke-width="' +
    escapeXml(strokeWidth) +
    '" stroke-linecap="round" stroke-linejoin="round" class="' +
    escapeXml(className) +
    '" ' +
    aria +
    ">" +
    body +
    "</svg>"
  );
}}

if (typeof HTMLElement !== "undefined" && typeof customElements !== "undefined") {{
  if (!customElements.get("fs-icon")) {{
    class FsIconElement extends HTMLElement {{
      static get observedAttributes() {{
        return ["name", "size", "stroke-width", "label"];
      }}

      connectedCallback() {{
        this.render();
      }}

      attributeChangedCallback() {{
        this.render();
      }}

      render() {{
        const name = this.getAttribute("name") || "";
        const size = this.getAttribute("size") || DEFAULT_SIZE;
        const strokeWidth = this.getAttribute("stroke-width") || DEFAULT_STROKE_WIDTH;
        const label = this.getAttribute("label") || "";
        const svg = createIcon(name, {{ size, strokeWidth, label }});
        while (this.firstChild) {{
          this.removeChild(this.firstChild);
        }}
        if (svg) {{
          this.appendChild(svg);
        }}
      }}
    }}
    customElements.define("fs-icon", FsIconElement);
  }}
}}

if (typeof globalThis !== "undefined") {{
  globalThis.FrontendStyleIcons = {{ STYLE, ICONS, createIcon, getIconSvg, listIcons }};
}}
"""


def build_icons(write: bool = True) -> tuple[dict[str, Any], dict[str, list[tuple[str, dict[str, str]]]], list[str]]:
    catalog, elements_map, errors = parse_and_validate_icons()
    if errors:
        return catalog, elements_map, errors
    manifest = build_manifest(catalog)
    sprite_svg = build_sprite_svg(catalog, elements_map)
    fs_icon_js = build_fs_icon_js(catalog, elements_map)

    if write:
        ICONS_MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        ICONS_SPRITE.write_text(sprite_svg, encoding="utf-8")
        ICONS_JS.write_text(fs_icon_js, encoding="utf-8")
    return manifest, elements_map, []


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
    icons_dir = target / "icons"
    css_dir.mkdir(parents=True, exist_ok=True)
    js_dir.mkdir(parents=True, exist_ok=True)
    icons_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(theme_dir / "tokens.css", css_dir / "00_tokens.css")
    shutil.copy2(layout_file, css_dir / "10_layout.css")
    shutil.copy2(CORE_DIR / "components.css", css_dir / "20_components.css")
    shutil.copy2(CORE_DIR / "theme_bridge.js", js_dir / "theme_bridge.js")

    if not ICONS_JS.is_file():
        _, _, icon_errs = build_icons(write=True)
        if icon_errs:
            for err in icon_errs:
                print(err, file=sys.stderr)
            return 1
    shutil.copy2(ICONS_JS, icons_dir / "fs-icon.js")

    html_out = target / "index.html"
    if not html_out.exists() or args.force:
        tpl = STARTER_HTML.read_text(encoding="utf-8")
        rendered = (
            tpl.replace("{{TITLE}}", escape(args.title))
            .replace("{{THEME}}", escape(args.theme))
            .replace("{{LAYOUT}}", escape(args.layout))
        )
        html_out.write_text(rendered, encoding="utf-8")
    print(f"已生成四层解耦前端脚手架（theme={args.theme}, layout={args.layout}）：{target}")
    return 0


def cmd_icons_build(_args: argparse.Namespace) -> int:
    manifest, _, errors = build_icons(write=True)
    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        print(f"图标构建失败：发现 {len(errors)} 处规范错误。", file=sys.stderr)
        return 1
    print(
        f"图标构建完成（style={manifest['style']}, total={manifest['totalIcons']}, "
        f"strokeWidth={manifest['strokeWidth']}）：\n"
        f"  - {ICONS_MANIFEST}\n"
        f"  - {ICONS_SPRITE}\n"
        f"  - {ICONS_JS}"
    )
    return 0


def _load_manifest_for_list() -> dict[str, Any]:
    if ICONS_MANIFEST.is_file():
        return json.loads(ICONS_MANIFEST.read_text(encoding="utf-8"))
    catalog = json.loads(ICONS_CATALOG.read_text(encoding="utf-8"))
    return build_manifest(catalog)


def cmd_icons_list(args: argparse.Namespace) -> int:
    manifest = _load_manifest_for_list()
    cat_ids = [c["id"] for c in manifest["categories"]]
    if args.category and args.category not in cat_ids:
        print(f"错误：未知分类 `{args.category}`，可用：{', '.join(cat_ids)}", file=sys.stderr)
        return 2

    icons = [ic for ic in manifest["icons"] if not args.category or ic["category"] == args.category]
    if args.json:
        out = {
            "style": manifest["style"],
            "strokeWidth": manifest["strokeWidth"],
            "viewBox": manifest["viewBox"],
            "category": args.category or "all",
            "totalIcons": len(icons),
            "icons": icons,
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    cat_map = {c["id"]: c["label"] for c in manifest["categories"]}
    print(f"Style: {manifest['style']} | stroke-width={manifest['strokeWidth']} | viewBox={manifest['viewBox']} | count={len(icons)}")
    grouped: dict[str, list[dict[str, Any]]] = {}
    for ic in icons:
        grouped.setdefault(ic["category"], []).append(ic)
    for cid in cat_ids:
        items = grouped.get(cid)
        if not items:
            continue
        print(f"\n[{cid}] {cat_map.get(cid, cid)} ({len(items)})")
        for ic in items:
            tag = " [nav-icon-only]" if ic.get("navIconOnly") else ""
            print(f"  - {ic['name']:<16} {ic['label']}{tag}")
    return 0


def cmd_icons_gallery(args: argparse.Namespace) -> int:
    if not (ICONS_MANIFEST.is_file() and ICONS_SPRITE.is_file() and ICONS_JS.is_file()):
        manifest, elements_map, errors = build_icons(write=True)
    else:
        catalog, elements_map, errors = parse_and_validate_icons()
        manifest = build_manifest(catalog) if not errors else {}
    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        return 1

    target = Path(args.output).resolve()
    styles_dir = target / "styles"
    icons_dir = target / "icons"
    scripts_dir = target / "scripts"
    styles_dir.mkdir(parents=True, exist_ok=True)
    icons_dir.mkdir(parents=True, exist_ok=True)
    scripts_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(THEMES_DIR / "x-dark" / "tokens.css", styles_dir / "tokens.css")
    shutil.copy2(CORE_DIR / "components.css", styles_dir / "components.css")
    shutil.copy2(GALLERY_TPL_DIR / "gallery.css", styles_dir / "gallery.css")
    shutil.copy2(GALLERY_TPL_DIR / "index.html", target / "index.html")
    shutil.copy2(GALLERY_TPL_DIR / "gallery.js", scripts_dir / "gallery.js")

    shutil.copy2(ICONS_JS, icons_dir / "fs-icon.js")
    shutil.copy2(ICONS_SPRITE, icons_dir / "sprite.svg")
    shutil.copy2(ICONS_MANIFEST, icons_dir / "manifest.json")

    catalog_data = json.loads(ICONS_CATALOG.read_text(encoding="utf-8"))
    bundle = {
        "manifest": manifest,
        "icons": _build_icon_defs_payload(catalog_data, elements_map),
    }
    data_js = (
        "/* 自动生成：图鉴页离线数据载体（无硬编码色值，兼容 file:// 直开） */\n"
        "(function (global) {\n"
        '  "use strict";\n'
        f"  global.__FS_GALLERY_BUNDLE__ = {json.dumps(bundle, ensure_ascii=False)};\n"
        '})(typeof globalThis !== "undefined" ? globalThis : window);\n'
    )
    (scripts_dir / "gallery-data.js").write_text(data_js, encoding="utf-8")

    print(f"已生成 X Dark 离线图标图鉴页（{manifest['totalIcons']} 枚）：{target}")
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

    p_icons = sub.add_parser("icons", help="ChatGPT Minimal 图标库构建、列举与离线图鉴生成")
    icons_sub = p_icons.add_subparsers(dest="icons_cmd", required=True)

    icons_sub.add_parser("build", help="校验 48 枚 SVG 真源并生成 manifest.json / sprite.svg / fs-icon.js").set_defaults(
        func=cmd_icons_build
    )

    p_icons_list = icons_sub.add_parser("list", help="按分类或 JSON 列出全部图标")
    p_icons_list.add_argument("--category", default="", help="按分类 ID 过滤（navigation/actions/media/spatial/interface/status）")
    p_icons_list.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    p_icons_list.set_defaults(func=cmd_icons_list)

    p_icons_gallery = icons_sub.add_parser("gallery", help="生成 X Dark 离线交互式图标图鉴页")
    p_icons_gallery.add_argument("-o", "--output", required=True, help="输出目录路径")
    p_icons_gallery.set_defaults(func=cmd_icons_gallery)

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
