#!/usr/bin/env python3
"""
Dual-state .drawio.svg architecture & diagram generation engine (stdlib only).

Produces a single-source .drawio.svg file containing:
1. High-craft outer SVG 1.1 markup (theme tokens, shadows, rounded orthogonal paths, CJK-safe typography).
2. Embedded HTML-escaped <mxfile> XML in root <svg content="..."> with 1:1 editable mxCells
   compatible with VS Code Draw.io Integration and diagrams.net.
3. Native draw.io <mxlibrary> stencil loader & validator.
4. Built-in dual-state consistency & CJK/ASCII text overflow validator.
"""

from __future__ import annotations

import datetime as _dt
import html
import json
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

SKILL_DIR = Path(__file__).resolve().parent.parent
THEMES_DIR = SKILL_DIR / "assets" / "themes"
STENCILS_DIR = SKILL_DIR / "assets" / "stencils"
EXAMPLES_DIR = SKILL_DIR / "references" / "examples"
TEMPLATES_DIR = SKILL_DIR / "references" / "templates"

EDGE_KIND_ALIASES = {
    "fetch": "async",
    "debt": "danger",
}

SVG_NS = "http://www.w3.org/2000/svg"


def esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text)


# ---------------------------------------------------------------------------
# Text Width Estimation (CJK + ASCII)
# ---------------------------------------------------------------------------

def estimate_text_width(text: str, font_size: float = 12.0, mono: bool = False) -> float:
    """Estimate rendered pixel width for mixed CJK/ASCII strings."""
    if not text:
        return 0.0
    width = 0.0
    narrow_chars = set("ilI1.,:;|!'`/()[]{} ")
    wide_ascii = set("MWQG@%&#")
    for ch in text:
        code = ord(ch)
        if code > 0x2E7F:
            # CJK ideographs, kana, hangul, fullwidth symbols
            width += font_size * 1.02
        elif mono:
            width += font_size * 0.62
        elif ch == " ":
            width += font_size * 0.30
        elif ch in narrow_chars:
            width += font_size * 0.34
        elif ch in wide_ascii:
            width += font_size * 0.80
        elif ch.isupper():
            width += font_size * 0.66
        else:
            width += font_size * 0.56
    return round(width, 1)


# ---------------------------------------------------------------------------
# Theme Registry
# ---------------------------------------------------------------------------

def list_themes() -> list[dict[str, Any]]:
    themes: list[dict[str, Any]] = []
    if not THEMES_DIR.is_dir():
        return themes
    for p in sorted(THEMES_DIR.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        themes.append({
            "name": data.get("name", p.stem),
            "display_name": data.get("display_name", p.stem),
            "mode": data.get("mode", "light"),
            "description": data.get("description", ""),
            "palettes": list(data.get("palettes", {}).keys()),
            "path": str(p),
        })
    return themes


def load_theme(name_or_path: str | Path = "slate-light") -> dict[str, Any]:
    candidate = Path(name_or_path)
    if candidate.is_file():
        return json.loads(candidate.read_text(encoding="utf-8"))
    by_name = THEMES_DIR / f"{name_or_path}.json"
    if by_name.is_file():
        return json.loads(by_name.read_text(encoding="utf-8"))
    available = [t["name"] for t in list_themes()]
    raise FileNotFoundError(f"Theme '{name_or_path}' not found. Available: {available}")


# ---------------------------------------------------------------------------
# Native draw.io <mxlibrary> Stencil Loader & Validator
# ---------------------------------------------------------------------------

def _parse_mx_style(style: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for token in style.split(";"):
        token = token.strip()
        if not token:
            continue
        if "=" in token:
            k, v = token.split("=", 1)
            out[k.strip()] = v.strip()
        else:
            out[token] = "1"
    return out


def _detect_stencil_shape(style_map: dict[str, str]) -> str:
    shape = style_map.get("shape", "")
    if "cylinder" in shape:
        return "cylinder"
    if "hexagon" in shape:
        return "hexagon"
    if shape == "process":
        return "process"
    if "rhombus" in style_map:
        return "rhombus"
    if "swimlane" in style_map:
        return "window"
    return "rect"


def _slug_from_title(title: str) -> str:
    head = title.split("|", 1)[0].strip()
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", head).strip("-").lower()
    return slug or "stencil"


def validate_stencil_library(xml_path: str | Path) -> dict[str, Any]:
    path = Path(xml_path)
    errors: list[str] = []
    items_out: list[dict[str, Any]] = []
    lib_name = path.stem

    if not path.is_file():
        return {"ok": False, "library": lib_name, "path": str(path), "count": 0, "items": [], "errors": [f"File not found: {path}"]}

    try:
        raw = path.read_text(encoding="utf-8")
        root = ET.fromstring(raw)
    except Exception as exc:
        return {"ok": False, "library": lib_name, "path": str(path), "count": 0, "items": [], "errors": [f"Invalid XML: {exc}"]}

    if root.tag != "mxlibrary":
        errors.append(f"Root tag must be <mxlibrary>, got <{root.tag}>")
        return {"ok": False, "library": lib_name, "path": str(path), "count": 0, "items": [], "errors": errors}

    try:
        entries = json.loads((root.text or "").strip())
    except Exception as exc:
        errors.append(f"Invalid JSON payload inside <mxlibrary>: {exc}")
        return {"ok": False, "library": lib_name, "path": str(path), "count": 0, "items": [], "errors": errors}

    if not isinstance(entries, list) or not entries:
        errors.append("<mxlibrary> JSON payload must be a non-empty array")
        return {"ok": False, "library": lib_name, "path": str(path), "count": 0, "items": [], "errors": errors}

    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(f"Entry #{idx} is not an object")
            continue
        missing = [k for k in ("xml", "w", "h", "aspect", "title") if k not in entry]
        if missing:
            errors.append(f"Entry #{idx} missing required keys: {missing}")
            continue
        try:
            g_root = ET.fromstring(entry["xml"])
        except Exception as exc:
            errors.append(f"Entry #{idx} ({entry.get('title')}) has invalid mxGraphModel XML: {exc}")
            continue
        if g_root.tag != "mxGraphModel":
            errors.append(f"Entry #{idx} root must be <mxGraphModel>, got <{g_root.tag}>")
            continue
        cells = g_root.findall(".//mxCell")
        vertices = [c for c in cells if c.attrib.get("vertex") == "1"]
        if not vertices:
            errors.append(f"Entry #{idx} ({entry.get('title')}) has no vertex mxCell")
            continue
        primary = vertices[0]
        style_str = primary.attrib.get("style", "")
        style_map = _parse_mx_style(style_str)
        raw_value = primary.attrib.get("value", "")
        slug = _slug_from_title(entry["title"])
        items_out.append({
            "library": lib_name,
            "slug": slug,
            "full_id": f"{lib_name}/{slug}",
            "title": entry["title"],
            "w": float(entry["w"]),
            "h": float(entry["h"]),
            "aspect": entry["aspect"],
            "xml": entry["xml"],
            "value": raw_value,
            "plain_value": _strip_html(raw_value.replace("<br>", "\n")),
            "style": style_str,
            "style_map": style_map,
            "shape": _detect_stencil_shape(style_map),
        })

    return {
        "ok": len(errors) == 0,
        "library": lib_name,
        "path": str(path),
        "count": len(items_out),
        "items": items_out,
        "errors": errors,
    }


def load_stencils(name: str | None = None) -> dict[str, dict[str, Any]]:
    """Load stencils from one library (e.g. 'infra') or all libraries in assets/stencils/."""
    index: dict[str, dict[str, Any]] = {}
    if not STENCILS_DIR.is_dir():
        return index
    files = [STENCILS_DIR / f"{name}.xml"] if name else sorted(STENCILS_DIR.glob("*.xml"))
    for fp in files:
        res = validate_stencil_library(fp)
        for item in res["items"]:
            index[item["full_id"]] = item
            if item["slug"] not in index:
                index[item["slug"]] = item
    return index


def list_stencils(name: str | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not STENCILS_DIR.is_dir():
        return out
    files = [STENCILS_DIR / f"{name}.xml"] if name else sorted(STENCILS_DIR.glob("*.xml"))
    for fp in files:
        res = validate_stencil_library(fp)
        out.extend(res["items"])
    return out


# ---------------------------------------------------------------------------
# Diagram Data Models
# ---------------------------------------------------------------------------

@dataclass
class Node:
    id: str
    kind: str  # swimlane | group | card | pill | badge | fault_wall | stencil | legend
    x: float
    y: float
    w: float
    h: float
    title: str = ""
    subtitle: str = ""
    lines: list[str] = field(default_factory=list)
    parent: str = "1"
    palette: str = "neutral"
    fill: str = ""
    stroke: str = ""
    stroke_width: float = 1.6
    dashed: bool = False
    rx: Optional[float] = None
    header_fill: str = ""
    header_text: str = ""
    title_color: str = ""
    text_color: str = ""
    sub_color: str = ""
    header_style: str = "pill"  # pill | bar
    header_width: Optional[float] = None
    accent_stripe: bool = False
    status_tag: str = ""
    status_palette: Optional[str] = None
    badge_text: str = ""
    badge_palette: str = "danger"
    mono_title: bool = False
    mono_body: bool = False
    title_size: float = 13.0
    body_size: float = 11.0
    align: str = "left"  # left | center
    fill_mode: str = "card"  # card | tint | solid
    shape: str = "rect"  # rect | cylinder | hexagon | process | rhombus | window
    stencil_style: str = ""
    icon_glyph: str = ""
    legend_items: list[dict[str, Any]] = field(default_factory=list)
    right_note: str = ""


@dataclass
class Edge:
    id: str
    source: Optional[str]
    target: Optional[str]
    points: list[tuple[float, float]]
    kind: str = "solid"  # solid | subtle | async | danger | success | wall
    label: str = ""
    label_pos: Optional[tuple[float, float]] = None
    label_w: float = 0.0
    arrow_end: bool = True
    arrow_start: bool = False
    stroke_override: str = ""
    stroke_width_override: Optional[float] = None
    dash_override: Optional[str] = None
    curved_radius: float = 7.0


@dataclass
class CornerBadge:
    badge_text: str
    lines: list[str]
    palette: str = "danger"
    width: Optional[float] = None


# ---------------------------------------------------------------------------
# Orthogonal Geometry Helpers
# ---------------------------------------------------------------------------

def rounded_ortho_path(pts: list[tuple[float, float]], r: float = 7.0) -> str:
    if len(pts) < 2:
        return ""
    if len(pts) == 2:
        return f"M {pts[0][0]:.1f} {pts[0][1]:.1f} L {pts[1][0]:.1f} {pts[1][1]:.1f}"
    d = [f"M {pts[0][0]:.1f} {pts[0][1]:.1f}"]
    for i in range(1, len(pts) - 1):
        p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
        v1x, v1y = p1[0] - p0[0], p1[1] - p0[1]
        v2x, v2y = p2[0] - p1[0], p2[1] - p1[1]
        len1 = math.hypot(v1x, v1y)
        len2 = math.hypot(v2x, v2y)
        if len1 < 1e-3 or len2 < 1e-3:
            d.append(f"L {p1[0]:.1f} {p1[1]:.1f}")
            continue
        cr = min(r, len1 * 0.45, len2 * 0.45)
        ax, ay = p1[0] - (v1x / len1) * cr, p1[1] - (v1y / len1) * cr
        bx, by = p1[0] + (v2x / len2) * cr, p1[1] + (v2y / len2) * cr
        d.append(f"L {ax:.1f} {ay:.1f} Q {p1[0]:.1f} {p1[1]:.1f} {bx:.1f} {by:.1f}")
    d.append(f"L {pts[-1][0]:.1f} {pts[-1][1]:.1f}")
    return " ".join(d)


def _anchor_point(node: Node, side: str) -> tuple[float, float]:
    cx = node.x + node.w / 2.0
    cy = node.y + node.h / 2.0
    if side == "top":
        return (cx, node.y)
    if side == "bottom":
        return (cx, node.y + node.h)
    if side == "left":
        return (node.x, cy)
    if side == "right":
        return (node.x + node.w, cy)
    return (cx, cy)


def _polyline_midpoint(pts: list[tuple[float, float]]) -> tuple[float, float]:
    if not pts:
        return (0.0, 0.0)
    if len(pts) == 1:
        return pts[0]
    segs: list[tuple[float, tuple[float, float], tuple[float, float]]] = []
    total = 0.0
    for a, b in zip(pts, pts[1:]):
        seg_len = math.hypot(b[0] - a[0], b[1] - a[1])
        segs.append((seg_len, a, b))
        total += seg_len
    if total < 1e-3:
        return pts[0]
    half = total / 2.0
    acc = 0.0
    for seg_len, a, b in segs:
        if acc + seg_len >= half and seg_len > 1e-3:
            t = (half - acc) / seg_len
            return (round(a[0] + (b[0] - a[0]) * t, 1), round(a[1] + (b[1] - a[1]) * t, 1))
        acc += seg_len
    return pts[-1]


# ---------------------------------------------------------------------------
# Core Diagram Builder
# ---------------------------------------------------------------------------

class Diagram:
    """High-level builder for dual-state .drawio.svg diagrams."""

    def __init__(
        self,
        width: int = 1600,
        height: int = 1000,
        title: str = "",
        subtitle: str = "",
        theme: str | Path = "slate-light",
        page_name: str = "Architecture",
        corner_badge: Optional[CornerBadge | dict[str, Any]] = None,
        show_accent_bar: bool = True,
        title_x: float = 46.0,
        font_variant: str = "sans",
    ) -> None:
        self.width = int(width)
        self.height = int(height)
        self.title = title
        self.subtitle = subtitle
        self.theme_data = load_theme(theme)
        self.theme_name = self.theme_data.get("name", str(theme))
        self.page_name = page_name
        self.show_accent_bar = show_accent_bar
        self.title_x = float(title_x)
        self.font_variant = font_variant  # sans | serif

        if isinstance(corner_badge, dict):
            self.corner_badge: Optional[CornerBadge] = CornerBadge(
                badge_text=corner_badge.get("badge_text", ""),
                lines=list(corner_badge.get("lines", [])),
                palette=corner_badge.get("palette", "danger"),
                width=corner_badge.get("width"),
            )
        else:
            self.corner_badge = corner_badge

        self.nodes: list[Node] = []
        self.node_map: dict[str, Node] = {}
        self.edges: list[Edge] = []
        self._stencil_cache: Optional[dict[str, dict[str, Any]]] = None

    def _palette(self, name: str) -> dict[str, str]:
        palettes = self.theme_data["palettes"]
        return palettes.get(name, palettes["neutral"])

    def _edge_style(self, kind: str) -> dict[str, Any]:
        norm = EDGE_KIND_ALIASES.get(kind, kind)
        edges = self.theme_data["edges"]
        return edges.get(norm, edges["solid"])

    def _font(self, mono: bool = False) -> str:
        fonts = self.theme_data["fonts"]
        if mono:
            return fonts["mono"]
        if self.font_variant == "serif" and "serif" in fonts:
            return fonts["serif"]
        return fonts["sans"]

    def _register_node(self, node: Node) -> Node:
        if node.id in self.node_map:
            raise ValueError(f"Duplicate node id: '{node.id}'")
        self.nodes.append(node)
        self.node_map[node.id] = node
        return node

    def _apply_palette_defaults(self, node: Node) -> Node:
        pal = self._palette(node.palette)
        radii = self.theme_data["radii"]
        if node.rx is None:
            if node.kind == "swimlane":
                node.rx = float(radii["lane"])
            elif node.kind == "group":
                node.rx = float(radii["group"])
            elif node.kind == "pill":
                node.rx = round(node.h / 2.0, 1)
            elif node.kind == "badge":
                node.rx = float(radii["badge"])
            else:
                node.rx = float(radii["card"])

        if not node.fill:
            if node.kind in ("swimlane", "group"):
                node.fill = pal["fill"]
            elif node.kind in ("badge",) or node.fill_mode == "solid":
                node.fill = pal["header_fill"]
            elif node.fill_mode == "tint" or node.kind == "fault_wall":
                node.fill = pal["fill"]
            else:
                node.fill = pal["card_fill"]

        if not node.stroke:
            if node.kind in ("badge",) or node.fill_mode == "solid":
                node.stroke = pal["header_fill"]
            elif node.kind == "card" and not node.dashed:
                node.stroke = pal.get("stroke_soft", pal["stroke"])
            else:
                node.stroke = pal["stroke"]

        if not node.header_fill:
            node.header_fill = pal["header_fill"]
        if not node.header_text:
            node.header_text = pal["header_text"]
        if not node.title_color:
            if node.kind == "badge" or node.fill_mode == "solid":
                node.title_color = pal["header_text"]
            else:
                node.title_color = pal["title"]
        if not node.text_color:
            node.text_color = pal["text"]
        if not node.sub_color:
            node.sub_color = pal["muted"]
        return node

    # --- High-level component primitives ---

    def add_swimlane(
        self,
        id: str,
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        subtitle: str = "",
        palette: str = "indigo",
        parent: str = "1",
        header_style: str = "pill",
        header_width: Optional[float] = None,
        dashed: bool = False,
        stroke_width: float = 1.8,
        badge_text: str = "",
        badge_palette: str = "danger",
        **overrides: Any,
    ) -> Node:
        node = Node(
            id=id,
            kind="swimlane",
            x=float(x),
            y=float(y),
            w=float(w),
            h=float(h),
            title=title,
            subtitle=subtitle,
            parent=parent,
            palette=palette,
            header_style=header_style,
            header_width=header_width,
            dashed=dashed,
            stroke_width=stroke_width,
            badge_text=badge_text,
            badge_palette=badge_palette,
            title_size=12.5,
            body_size=11.5,
            **overrides,
        )
        return self._register_node(self._apply_palette_defaults(node))

    def add_group(
        self,
        id: str,
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        subtitle: str = "",
        palette: str = "slate",
        parent: str = "1",
        dashed: bool = False,
        stroke_width: float = 1.6,
        badge_text: str = "",
        badge_palette: str = "danger",
        **overrides: Any,
    ) -> Node:
        node = Node(
            id=id,
            kind="group",
            x=float(x),
            y=float(y),
            w=float(w),
            h=float(h),
            title=title,
            subtitle=subtitle,
            parent=parent,
            palette=palette,
            dashed=dashed,
            stroke_width=stroke_width,
            badge_text=badge_text,
            badge_palette=badge_palette,
            title_size=12.5,
            body_size=10.8,
            **overrides,
        )
        return self._register_node(self._apply_palette_defaults(node))

    def add_card(
        self,
        id: str,
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        lines: Optional[list[str]] = None,
        subtitle: str = "",
        subtitle2: str = "",
        palette: str = "neutral",
        parent: str = "1",
        dashed: bool = False,
        stroke_width: float = 1.6,
        accent_stripe: bool = False,
        status_tag: str = "",
        status_palette: Optional[str] = None,
        badge_text: str = "",
        badge_palette: str = "danger",
        mono_title: bool = False,
        mono_body: bool = False,
        title_size: float = 13.0,
        body_size: float = 11.0,
        align: str = "left",
        fill_mode: str = "card",
        **overrides: Any,
    ) -> Node:
        merged_lines: list[str] = []
        if subtitle:
            merged_lines.append(subtitle)
        if subtitle2:
            merged_lines.append(subtitle2)
        if lines:
            merged_lines.extend(lines)
        node = Node(
            id=id,
            kind="card",
            x=float(x),
            y=float(y),
            w=float(w),
            h=float(h),
            title=title,
            lines=merged_lines,
            parent=parent,
            palette=palette,
            dashed=dashed,
            stroke_width=stroke_width,
            accent_stripe=accent_stripe,
            status_tag=status_tag,
            status_palette=status_palette,
            badge_text=badge_text,
            badge_palette=badge_palette,
            mono_title=mono_title,
            mono_body=mono_body,
            title_size=title_size,
            body_size=body_size,
            align=align,
            fill_mode=fill_mode,
            **overrides,
        )
        return self._register_node(self._apply_palette_defaults(node))

    def add_pill(
        self,
        id: str,
        x: float,
        y: float,
        w: float,
        h: float,
        text: str,
        palette: str = "blue",
        parent: str = "1",
        solid: bool = False,
        mono: bool = False,
        font_size: float = 11.0,
        **overrides: Any,
    ) -> Node:
        node = Node(
            id=id,
            kind="pill",
            x=float(x),
            y=float(y),
            w=float(w),
            h=float(h),
            title=text,
            parent=parent,
            palette=palette,
            stroke_width=1.3,
            mono_title=mono,
            title_size=font_size,
            align="center",
            fill_mode="solid" if solid else "tint",
            **overrides,
        )
        return self._register_node(self._apply_palette_defaults(node))

    def add_badge(
        self,
        id: str,
        x: float,
        y: float,
        w: float,
        h: float,
        text: str,
        palette: str = "danger",
        parent: str = "1",
        font_size: float = 11.0,
        **overrides: Any,
    ) -> Node:
        node = Node(
            id=id,
            kind="badge",
            x=float(x),
            y=float(y),
            w=float(w),
            h=float(h),
            title=text,
            parent=parent,
            palette=palette,
            stroke_width=1.2,
            title_size=font_size,
            align="center",
            fill_mode="solid",
            **overrides,
        )
        return self._register_node(self._apply_palette_defaults(node))

    def add_fault_wall(
        self,
        id: str,
        x: float,
        y: float,
        h: float,
        w: float = 100.0,
        title: str = "零共享",
        lines: Optional[list[str]] = None,
        badge_text: str = "",
        top_y: Optional[float] = None,
        bottom_y: Optional[float] = None,
        palette: str = "danger",
        parent: str = "1",
        icon_glyph: str = "✕",
    ) -> Node:
        """Add a vertical red fault/isolation wall with a centered alert card."""
        card_lines = list(lines) if lines else ["架构断层", "不可直连"]
        node = Node(
            id=id,
            kind="fault_wall",
            x=float(x),
            y=float(y),
            w=float(w),
            h=float(h),
            title=title,
            lines=card_lines,
            parent=parent,
            palette=palette,
            dashed=True,
            stroke_width=2.2,
            badge_text=badge_text,
            badge_palette=palette,
            align="center",
            fill_mode="tint",
            title_size=13.0,
            body_size=10.5,
            icon_glyph=icon_glyph,
        )
        self._register_node(self._apply_palette_defaults(node))

        cx = round(node.x + node.w / 2.0, 1)
        if top_y is not None and top_y < node.y - 4:
            self.add_edge(
                id=f"{id}_wall_top",
                points=[(cx, float(top_y)), (cx, node.y)],
                kind="wall",
                arrow_end=False,
            )
        if bottom_y is not None and bottom_y > node.y + node.h + 4:
            self.add_edge(
                id=f"{id}_wall_bot",
                points=[(cx, node.y + node.h), (cx, float(bottom_y))],
                kind="wall",
                arrow_end=False,
            )
        return node

    def add_stencil(
        self,
        id: str,
        stencil_name: str,
        x: float,
        y: float,
        w: Optional[float] = None,
        h: Optional[float] = None,
        title: Optional[str] = None,
        lines: Optional[list[str]] = None,
        subtitle: str = "",
        palette: Optional[str] = None,
        parent: str = "1",
        mono_title: bool = False,
        title_size: float = 12.5,
        body_size: float = 10.5,
        **overrides: Any,
    ) -> Node:
        """Instantiate a stencil from assets/stencils/*.xml with theme-aware styling."""
        if self._stencil_cache is None:
            self._stencil_cache = load_stencils()
        st = self._stencil_cache.get(stencil_name)
        if st is None:
            available = sorted({v["full_id"] for v in self._stencil_cache.values()})
            raise KeyError(f"Stencil '{stencil_name}' not found. Available: {available}")

        smap = st["style_map"]
        use_w = float(w if w is not None else st["w"])
        use_h = float(h if h is not None else st["h"])

        plain_parts = [ln.strip() for ln in st["plain_value"].splitlines() if ln.strip()]
        use_title = title if title is not None else (plain_parts[0] if plain_parts else st["slug"])
        merged_lines: list[str] = []
        if subtitle:
            merged_lines.append(subtitle)
        if lines is not None:
            merged_lines.extend(lines)
        elif title is None and not subtitle and len(plain_parts) > 1:
            merged_lines.extend(plain_parts[1:])

        dashed = smap.get("dashed") == "1"
        stroke_width = float(smap.get("strokeWidth", 1.8))

        # If caller explicitly supplies a palette OR theme is dark/print, map through theme palette.
        if palette is not None:
            use_palette = palette
            explicit_fill = overrides.pop("fill", "")
            explicit_stroke = overrides.pop("stroke", "")
            explicit_title_color = overrides.pop("title_color", "")
        elif self.theme_data.get("mode") in ("dark", "print"):
            use_palette = "slate"
            explicit_fill = overrides.pop("fill", "")
            explicit_stroke = overrides.pop("stroke", "")
            explicit_title_color = overrides.pop("title_color", "")
        else:
            use_palette = "neutral"
            explicit_fill = overrides.pop("fill", smap.get("fillColor", ""))
            explicit_stroke = overrides.pop("stroke", smap.get("strokeColor", ""))
            explicit_title_color = overrides.pop("title_color", smap.get("fontColor", ""))

        node = Node(
            id=id,
            kind="stencil",
            x=float(x),
            y=float(y),
            w=use_w,
            h=use_h,
            title=use_title,
            lines=merged_lines,
            parent=parent,
            palette=use_palette,
            fill=explicit_fill,
            stroke=explicit_stroke,
            title_color=explicit_title_color,
            dashed=dashed,
            stroke_width=stroke_width,
            mono_title=mono_title or ("monospace" in smap.get("fontFamily", "")),
            title_size=title_size,
            body_size=body_size,
            align="center" if st["shape"] in ("cylinder", "hexagon", "rhombus", "process") else "left",
            fill_mode="tint" if st["shape"] != "rect" else "card",
            shape=st["shape"],
            stencil_style=st["style"],
            **overrides,
        )
        return self._register_node(self._apply_palette_defaults(node))

    def add_edge(
        self,
        id: str,
        source: Optional[str] = None,
        target: Optional[str] = None,
        points: Optional[list[tuple[float, float]]] = None,
        waypoints: Optional[list[tuple[float, float]]] = None,
        kind: str = "solid",
        label: str = "",
        label_pos: Optional[tuple[float, float]] = None,
        label_w: float = 0.0,
        arrow_end: bool = True,
        arrow_start: bool = False,
        source_side: Optional[str] = None,
        target_side: Optional[str] = None,
        stroke_override: str = "",
        stroke_width_override: Optional[float] = None,
        dash_override: Optional[str] = None,
        curved_radius: float = 7.0,
    ) -> Edge:
        norm_kind = EDGE_KIND_ALIASES.get(kind, kind)
        pts: list[tuple[float, float]] = []

        if points is not None:
            pts = [(float(px), float(py)) for px, py in points]
        else:
            if not source or not target:
                raise ValueError(f"Edge '{id}' requires either 'points' or both 'source' and 'target'.")
            if source not in self.node_map or target not in self.node_map:
                raise KeyError(f"Edge '{id}' references unknown node: source={source}, target={target}")
            src_node = self.node_map[source]
            tgt_node = self.node_map[target]
            scx, scy = src_node.x + src_node.w / 2.0, src_node.y + src_node.h / 2.0
            tcx, tcy = tgt_node.x + tgt_node.w / 2.0, tgt_node.y + tgt_node.h / 2.0
            dx, dy = tcx - scx, tcy - scy

            s_side = source_side
            t_side = target_side
            if s_side is None or t_side is None:
                if abs(dx) >= abs(dy):
                    s_side = s_side or ("right" if dx >= 0 else "left")
                    t_side = t_side or ("left" if dx >= 0 else "right")
                else:
                    s_side = s_side or ("bottom" if dy >= 0 else "top")
                    t_side = t_side or ("top" if dy >= 0 else "bottom")

            p_start = _anchor_point(src_node, s_side)
            p_end = _anchor_point(tgt_node, t_side)
            if waypoints:
                pts = [p_start, *[(float(wx), float(wy)) for wx, wy in waypoints], p_end]
            else:
                if s_side in ("left", "right") and t_side in ("left", "right"):
                    if abs(p_start[1] - p_end[1]) < 1.0:
                        pts = [p_start, p_end]
                    else:
                        mx = round((p_start[0] + p_end[0]) / 2.0, 1)
                        pts = [p_start, (mx, p_start[1]), (mx, p_end[1]), p_end]
                elif s_side in ("top", "bottom") and t_side in ("top", "bottom"):
                    if abs(p_start[0] - p_end[0]) < 1.0:
                        pts = [p_start, p_end]
                    else:
                        my = round((p_start[1] + p_end[1]) / 2.0, 1)
                        pts = [p_start, (p_start[0], my), (p_end[0], my), p_end]
                elif s_side in ("left", "right"):
                    pts = [p_start, (p_end[0], p_start[1]), p_end]
                else:
                    pts = [p_start, (p_start[0], p_end[1]), p_end]

        use_label_pos = label_pos
        if label and use_label_pos is None and pts:
            use_label_pos = _polyline_midpoint(pts)

        edge = Edge(
            id=id,
            source=source,
            target=target,
            points=pts,
            kind=norm_kind,
            label=label,
            label_pos=use_label_pos,
            label_w=float(label_w),
            arrow_end=arrow_end,
            arrow_start=arrow_start,
            stroke_override=stroke_override,
            stroke_width_override=stroke_width_override,
            dash_override=dash_override,
            curved_radius=curved_radius,
        )
        self.edges.append(edge)
        return edge

    def add_legend(
        self,
        items: list[dict[str, Any]],
        x: float = 46.0,
        y: Optional[float] = None,
        w: Optional[float] = None,
        h: float = 48.0,
        title: str = "图例说明",
        right_note: str = ".drawio.svg · Draw.io Editable",
        id: str = "legend_bar",
    ) -> Node:
        use_y = float(y if y is not None else self.height - h - 20)
        use_w = float(w if w is not None else self.width - 2 * x)
        canvas = self.theme_data["canvas"]
        node = Node(
            id=id,
            kind="legend",
            x=float(x),
            y=use_y,
            w=use_w,
            h=float(h),
            title=title,
            fill=canvas["legend_fill"],
            stroke=canvas["border_color"],
            stroke_width=1.3,
            rx=float(self.theme_data["radii"]["card"]),
            title_color=canvas["title_color"],
            text_color=canvas["legend_text"],
            sub_color=canvas["legend_muted"],
            legend_items=list(items),
            right_note=right_note,
        )
        return self._register_node(node)

    # --- Overflow Checker ---

    def check_overflows(self, tolerance_px: float = 8.0) -> list[dict[str, Any]]:
        """Check estimated CJK/ASCII text widths against node inner widths."""
        warnings: list[dict[str, Any]] = []
        for n in self.nodes:
            if n.kind in ("legend",):
                continue
            pad_x = 16.0 if n.align == "center" else (24.0 if n.accent_stripe else 20.0)
            if n.shape == "rhombus":
                avail_w = n.w * 0.68
            elif n.shape == "hexagon":
                avail_w = n.w - 36.0
            else:
                avail_w = max(20.0, n.w - pad_x)

            if n.kind == "swimlane":
                # Check title + subtitle row fit inside swimlane width
                bw = n.header_width or max(116.0, estimate_text_width(n.title, n.title_size, False) + 28.0)
                sub_w = estimate_text_width(n.subtitle, n.body_size, True) if n.subtitle else 0.0
                total_hdr = 14.0 + bw + (12.0 + sub_w if sub_w else 0.0) + 14.0
                if total_hdr > n.w + tolerance_px:
                    warnings.append({
                        "id": n.id,
                        "field": "header",
                        "text": f"{n.title} {n.subtitle}".strip(),
                        "estimated_px": round(total_hdr, 1),
                        "available_px": round(n.w, 1),
                        "reason": "swimlane header exceeds container width",
                    })
                continue

            if n.title:
                tw = estimate_text_width(n.title, n.title_size, n.mono_title)
                if n.status_tag and n.kind == "card":
                    tag_w = estimate_text_width(n.status_tag, 10.0, False) + 18.0
                    tw += tag_w + 8.0
                if tw > avail_w + tolerance_px:
                    warnings.append({
                        "id": n.id,
                        "field": "title",
                        "text": n.title,
                        "estimated_px": round(tw, 1),
                        "available_px": round(avail_w, 1),
                        "reason": "title text may overflow box width",
                    })

            if n.subtitle and n.kind == "group":
                sw = estimate_text_width(n.subtitle, n.body_size, False)
                if sw > avail_w + tolerance_px:
                    warnings.append({
                        "id": n.id,
                        "field": "subtitle",
                        "text": n.subtitle,
                        "estimated_px": round(sw, 1),
                        "available_px": round(avail_w, 1),
                        "reason": "group subtitle may overflow container width",
                    })

            for idx, ln in enumerate(n.lines):
                if not ln:
                    continue
                sz = n.body_size if idx == 0 else max(9.5, n.body_size - 0.5)
                lw = estimate_text_width(ln, sz, n.mono_body)
                if lw > avail_w + tolerance_px:
                    warnings.append({
                        "id": n.id,
                        "field": f"line[{idx}]",
                        "text": ln,
                        "estimated_px": round(lw, 1),
                        "available_px": round(avail_w, 1),
                        "reason": "body line may overflow box width",
                    })
        return warnings

    # --- Embedded <mxfile> XML Generator ---

    def build_mxfile_xml(self) -> str:
        ts = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        canvas = self.theme_data["canvas"]
        page_id = re.sub(r"[^a-zA-Z0-9_-]+", "-", self.page_name.lower()).strip("-") or "diagram-1"

        lines: list[str] = [
            f'<mxfile host="app.diagrams.net" modified="{ts}" agent="Antigravity-drawio" version="24.7.17" type="device">',
            f'  <diagram id="{esc(page_id)}" name="{esc(self.page_name)}">',
            f'    <mxGraphModel dx="{self.width}" dy="{self.height}" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="{self.width}" pageHeight="{self.height}" background="{canvas["bg"]}" math="0" shadow="0">',
            "      <root>",
            '        <mxCell id="0"/>',
            '        <mxCell id="1" parent="0"/>',
        ]

        if self.title or self.subtitle:
            t_parts: list[str] = []
            if self.title:
                t_parts.append(f'<b style="font-size:20px;color:{canvas["title_color"]};">{html.escape(self.title)}</b>')
            if self.subtitle:
                t_parts.append(f'<font style="font-size:12px;color:{canvas["subtitle_color"]};">{html.escape(self.subtitle)}</font>')
            t_val = esc("<br>".join(t_parts))
            lines.append(
                f'        <mxCell id="title_banner" value="{t_val}" '
                f'style="text;html=1;align=left;verticalAlign=middle;whiteSpace=wrap;rounded=0;fillColor=none;strokeColor=none;fontColor={canvas["title_color"]};" '
                f'vertex="1" parent="1">'
                f'<mxGeometry x="{self.title_x}" y="16" width="{min(1080, self.width - 120)}" height="56" as="geometry"/></mxCell>'
            )

        if self.corner_badge:
            cb = self.corner_badge
            cpal = self._palette(cb.palette)
            cb_w = cb.width or max(320.0, max((estimate_text_width(ln, 11.5) for ln in cb.lines), default=180.0) + 120.0)
            cb_x = round(self.width - 46.0 - cb_w, 1)
            cb_val = esc(f"<b>[{html.escape(cb.badge_text)}]</b> " + "<br>".join(html.escape(l) for l in cb.lines))
            lines.append(
                f'        <mxCell id="corner_badge" value="{cb_val}" '
                f'style="rounded=1;whiteSpace=wrap;html=1;align=left;spacingLeft=10;fillColor={cpal["fill"]};strokeColor={cpal["stroke"]};strokeWidth=1.3;fontColor={cpal["title"]};" '
                f'vertex="1" parent="1">'
                f'<mxGeometry x="{cb_x}" y="20" width="{round(cb_w, 1)}" height="48" as="geometry"/></mxCell>'
            )

        for n in self.nodes:
            if n.parent != "1" and n.parent in self.node_map:
                p = self.node_map[n.parent]
                rx = round(n.x - p.x, 1)
                ry = round(n.y - p.y, 1)
            else:
                rx, ry = round(n.x, 1), round(n.y, 1)

            dash_str = "dashed=1;dashPattern=6 4;" if n.dashed else ""

            if n.kind == "swimlane":
                val_html = f"<b>{html.escape(n.title)}</b>"
                if n.subtitle:
                    val_html += f"  <font style='font-size:11px;color:{n.sub_color};'>{html.escape(n.subtitle)}</font>"
                if n.badge_text:
                    bpal = self._palette(n.badge_palette)
                    val_html += f"  <font style='font-size:10px;color:{bpal['header_fill']};'>[{html.escape(n.badge_text)}]</font>"
                style = (
                    f"swimlane;html=1;whiteSpace=wrap;rounded=1;arcSize=8;startSize=36;"
                    f"fillColor={n.header_fill if n.header_style == 'bar' else n.fill};"
                    f"swimlaneFillColor={n.fill};strokeColor={n.stroke};strokeWidth={n.stroke_width};{dash_str}"
                    f"fontColor={n.header_text if n.header_style == 'bar' else n.title_color};"
                    f"align=left;spacingLeft=12;container=1;collapsible=0;"
                )
                val = esc(val_html)
            elif n.kind == "group":
                parts = [f"<b>{html.escape(n.title)}</b>"]
                if n.subtitle:
                    parts.append(f'<font style="font-size:11px;color:{n.sub_color};">{html.escape(n.subtitle)}</font>')
                if n.badge_text:
                    bpal = self._palette(n.badge_palette)
                    parts.append(f'<font style="font-size:10px;color:{bpal["header_fill"]};">[{html.escape(n.badge_text)}]</font>')
                style = (
                    f"rounded=1;whiteSpace=wrap;html=1;verticalAlign=top;align=left;spacingTop=6;spacingLeft=10;"
                    f"fillColor={n.fill};strokeColor={n.stroke};strokeWidth={n.stroke_width};{dash_str}"
                    f"fontColor={n.title_color};container=1;collapsible=0;"
                )
                val = esc("<br>".join(parts))
            elif n.kind == "legend":
                item_str = "    ".join(it.get("label", "") for it in n.legend_items)
                val = esc(f"{n.title}:  {item_str}")
                style = (
                    f"rounded=1;whiteSpace=wrap;html=1;fillColor={n.fill};strokeColor={n.stroke};"
                    f"strokeWidth={n.stroke_width};fontColor={n.text_color};fontSize=12;align=left;spacingLeft=14;"
                )
            else:
                parts = []
                if n.kind == "fault_wall" and n.icon_glyph:
                    parts.append(f"<b>{html.escape(n.icon_glyph)} {html.escape(n.title)}</b>")
                else:
                    parts.append(f"<b>{html.escape(n.title)}</b>")
                if n.status_tag:
                    parts[0] += f' <font style="font-size:10px;">[{html.escape(n.status_tag)}]</font>'
                for idx, ln in enumerate(n.lines):
                    fs = n.body_size if idx == 0 else max(9.5, n.body_size - 0.5)
                    parts.append(f'<font style="font-size:{fs}px;color:{n.text_color};">{html.escape(ln)}</font>')
                if n.badge_text:
                    bpal = self._palette(n.badge_palette)
                    parts.append(f'<font style="font-size:10px;color:{bpal["header_fill"]};">[{html.escape(n.badge_text)}]</font>')
                val = esc("<br>".join(parts))

                shape_prefix = ""
                if n.shape == "cylinder":
                    shape_prefix = "shape=cylinder3;boundedLbl=1;backgroundOutline=1;size=12;"
                elif n.shape == "hexagon":
                    shape_prefix = "shape=hexagon;perimeter=hexagonPerimeter2;fixedSize=1;size=14;"
                elif n.shape == "process":
                    shape_prefix = "shape=process;backgroundOutline=1;size=0.1;"
                elif n.shape == "rhombus":
                    shape_prefix = "rhombus;"
                elif n.shape == "window":
                    shape_prefix = "swimlane;rounded=1;arcSize=10;startSize=26;"
                elif n.kind in ("pill", "badge"):
                    shape_prefix = "rounded=1;arcSize=50;"
                else:
                    shape_prefix = "rounded=1;"

                align_str = f"align={n.align};" + ("spacingLeft=10;" if n.align == "left" else "")
                style = (
                    f"{shape_prefix}whiteSpace=wrap;html=1;{align_str}verticalAlign=middle;"
                    f"fillColor={n.fill};strokeColor={n.stroke};strokeWidth={n.stroke_width};{dash_str}"
                    f"fontColor={n.title_color};"
                )

            lines.append(
                f'        <mxCell id="{esc(n.id)}" value="{val}" style="{style}" vertex="1" parent="{esc(n.parent)}">'
                f'<mxGeometry x="{rx}" y="{ry}" width="{round(n.w, 1)}" height="{round(n.h, 1)}" as="geometry"/></mxCell>'
            )

        for e in self.edges:
            es = self._edge_style(e.kind)
            stroke = e.stroke_override or es["stroke"]
            sw = e.stroke_width_override if e.stroke_width_override is not None else es["stroke_width"]
            dash_val = e.dash_override if e.dash_override is not None else es["dash"]
            dash_mx = f"dashed=1;dashPattern={dash_val};" if dash_val else ""
            end_arrow = "classic" if (e.arrow_end and e.kind != "wall") else "none"
            start_arrow = "classic" if e.arrow_start else "none"

            style = (
                f"edgeStyle=orthogonalEdgeStyle;rounded=1;orthogonalLoop=1;jettySize=auto;html=1;"
                f"strokeColor={stroke};strokeWidth={sw};{dash_mx}"
                f"startArrow={start_arrow};startFill={1 if e.arrow_start else 0};"
                f"endArrow={end_arrow};endFill={1 if end_arrow != 'none' else 0};"
                f"fontColor={es['label_text']};labelBackgroundColor={es['label_bg']};"
            )
            src_attr = f' source="{esc(e.source)}"' if e.source else ""
            tgt_attr = f' target="{esc(e.target)}"' if e.target else ""
            val_attr = esc(e.label)

            geom_parts: list[str] = []
            if not e.source and e.points:
                geom_parts.append(f'<mxPoint x="{e.points[0][0]}" y="{e.points[0][1]}" as="sourcePoint"/>')
            if not e.target and e.points:
                geom_parts.append(f'<mxPoint x="{e.points[-1][0]}" y="{e.points[-1][1]}" as="targetPoint"/>')
            mid = e.points[1:-1] if len(e.points) > 2 else []
            if mid:
                pts_xml = "".join(f'<mxPoint x="{px}" y="{py}"/>' for px, py in mid)
                geom_parts.append(f'<Array as="points">{pts_xml}</Array>')
            geom_body = "".join(geom_parts)
            lines.append(
                f'        <mxCell id="{esc(e.id)}" value="{val_attr}" style="{style}" edge="1" parent="1"{src_attr}{tgt_attr}>'
                f'<mxGeometry relative="1" as="geometry">{geom_body}</mxGeometry></mxCell>'
            )

        lines.extend([
            "      </root>",
            "    </mxGraphModel>",
            "  </diagram>",
            "</mxfile>",
        ])
        return "\n".join(lines)

    # --- Outer High-Craft SVG 1.1 Renderer ---

    def _render_shape_svg(self, n: Node, dash_attr: str) -> list[str]:
        out: list[str] = []
        x, y, w, h = n.x, n.y, n.w, n.h
        rx = n.rx if n.rx is not None else 10.0

        if n.shape == "cylinder":
            cap = min(13.0, h * 0.22)
            # Cylinder body path + top ellipse
            body_d = (
                f"M {x:.1f} {y + cap:.1f} "
                f"L {x:.1f} {y + h - cap:.1f} "
                f"A {w / 2:.1f} {cap:.1f} 0 0 0 {x + w:.1f} {y + h - cap:.1f} "
                f"L {x + w:.1f} {y + cap:.1f} Z"
            )
            out.append(f'    <path d="{body_d}" fill="{n.fill}" stroke="{n.stroke}" stroke-width="{n.stroke_width}"{dash_attr}/>')
            out.append(f'    <ellipse cx="{x + w / 2:.1f}" cy="{y + cap:.1f}" rx="{w / 2:.1f}" ry="{cap:.1f}" fill="{n.fill}" stroke="{n.stroke}" stroke-width="{n.stroke_width}"{dash_attr}/>')
        elif n.shape == "hexagon":
            inset = min(18.0, w * 0.14)
            pts = f"{x + inset:.1f},{y:.1f} {x + w - inset:.1f},{y:.1f} {x + w:.1f},{y + h / 2:.1f} {x + w - inset:.1f},{y + h:.1f} {x + inset:.1f},{y + h:.1f} {x:.1f},{y + h / 2:.1f}"
            out.append(f'    <polygon points="{pts}" fill="{n.fill}" stroke="{n.stroke}" stroke-width="{n.stroke_width}"{dash_attr}/>')
        elif n.shape == "rhombus":
            pts = f"{x + w / 2:.1f},{y:.1f} {x + w:.1f},{y + h / 2:.1f} {x + w / 2:.1f},{y + h:.1f} {x:.1f},{y + h / 2:.1f}"
            out.append(f'    <polygon points="{pts}" fill="{n.fill}" stroke="{n.stroke}" stroke-width="{n.stroke_width}"{dash_attr}/>')
        elif n.shape == "process":
            bar = max(10.0, min(16.0, w * 0.08))
            out.append(f'    <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{min(rx, 8):.1f}" fill="{n.fill}" stroke="{n.stroke}" stroke-width="{n.stroke_width}"{dash_attr}/>')
            out.append(f'    <line x1="{x + bar:.1f}" y1="{y:.1f}" x2="{x + bar:.1f}" y2="{y + h:.1f}" stroke="{n.stroke}" stroke-width="{max(1.2, n.stroke_width - 0.3)}"/>')
            out.append(f'    <line x1="{x + w - bar:.1f}" y1="{y:.1f}" x2="{x + w - bar:.1f}" y2="{y + h:.1f}" stroke="{n.stroke}" stroke-width="{max(1.2, n.stroke_width - 0.3)}"/>')
        elif n.shape == "window":
            bar_h = 24.0
            out.append(f'    <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx:.1f}" fill="{n.fill}" stroke="{n.stroke}" stroke-width="{n.stroke_width}"{dash_attr}/>')
            out.append(f'    <path d="M {x:.1f} {y + bar_h:.1f} L {x + w:.1f} {y + bar_h:.1f}" stroke="{n.stroke}" stroke-width="1.2" opacity="0.65"/>')
            for i, dot_col in enumerate(("#F87171", "#FBBF24", "#34D399")):
                out.append(f'    <circle cx="{x + 13 + i * 11:.1f}" cy="{y + 12:.1f}" r="3.2" fill="{dot_col}"/>')
        else:
            out.append(
                f'    <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx:.1f}" '
                f'fill="{n.fill}" stroke="{n.stroke}" stroke-width="{n.stroke_width}"{dash_attr}/>'
            )
            if n.accent_stripe and n.kind == "card":
                pal = self._palette(n.palette)
                stripe_col = pal["header_fill"]
                out.append(
                    f'    <rect x="{x + 1:.1f}" y="{y + 1:.1f}" width="5" height="{max(4.0, h - 2):.1f}" rx="2.5" fill="{stripe_col}"/>'
                )
        return out

    def _render_floating_badge(self, n: Node) -> list[str]:
        if not n.badge_text:
            return []
        bpal = self._palette(n.badge_palette)
        bw = max(62.0, estimate_text_width(n.badge_text, 10.5, False) + 20.0)
        bx = n.x + (n.w - bw) / 2.0 if n.kind == "fault_wall" else (n.x + n.w - bw - 10.0)
        by = n.y - 10.0
        sans = esc(self._font(False))
        return [
            f'    <rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="20" rx="10" fill="{bpal["header_fill"]}"/>',
            f'    <text x="{bx + bw / 2:.1f}" y="{by + 13.8:.1f}" text-anchor="middle" font-family="{sans}" font-size="10.5" font-weight="700" fill="{bpal["header_text"]}">{esc(n.badge_text)}</text>',
        ]

    def render_drawio_svg(self) -> str:
        mxfile_xml = self.build_mxfile_xml()
        content_escaped = html.escape(mxfile_xml, quote=True)
        canvas = self.theme_data["canvas"]
        shadows = self.theme_data["shadows"]
        sans = esc(self._font(False))
        mono = esc(self._font(True))

        use_card_shadow = ' filter="url(#cardShadow)"' if shadows.get("enabled") else ""
        use_lane_shadow = ' filter="url(#laneShadow)"' if shadows.get("enabled") else ""

        out: list[str] = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            f'<svg xmlns="{SVG_NS}" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'version="1.1" width="{self.width}px" height="{self.height}px" viewBox="0 0 {self.width} {self.height}" '
            f'content="{content_escaped}">',
            "  <defs>",
        ]

        if shadows.get("enabled"):
            out.extend([
                '    <filter id="cardShadow" x="-4%" y="-6%" width="108%" height="118%">',
                f'      <feDropShadow dx="0" dy="{shadows["card_dy"]}" stdDeviation="{shadows["card_blur"]}" flood-color="{shadows["card_color"]}" flood-opacity="{shadows["card_opacity"]}"/>',
                "    </filter>",
                '    <filter id="laneShadow" x="-2%" y="-2%" width="104%" height="106%">',
                f'      <feDropShadow dx="0" dy="{shadows["lane_dy"]}" stdDeviation="{shadows["lane_blur"]}" flood-color="{shadows["lane_color"]}" flood-opacity="{shadows["lane_opacity"]}"/>',
                "    </filter>",
            ])

        # Arrow markers for every edge kind in theme + custom stroke overrides
        marker_colors: dict[str, str] = {}
        for k, cfg in self.theme_data["edges"].items():
            marker_colors[f"arrow_{k}"] = cfg["stroke"]
        for e in self.edges:
            if e.stroke_override:
                mid = f"arrow_custom_{re.sub(r'[^a-zA-Z0-9]', '', e.stroke_override)}"
                marker_colors[mid] = e.stroke_override

        for mid, col in marker_colors.items():
            out.extend([
                f'    <marker id="{mid}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7.2" markerHeight="7.2" orient="auto-start-reverse">',
                f'      <path d="M 0 1.2 L 9 5 L 0 8.8 z" fill="{col}"/>',
                "    </marker>",
            ])

        out.append("  </defs>")
        out.append("")
        out.append("  <!-- Canvas Background -->")
        out.append(f'  <rect x="0" y="0" width="{self.width}" height="{self.height}" fill="{canvas["bg"]}"/>')
        if self.show_accent_bar and canvas.get("accent_bar"):
            bar_h = canvas.get("accent_bar_height", 5)
            out.append(f'  <rect x="0" y="0" width="{self.width}" height="{bar_h}" fill="{canvas["accent_bar"]}"/>')

        # Title Banner
        if self.title or self.subtitle:
            out.append("")
            out.append("  <!-- Header Banner -->")
            out.append('  <g id="svg_title_banner" data-cell-id="title_banner" data-role="banner">')
            if self.title:
                out.append(
                    f'    <text x="{self.title_x}" y="44" font-family="{sans}" font-size="22" font-weight="700" fill="{canvas["title_color"]}">{esc(self.title)}</text>'
                )
            if self.subtitle:
                out.append(
                    f'    <text x="{self.title_x}" y="68" font-family="{sans}" font-size="12.5" fill="{canvas["subtitle_color"]}">{esc(self.subtitle)}</text>'
                )
            out.append("  </g>")

        # Top-Right Corner Badge
        if self.corner_badge:
            cb = self.corner_badge
            cpal = self._palette(cb.palette)
            pill_w = max(72.0, estimate_text_width(cb.badge_text, 11.0, False) + 22.0)
            max_line_w = max((estimate_text_width(ln, 11.5, False) for ln in cb.lines), default=120.0)
            cb_w = cb.width or (pill_w + max_line_w + 42.0)
            cb_h = 46.0 if len(cb.lines) <= 2 else (16.0 + len(cb.lines) * 16.0)
            cb_x = self.width - 46.0 - cb_w
            cb_y = 20.0
            out.append("")
            out.append("  <!-- Corner Summary Badge -->")
            out.append('  <g id="svg_corner_badge" data-cell-id="corner_badge" data-role="banner">')
            out.append(
                f'    <rect x="{cb_x:.1f}" y="{cb_y:.1f}" width="{cb_w:.1f}" height="{cb_h:.1f}" rx="10" '
                f'fill="{cpal["fill"]}" stroke="{cpal.get("stroke_soft", cpal["stroke"])}" stroke-width="1.2"/>'
            )
            out.append(
                f'    <rect x="{cb_x + 12:.1f}" y="{cb_y + (cb_h - 24) / 2:.1f}" width="{pill_w:.1f}" height="24" rx="12" fill="{cpal["header_fill"]}"/>'
            )
            out.append(
                f'    <text x="{cb_x + 12 + pill_w / 2:.1f}" y="{cb_y + cb_h / 2 + 4:.1f}" text-anchor="middle" '
                f'font-family="{sans}" font-size="11" font-weight="700" fill="{cpal["header_text"]}">{esc(cb.badge_text)}</text>'
            )
            tx = cb_x + 12 + pill_w + 12
            if len(cb.lines) == 1:
                out.append(
                    f'    <text x="{tx:.1f}" y="{cb_y + cb_h / 2 + 4:.1f}" font-family="{sans}" font-size="11.5" font-weight="600" fill="{cpal["title"]}">{esc(cb.lines[0])}</text>'
                )
            else:
                start_y = cb_y + 19.0
                for idx, ln in enumerate(cb.lines):
                    out.append(
                        f'    <text x="{tx:.1f}" y="{start_y + idx * 17.0:.1f}" font-family="{sans}" font-size="11.5" font-weight="600" fill="{cpal["title"]}">{esc(ln)}</text>'
                    )
            out.append("  </g>")

        # 1. Swimlanes
        lanes = [n for n in self.nodes if n.kind == "swimlane"]
        if lanes:
            out.append("")
            out.append("  <!-- Swimlane Containers -->")
            for n in lanes:
                dash_attr = ' stroke-dasharray="6 4"' if n.dashed else ""
                rx = n.rx if n.rx is not None else 14.0
                out.append(f'  <g id="svg_{esc(n.id)}" data-cell-id="{esc(n.id)}" data-role="node" data-box="{n.x},{n.y},{n.w},{n.h}"{use_lane_shadow}>')
                out.append(
                    f'    <rect x="{n.x:.1f}" y="{n.y:.1f}" width="{n.w:.1f}" height="{n.h:.1f}" rx="{rx:.1f}" '
                    f'fill="{n.fill}" stroke="{n.stroke}" stroke-width="{n.stroke_width}"{dash_attr}/>'
                )
                if n.header_style == "bar":
                    bar_h = 34.0
                    out.append(
                        f'    <path d="M {n.x + rx:.1f} {n.y:.1f} L {n.x + n.w - rx:.1f} {n.y:.1f} '
                        f'Q {n.x + n.w:.1f} {n.y:.1f} {n.x + n.w:.1f} {n.y + rx:.1f} '
                        f'L {n.x + n.w:.1f} {n.y + bar_h:.1f} L {n.x:.1f} {n.y + bar_h:.1f} '
                        f'L {n.x:.1f} {n.y + rx:.1f} Q {n.x:.1f} {n.y:.1f} {n.x + rx:.1f} {n.y:.1f} Z" fill="{n.header_fill}"/>'
                    )
                    out.append(
                        f'    <text x="{n.x + 14:.1f}" y="{n.y + 22:.1f}" font-family="{sans}" font-size="{n.title_size}" font-weight="700" fill="{n.header_text}">{esc(n.title)}</text>'
                    )
                    if n.subtitle:
                        out.append(
                            f'    <text x="{n.x + n.w - 14:.1f}" y="{n.y + 21.5:.1f}" text-anchor="end" font-family="{mono}" font-size="{n.body_size}" font-weight="500" fill="{n.header_text}" opacity="0.9">{esc(n.subtitle)}</text>'
                        )
                else:
                    bw = n.header_width or max(116.0, estimate_text_width(n.title, n.title_size, False) + 28.0)
                    out.append(
                        f'    <rect x="{n.x + 14:.1f}" y="{n.y + 10:.1f}" width="{bw:.1f}" height="26" rx="13" fill="{n.header_fill}"/>'
                    )
                    out.append(
                        f'    <text x="{n.x + 14 + bw / 2:.1f}" y="{n.y + 27:.1f}" text-anchor="middle" '
                        f'font-family="{sans}" font-size="{n.title_size}" font-weight="700" fill="{n.header_text}">{esc(n.title)}</text>'
                    )
                    if n.subtitle:
                        out.append(
                            f'    <text x="{n.x + 14 + bw + 12:.1f}" y="{n.y + 27:.1f}" '
                            f'font-family="{mono}" font-size="{n.body_size}" font-weight="600" fill="{n.sub_color}">{esc(n.subtitle)}</text>'
                        )
                out.extend(self._render_floating_badge(n))
                out.append("  </g>")

        # 2. Sub-groups
        groups = [n for n in self.nodes if n.kind == "group"]
        if groups:
            out.append("")
            out.append("  <!-- Sub-Group Containers -->")
            for n in groups:
                dash_attr = ' stroke-dasharray="6 4"' if n.dashed else ""
                rx = n.rx if n.rx is not None else 10.0
                out.append(f'  <g id="svg_{esc(n.id)}" data-cell-id="{esc(n.id)}" data-role="node" data-box="{n.x},{n.y},{n.w},{n.h}">')
                out.append(
                    f'    <rect x="{n.x:.1f}" y="{n.y:.1f}" width="{n.w:.1f}" height="{n.h:.1f}" rx="{rx:.1f}" '
                    f'fill="{n.fill}" stroke="{n.stroke}" stroke-width="{n.stroke_width}"{dash_attr}/>'
                )
                out.append(
                    f'    <text x="{n.x + 14:.1f}" y="{n.y + 22:.1f}" font-family="{sans}" font-size="{n.title_size}" font-weight="700" fill="{n.title_color}">{esc(n.title)}</text>'
                )
                if n.subtitle:
                    out.append(
                        f'    <text x="{n.x + 14:.1f}" y="{n.y + 39:.1f}" font-family="{sans}" font-size="{n.body_size}" fill="{n.sub_color}">{esc(n.subtitle)}</text>'
                    )
                out.extend(self._render_floating_badge(n))
                out.append("  </g>")

        # 3. Cards, Stencils, Pills, Badges, Fault Walls
        leaf_nodes = [n for n in self.nodes if n.kind in ("card", "stencil", "pill", "badge", "fault_wall")]
        if leaf_nodes:
            out.append("")
            out.append("  <!-- Nodes, Stencils & Badges -->")
            for n in leaf_nodes:
                dash_attr = ' stroke-dasharray="6 4"' if n.dashed else ""
                filt = use_card_shadow if n.kind in ("card", "stencil") else ""
                out.append(f'  <g id="svg_{esc(n.id)}" data-cell-id="{esc(n.id)}" data-role="node" data-box="{n.x},{n.y},{n.w},{n.h}"{filt}>')
                out.extend(self._render_shape_svg(n, dash_attr))

                if n.kind == "fault_wall":
                    cx = n.x + n.w / 2.0
                    pal = self._palette(n.palette)
                    out.append(f'    <circle cx="{cx:.1f}" cy="{n.y + 34:.1f}" r="16" fill="{pal["header_fill"]}"/>')
                    out.append(
                        f'    <text x="{cx:.1f}" y="{n.y + 40:.1f}" text-anchor="middle" font-family="{sans}" font-size="16" font-weight="800" fill="{pal["header_text"]}">{esc(n.icon_glyph or "✕")}</text>'
                    )
                    out.append(
                        f'    <text x="{cx:.1f}" y="{n.y + 70:.1f}" text-anchor="middle" font-family="{sans}" font-size="{n.title_size}" font-weight="800" fill="{pal["stroke"]}">{esc(n.title)}</text>'
                    )
                    for idx, ln in enumerate(n.lines):
                        out.append(
                            f'    <text x="{cx:.1f}" y="{n.y + 90 + idx * 17:.1f}" text-anchor="middle" font-family="{sans}" font-size="{n.body_size}" font-weight="{600 if idx == 0 else 400}" fill="{n.title_color}">{esc(ln)}</text>'
                        )
                else:
                    tf = mono if n.mono_title else sans
                    bf = mono if n.mono_body else sans
                    text_rows: list[tuple[str, str, float, str, str]] = [(n.title, tf, n.title_size, "700", n.title_color)]
                    for idx, ln in enumerate(n.lines):
                        if ln:
                            sz = n.body_size if idx == 0 else max(9.5, n.body_size - 0.5)
                            text_rows.append((ln, bf, sz, "400", n.text_color))

                    if n.shape == "cylinder":
                        y_offset = min(13.0, n.h * 0.22) * 2.0 + 2.0
                    elif n.shape == "window":
                        y_offset = 24.0
                    else:
                        y_offset = 0.0
                    eff_h = n.h - y_offset
                    line_gap = 18.0 if eff_h >= 60 else 15.5
                    total_h = (len(text_rows) - 1) * line_gap
                    start_y = n.y + y_offset + (eff_h - total_h) / 2.0 + 4.0

                    if n.align == "center":
                        tx = n.x + n.w / 2.0
                        anchor = ' text-anchor="middle"'
                    else:
                        left_pad = 15.0 if n.accent_stripe else (22.0 if n.shape == "process" else 12.0)
                        tx = n.x + left_pad
                        anchor = ""

                    for idx, (txt, fam, sz, wt, col) in enumerate(text_rows):
                        ty = start_y + idx * line_gap
                        out.append(
                            f'    <text x="{tx:.1f}" y="{ty:.1f}"{anchor} font-family="{fam}" font-size="{sz}" font-weight="{wt}" fill="{col}">{esc(txt)}</text>'
                        )

                    if n.status_tag and n.kind == "card":
                        spal = self._palette(n.status_palette or n.palette)
                        sw_tag = max(44.0, estimate_text_width(n.status_tag, 10.0, False) + 14.0)
                        sx = n.x + n.w - sw_tag - 10.0
                        sy = n.y + 8.0
                        out.append(
                            f'    <rect x="{sx:.1f}" y="{sy:.1f}" width="{sw_tag:.1f}" height="18" rx="9" fill="{spal["fill"]}" stroke="{spal["stroke"]}" stroke-width="1"/>'
                        )
                        out.append(
                            f'    <text x="{sx + sw_tag / 2:.1f}" y="{sy + 12.3:.1f}" text-anchor="middle" font-family="{sans}" font-size="9.8" font-weight="700" fill="{spal["title"]}">{esc(n.status_tag)}</text>'
                        )

                out.extend(self._render_floating_badge(n))
                out.append("  </g>")

        # 4. Edges & Labels
        if self.edges:
            out.append("")
            out.append("  <!-- Dependency & Flow Edges -->")
            for e in self.edges:
                es = self._edge_style(e.kind)
                stroke = e.stroke_override or es["stroke"]
                sw = e.stroke_width_override if e.stroke_width_override is not None else es["stroke_width"]
                dash_val = e.dash_override if e.dash_override is not None else es["dash"]
                dash_attr = f' stroke-dasharray="{dash_val}"' if dash_val else ""

                if e.stroke_override:
                    marker_id = f"arrow_custom_{re.sub(r'[^a-zA-Z0-9]', '', e.stroke_override)}"
                else:
                    marker_id = f"arrow_{e.kind}" if e.kind in self.theme_data["edges"] else "arrow_solid"

                m_end = f' marker-end="url(#{marker_id})"' if (e.arrow_end and e.kind != "wall") else ""
                m_start = f' marker-start="url(#{marker_id})"' if e.arrow_start else ""
                d = rounded_ortho_path(e.points, r=e.curved_radius)

                out.append(f'  <g id="svg_{esc(e.id)}" data-cell-id="{esc(e.id)}" data-role="edge">')
                out.append(
                    f'    <path d="{d}" fill="none" stroke="{stroke}" stroke-width="{sw}"{dash_attr}{m_start}{m_end} stroke-linecap="round" stroke-linejoin="round"/>'
                )
                if e.label and e.label_pos:
                    lx, ly = e.label_pos
                    fs = 10.5
                    lw = e.label_w if e.label_w > 0 else max(54.0, estimate_text_width(e.label, fs, False) + 18.0)
                    lh = 22.0
                    out.append(
                        f'    <rect x="{lx - lw / 2:.1f}" y="{ly - lh / 2:.1f}" width="{lw:.1f}" height="{lh:.1f}" rx="{lh / 2:.1f}" '
                        f'fill="{es["label_bg"]}" stroke="{es["label_border"]}" stroke-width="1.1"/>'
                    )
                    out.append(
                        f'    <text x="{lx:.1f}" y="{ly + 3.8:.1f}" text-anchor="middle" '
                        f'font-family="{sans}" font-size="{fs}" font-weight="600" fill="{es["label_text"]}">{esc(e.label)}</text>'
                    )
                out.append("  </g>")

        # 5. Legend Bar(s)
        legends = [n for n in self.nodes if n.kind == "legend"]
        if legends:
            out.append("")
            out.append("  <!-- Bottom Legend Bar -->")
            for n in legends:
                cy = n.y + n.h / 2.0
                out.append(f'  <g id="svg_{esc(n.id)}" data-cell-id="{esc(n.id)}" data-role="node" data-box="{n.x},{n.y},{n.w},{n.h}"{use_card_shadow}>')
                out.append(
                    f'    <rect x="{n.x:.1f}" y="{n.y:.1f}" width="{n.w:.1f}" height="{n.h:.1f}" rx="{n.rx:.1f}" '
                    f'fill="{n.fill}" stroke="{n.stroke}" stroke-width="{n.stroke_width}"/>'
                )
                cur_x = n.x + 20.0
                out.append(
                    f'    <text x="{cur_x:.1f}" y="{cy + 4.5:.1f}" font-family="{sans}" font-size="12.5" font-weight="700" fill="{n.title_color}">{esc(n.title)}</text>'
                )
                cur_x += estimate_text_width(n.title, 12.5, False) + 18.0
                out.append(
                    f'    <line x1="{cur_x:.1f}" y1="{n.y + 12:.1f}" x2="{cur_x:.1f}" y2="{n.y + n.h - 12:.1f}" stroke="{canvas.get("divider_color", n.stroke)}" stroke-width="1.4"/>'
                )
                cur_x += 20.0

                for item in n.legend_items:
                    ikind = EDGE_KIND_ALIASES.get(item.get("kind", "solid"), item.get("kind", "solid"))
                    ilabel = item.get("label", "")
                    if ikind == "badge":
                        pal = self._palette(item.get("palette", "danger"))
                        col = item.get("color", pal["header_fill"])
                        glyph = item.get("glyph", "✕")
                        out.append(f'    <rect x="{cur_x:.1f}" y="{cy - 11:.1f}" width="22" height="22" rx="11" fill="{col}"/>')
                        out.append(
                            f'    <text x="{cur_x + 11:.1f}" y="{cy + 4.2:.1f}" text-anchor="middle" font-family="{sans}" font-size="11.5" font-weight="800" fill="{pal["header_text"]}">{esc(glyph)}</text>'
                        )
                        cur_x += 30.0
                        txt_col = pal["title"] if self.theme_data.get("mode") != "dark" else n.text_color
                        out.append(
                            f'    <text x="{cur_x:.1f}" y="{cy + 4.2:.1f}" font-family="{sans}" font-size="12" font-weight="600" fill="{txt_col}">{esc(ilabel)}</text>'
                        )
                    elif ikind == "swatch":
                        pal = self._palette(item.get("palette", "indigo"))
                        fill_c = item.get("fill", pal["fill"])
                        stroke_c = item.get("stroke", pal["stroke"])
                        out.append(
                            f'    <rect x="{cur_x:.1f}" y="{cy - 8:.1f}" width="22" height="16" rx="4" fill="{fill_c}" stroke="{stroke_c}" stroke-width="1.5"/>'
                        )
                        cur_x += 30.0
                        out.append(
                            f'    <text x="{cur_x:.1f}" y="{cy + 4.2:.1f}" font-family="{sans}" font-size="12" fill="{n.text_color}">{esc(ilabel)}</text>'
                        )
                    else:
                        es = self._edge_style(ikind)
                        stroke_c = item.get("color", es["stroke"])
                        dash_v = es["dash"]
                        dash_a = f' stroke-dasharray="{dash_v}"' if dash_v else ""
                        marker_id = f"arrow_{ikind}" if ikind in self.theme_data["edges"] else "arrow_solid"
                        m_end = f' marker-end="url(#{marker_id})"' if ikind != "wall" else ""
                        out.append(
                            f'    <path d="M {cur_x:.1f} {cy:.1f} L {cur_x + 42:.1f} {cy:.1f}" fill="none" stroke="{stroke_c}" stroke-width="2"{dash_a}{m_end}/>'
                        )
                        cur_x += 52.0
                        txt_col = es["label_text"] if ikind in ("async", "danger", "success") else n.text_color
                        wt = "600" if ikind == "danger" else "400"
                        out.append(
                            f'    <text x="{cur_x:.1f}" y="{cy + 4.2:.1f}" font-family="{sans}" font-size="12" font-weight="{wt}" fill="{txt_col}">{esc(ilabel)}</text>'
                        )
                    cur_x += estimate_text_width(ilabel, 12.0, False) + 28.0

                if n.right_note:
                    out.append(
                        f'    <text x="{n.x + n.w - 18:.1f}" y="{cy + 4:.1f}" text-anchor="end" font-family="{mono}" font-size="11" fill="{n.sub_color}">{esc(n.right_note)}</text>'
                    )
                out.append("  </g>")

        out.append("</svg>")
        return "\n".join(out) + "\n"

    def save(self, output_path: str | Path) -> dict[str, Any]:
        out_path = Path(output_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        svg_text = self.render_drawio_svg()
        out_path.write_text(svg_text, encoding="utf-8")
        return validate_drawio_svg(out_path)


# ---------------------------------------------------------------------------
# Dual-State .drawio.svg Validator (Outer SVG + Embedded mxfile + Overflow)
# ---------------------------------------------------------------------------

def _parse_dimension(val: str) -> float:
    m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)", str(val or ""))
    return float(m.group(1)) if m else 0.0


def validate_drawio_svg(svg_source: str | Path, tolerance_px: float = 10.0) -> dict[str, Any]:
    """
    Validate a dual-state .drawio.svg file or XML text:
    1. Outer SVG 1.1 well-formedness & dimensions.
    2. Embedded <mxfile> in root <svg content="..."> well-formedness & cell integrity.
    3. Consistency between outer SVG elements (data-cell-id) and embedded mxCells.
    4. Estimated CJK/ASCII text overflow check on outer SVG node groups.
    """
    path_str: Optional[str] = None
    if isinstance(svg_source, Path) or (isinstance(svg_source, str) and not svg_source.lstrip().startswith("<")):
        p = Path(svg_source)
        path_str = str(p)
        if not p.is_file():
            return {
                "ok": False,
                "path": path_str,
                "width": 0.0,
                "height": 0.0,
                "mx_vertices": 0,
                "mx_edges": 0,
                "svg_nodes": 0,
                "svg_edges": 0,
                "consistent": False,
                "errors": [f"File not found: {p}"],
                "warnings": [],
                "overflow_warnings": [],
            }
        svg_text = p.read_text(encoding="utf-8")
    else:
        svg_text = svg_source

    errors: list[str] = []
    warnings: list[str] = []
    overflow_warnings: list[dict[str, Any]] = []

    try:
        svg_root = ET.fromstring(svg_text)
    except Exception as exc:
        return {
            "ok": False,
            "path": path_str,
            "width": 0.0,
            "height": 0.0,
            "mx_vertices": 0,
            "mx_edges": 0,
            "svg_nodes": 0,
            "svg_edges": 0,
            "consistent": False,
            "errors": [f"Outer SVG XML parse error: {exc}"],
            "warnings": [],
            "overflow_warnings": [],
        }

    if not svg_root.tag.endswith("svg"):
        errors.append(f"Root tag is not <svg>: {svg_root.tag}")

    width = _parse_dimension(svg_root.attrib.get("width", ""))
    height = _parse_dimension(svg_root.attrib.get("height", ""))
    vb = svg_root.attrib.get("viewBox", "")
    if vb:
        parts = vb.replace(",", " ").split()
        if len(parts) == 4:
            if width == 0.0:
                width = float(parts[2])
            if height == 0.0:
                height = float(parts[3])
    else:
        warnings.append("Missing viewBox attribute on <svg>")

    content_attr = svg_root.attrib.get("content")
    if not content_attr:
        errors.append("Missing 'content' attribute containing embedded <mxfile> on root <svg>")
        return {
            "ok": False,
            "path": path_str,
            "width": width,
            "height": height,
            "mx_vertices": 0,
            "mx_edges": 0,
            "svg_nodes": 0,
            "svg_edges": 0,
            "consistent": False,
            "errors": errors,
            "warnings": warnings,
            "overflow_warnings": overflow_warnings,
        }

    try:
        mx_root = ET.fromstring(content_attr)
    except Exception as exc:
        errors.append(f"Embedded <mxfile> XML parse error: {exc}")
        return {
            "ok": False,
            "path": path_str,
            "width": width,
            "height": height,
            "mx_vertices": 0,
            "mx_edges": 0,
            "svg_nodes": 0,
            "svg_edges": 0,
            "consistent": False,
            "errors": errors,
            "warnings": warnings,
            "overflow_warnings": overflow_warnings,
        }

    if mx_root.tag != "mxfile":
        errors.append(f"Embedded XML root must be <mxfile>, got <{mx_root.tag}>")

    cells = mx_root.findall(".//mxCell")
    cell_ids: set[str] = set()
    dup_ids: set[str] = set()
    mx_vertex_ids: set[str] = set()
    mx_edge_ids: set[str] = set()
    for c in cells:
        cid = c.attrib.get("id", "")
        if cid in cell_ids:
            dup_ids.add(cid)
        cell_ids.add(cid)
        if c.attrib.get("vertex") == "1":
            mx_vertex_ids.add(cid)
        elif c.attrib.get("edge") == "1":
            mx_edge_ids.add(cid)

    if "0" not in cell_ids or "1" not in cell_ids:
        errors.append("Embedded <mxGraphModel> missing required base mxCell id='0' or id='1'")
    if dup_ids:
        errors.append(f"Duplicate mxCell IDs: {sorted(dup_ids)}")

    # Check dangling edge references
    for c in cells:
        if c.attrib.get("edge") == "1":
            for attr in ("source", "target"):
                ref = c.attrib.get(attr)
                if ref and ref not in cell_ids:
                    errors.append(f"Edge '{c.attrib.get('id')}' references missing {attr}='{ref}'")

    # Check outer SVG vs embedded mxfile consistency
    svg_node_ids: set[str] = set()
    svg_edge_ids: set[str] = set()
    svg_banner_ids: set[str] = set()
    has_data_cell_id = False

    for elem in svg_root.iter():
        if not elem.tag.endswith("g"):
            continue
        cid = elem.attrib.get("data-cell-id")
        role = elem.attrib.get("data-role")
        if cid:
            has_data_cell_id = True
            if role == "edge":
                svg_edge_ids.add(cid)
            elif role == "banner":
                svg_banner_ids.add(cid)
            else:
                svg_node_ids.add(cid)

        # Static text overflow check for node groups with data-box
        box_attr = elem.attrib.get("data-box")
        if cid and role == "node" and box_attr and cid != "legend_bar":
            try:
                bx, by, bw, bh = (float(v) for v in box_attr.split(","))
            except Exception:
                continue
            for child in elem:
                if not child.tag.endswith("text"):
                    continue
                txt = (child.text or "").strip()
                if not txt or len(txt) <= 2:
                    continue
                fs = _parse_dimension(child.attrib.get("font-size", "12")) or 12.0
                ff = child.attrib.get("font-family", "")
                is_mono = "mono" in ff.lower() or "code" in ff.lower() or "consolas" in ff.lower()
                est_w = estimate_text_width(txt, fs, mono=is_mono)
                anchor = child.attrib.get("text-anchor", "start")
                tx = _parse_dimension(child.attrib.get("x", str(bx)))
                if anchor == "middle":
                    left_edge = tx - est_w / 2.0
                    right_edge = tx + est_w / 2.0
                elif anchor == "end":
                    left_edge = tx - est_w
                    right_edge = tx
                else:
                    left_edge = tx
                    right_edge = tx + est_w

                # Ignore floating badges anchored above the box top (y < by + 6)
                ty = _parse_dimension(child.attrib.get("y", str(by + 20)))
                if ty < by + 6.0:
                    continue

                if right_edge > bx + bw + tolerance_px or left_edge < bx - tolerance_px:
                    overflow_warnings.append({
                        "id": cid,
                        "text": txt,
                        "estimated_px": round(est_w, 1),
                        "box_width_px": round(bw, 1),
                        "overflow_px": round(max(right_edge - (bx + bw), bx - left_edge), 1),
                    })

    consistent = True
    if has_data_cell_id:
        svg_all_vertices = svg_node_ids | svg_banner_ids
        missing_in_mx = sorted((svg_all_vertices - mx_vertex_ids) | (svg_edge_ids - mx_edge_ids))
        missing_in_svg = sorted((mx_vertex_ids - svg_all_vertices) | (mx_edge_ids - svg_edge_ids))
        if missing_in_mx:
            consistent = False
            errors.append(f"Outer SVG elements missing in embedded <mxfile>: {missing_in_mx}")
        if missing_in_svg:
            consistent = False
            errors.append(f"Embedded <mxfile> cells missing in outer SVG: {missing_in_svg}")
    else:
        # Fallback for hand-crafted or legacy .drawio.svg without data-cell-id
        svg_node_ids = {cid for cid in mx_vertex_ids}
        svg_edge_ids = {cid for cid in mx_edge_ids}

    return {
        "ok": len(errors) == 0 and len(overflow_warnings) == 0,
        "path": path_str,
        "width": width,
        "height": height,
        "mx_vertices": len(mx_vertex_ids),
        "mx_edges": len(mx_edge_ids),
        "svg_nodes": len(svg_node_ids) + len(svg_banner_ids),
        "svg_edges": len(svg_edge_ids),
        "consistent": consistent,
        "errors": errors,
        "warnings": warnings,
        "overflow_warnings": overflow_warnings,
    }
