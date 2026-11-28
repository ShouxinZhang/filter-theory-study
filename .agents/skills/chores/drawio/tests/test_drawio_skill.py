#!/usr/bin/env python3
"""Comprehensive unit & end-to-end tests for chores/drawio skill."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
SKILL_DIR = TESTS_DIR.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
THEMES_DIR = SKILL_DIR / "assets" / "themes"
STENCILS_DIR = SKILL_DIR / "assets" / "stencils"
EXAMPLES_DIR = SKILL_DIR / "references" / "examples"
CLI_PATH = SCRIPTS_DIR / "drawio_cli.py"
FRONTEND_STYLE_CLI = SKILL_DIR.parent / "frontend-style" / "scripts" / "frontend_style.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from drawio_lib import (  # noqa: E402
    Diagram,
    estimate_text_width,
    list_stencils,
    list_themes,
    load_stencils,
    load_theme,
    validate_drawio_svg,
    validate_stencil_library,
)


class TestThemesSchema(unittest.TestCase):
    """Verify all 3 built-in theme token JSON packs match the required schema."""

    EXPECTED_THEMES = {"slate-light", "x-dark", "academic-mono"}
    EXPECTED_PALETTES = {
        "indigo",
        "teal",
        "blue",
        "amber",
        "slate",
        "purple",
        "emerald",
        "danger",
        "neutral",
    }
    REQUIRED_PALETTE_KEYS = {
        "fill",
        "card_fill",
        "stroke",
        "stroke_soft",
        "header_fill",
        "header_text",
        "title",
        "text",
        "muted",
    }
    REQUIRED_CANVAS_KEYS = {
        "bg",
        "accent_bar",
        "accent_bar_height",
        "title_color",
        "subtitle_color",
        "border_color",
        "divider_color",
        "legend_fill",
        "legend_text",
        "legend_muted",
        "label_bg",
        "label_border",
        "label_text",
    }
    REQUIRED_EDGES = {"solid", "subtle", "async", "danger", "success", "wall"}

    def test_three_themes_registered(self) -> None:
        themes = list_themes()
        names = {t["name"] for t in themes}
        self.assertEqual(names, self.EXPECTED_THEMES)
        self.assertEqual(len(themes), 3)

    def test_theme_json_schema_complete(self) -> None:
        for name in sorted(self.EXPECTED_THEMES):
            with self.subTest(theme=name):
                data = load_theme(name)
                for key in (
                    "name",
                    "display_name",
                    "description",
                    "mode",
                    "canvas",
                    "fonts",
                    "radii",
                    "shadows",
                    "edges",
                    "palettes",
                ):
                    self.assertIn(key, data)
                self.assertEqual(data["name"], name)
                self.assertTrue(self.REQUIRED_CANVAS_KEYS.issubset(data["canvas"].keys()))
                self.assertTrue({"sans", "mono", "serif"}.issubset(data["fonts"].keys()))
                self.assertTrue({"lane", "group", "card", "pill", "badge"}.issubset(data["radii"].keys()))
                self.assertTrue(self.REQUIRED_EDGES.issubset(data["edges"].keys()))
                for edge_name in self.REQUIRED_EDGES:
                    edge_cfg = data["edges"][edge_name]
                    for ek in ("stroke", "stroke_width", "dash", "label_bg", "label_border", "label_text"):
                        self.assertIn(ek, edge_cfg)

                self.assertEqual(set(data["palettes"].keys()), self.EXPECTED_PALETTES)
                for pal_name, pal in data["palettes"].items():
                    self.assertTrue(
                        self.REQUIRED_PALETTE_KEYS.issubset(pal.keys()),
                        f"{name}.palettes.{pal_name} missing keys",
                    )

    def test_unknown_theme_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            load_theme("non-existent-theme-xyz")


class TestStencilLibraries(unittest.TestCase):
    """Verify all 3 native draw.io <mxlibrary> files and 22 shapes."""

    EXPECTED_COUNTS = {"infra": 8, "agent": 8, "badges": 6}

    def test_mxlibrary_xml_json_mxgraphmodel_nesting(self) -> None:
        xml_files = sorted(STENCILS_DIR.glob("*.xml"))
        self.assertEqual({p.stem for p in xml_files}, set(self.EXPECTED_COUNTS.keys()))

        total_shapes = 0
        for fp in xml_files:
            with self.subTest(library=fp.name):
                # 1. Library validator
                res = validate_stencil_library(fp)
                self.assertTrue(res["ok"], f"{fp.name} validation errors: {res['errors']}")
                self.assertEqual(res["errors"], [])
                self.assertEqual(res["count"], self.EXPECTED_COUNTS[fp.stem])
                total_shapes += res["count"]

                # 2. Raw XML -> JSON -> <mxGraphModel> deep structural verification
                root = ET.fromstring(fp.read_text(encoding="utf-8"))
                self.assertEqual(root.tag, "mxlibrary")
                payload = json.loads((root.text or "").strip())
                self.assertIsInstance(payload, list)
                self.assertEqual(len(payload), self.EXPECTED_COUNTS[fp.stem])
                for idx, entry in enumerate(payload):
                    for k in ("xml", "w", "h", "aspect", "title"):
                        self.assertIn(k, entry, f"{fp.name}[{idx}] missing {k}")
                    g_root = ET.fromstring(entry["xml"])
                    self.assertEqual(g_root.tag, "mxGraphModel")
                    cells = g_root.findall(".//mxCell")
                    vertices = [c for c in cells if c.attrib.get("vertex") == "1"]
                    self.assertGreaterEqual(len(vertices), 1, f"{fp.name}[{idx}] missing vertex mxCell")

        self.assertEqual(total_shapes, 22)

    def test_list_and_load_all_22_stencils(self) -> None:
        listed = list_stencils()
        self.assertEqual(len(listed), 22)
        index = load_stencils()
        for item in listed:
            self.assertIn(item["full_id"], index)
            self.assertIn(item["slug"], index)
        # Spot-check per-library filtering
        for lib, expected_n in self.EXPECTED_COUNTS.items():
            self.assertEqual(len(list_stencils(lib)), expected_n)


class TestDiagramEngineAndValidation(unittest.TestCase):
    """Test dual-state .drawio.svg generation, consistency, and overflow detection."""

    def test_dual_state_generation_across_all_themes(self) -> None:
        for theme_name in ("slate-light", "x-dark", "academic-mono"):
            with self.subTest(theme=theme_name):
                d = Diagram(
                    width=1360,
                    height=820,
                    title=f"Dual-State Smoke ({theme_name})",
                    subtitle="Outer SVG 1.1 + Embedded mxfile 1:1 Consistency",
                    theme=theme_name,
                    corner_badge={
                        "badge_text": "QA",
                        "lines": ["双态一致校验", "零文本溢出"],
                        "palette": "indigo",
                    },
                )
                d.add_swimlane("lane_top", 46, 100, 1268, 260, "Layer 1 · 计算与编排", subtitle="core/", palette="indigo")
                d.add_group("grp_a", 70, 150, 560, 190, "执行单元", palette="blue", parent="lane_top")
                d.add_card(
                    "card_a",
                    90,
                    195,
                    240,
                    115,
                    "Scheduler 核心",
                    lines=["dispatch(task)", "状态机与调度器"],
                    palette="indigo",
                    parent="grp_a",
                    accent_stripe=True,
                    status_tag="ACTIVE",
                )
                d.add_stencil("st_db", "infra/database", 360, 200, w=220, h=96, title="SQLite 存储", lines=["单源持久化"], parent="grp_a")
                d.add_stencil("st_gate", "agent/human-gate", 690, 185, w=180, h=110, title="审批门禁", parent="lane_top")
                d.add_stencil("st_win", "infra/browser-client", 920, 185, w=230, h=110, title="浏览器端", lines=["高保真预览"], parent="lane_top")
                d.add_pill("pill_ok", 1170, 215, 120, 34, "PASS 放行", palette="emerald", parent="lane_top")

                d.add_swimlane("lane_bot", 46, 410, 1268, 260, "Layer 2 · 隔离与校验", header_style="bar", palette="teal")
                d.add_card("card_b", 90, 470, 320, 140, "左侧运行时", lines=["独立沙箱进程"], palette="teal", parent="lane_bot")
                d.add_fault_wall(
                    "wall_iso",
                    480,
                    470,
                    140,
                    w=110,
                    title="零共享",
                    lines=["故障隔离"],
                    top_y=450,
                    bottom_y=650,
                    parent="lane_bot",
                )
                d.add_card("card_c", 660, 470, 320, 140, "右侧校验器", lines=["双态一致性检查"], palette="amber", parent="lane_bot")
                d.add_badge("badge_debt", 1040, 510, 180, 42, "关键契约边界", palette="danger", parent="lane_bot")

                d.add_edge("e_1", source="card_a", target="st_db", kind="solid", label="写入")
                d.add_edge("e_2", source="st_db", target="st_gate", kind="async", label="提审")
                d.add_edge("e_3", source="st_gate", target="st_win", kind="success", label="渲染")
                d.add_edge("e_4", source="card_a", target="card_b", kind="danger", label="跨层调用")
                d.add_edge("e_5", points=[(980, 540), (1040, 531)], kind="subtle")

                d.add_legend(
                    [
                        {"kind": "solid", "label": "同步调用"},
                        {"kind": "async", "label": "异步事件"},
                        {"kind": "danger", "label": "高风险边界"},
                        {"kind": "badge", "label": "隔离墙", "palette": "danger"},
                    ]
                )

                with tempfile.TemporaryDirectory() as tmp:
                    out_svg = Path(tmp) / f"smoke_{theme_name}.drawio.svg"
                    res = d.save(out_svg)
                    self.assertTrue(res["ok"], f"{theme_name} failed: {res}")
                    self.assertTrue(res["consistent"])
                    self.assertEqual(res["errors"], [])
                    self.assertEqual(res["overflow_warnings"], [])
                    self.assertEqual(res["svg_nodes"], res["mx_vertices"])
                    self.assertEqual(res["svg_edges"], res["mx_edges"])
                    self.assertGreaterEqual(res["mx_vertices"], 12)
                    self.assertGreaterEqual(res["mx_edges"], 7)  # 5 edges + 2 fault wall segments

                    # Verify embedded <mxfile> XML directly
                    svg_root = ET.fromstring(out_svg.read_text(encoding="utf-8"))
                    mx_root = ET.fromstring(svg_root.attrib["content"])
                    self.assertEqual(mx_root.tag, "mxfile")

    def test_chinese_text_overflow_detection(self) -> None:
        self.assertGreater(estimate_text_width("中文测试字符串", 14.0), 80.0)
        d = Diagram(width=800, height=400, title="Overflow Test", theme="slate-light")
        d.add_card(
            "narrow_box",
            100,
            120,
            130,
            90,
            "这是一个故意构造的超长中文标题必然超出窄卡片宽度边界",
            lines=["同时附加一段超长中文正文用于验证溢出检测告警能力"],
            palette="danger",
        )
        internal_warns = d.check_overflows()
        self.assertGreaterEqual(len(internal_warns), 1)
        self.assertEqual(internal_warns[0]["id"], "narrow_box")

        svg_text = d.render_drawio_svg()
        res = validate_drawio_svg(svg_text)
        self.assertFalse(res["ok"])
        self.assertTrue(res["consistent"])
        self.assertEqual(res["errors"], [])
        self.assertGreaterEqual(len(res["overflow_warnings"]), 1)
        self.assertEqual(res["overflow_warnings"][0]["id"], "narrow_box")
        self.assertGreater(res["overflow_warnings"][0]["overflow_px"], 50.0)

    def test_missing_embedded_mxfile_rejected(self) -> None:
        broken_svg = '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300" viewBox="0 0 400 300"></svg>'
        res = validate_drawio_svg(broken_svg)
        self.assertFalse(res["ok"])
        self.assertTrue(any("content" in e for e in res["errors"]))


class TestExamplesAndManifest(unittest.TestCase):
    """Verify references/examples/manifest.json and all 4 seed .drawio.svg diagrams."""

    EXPECTED_IDS = {"layered-arch", "plugin-kernel", "pipeline-flow", "paper-overview"}

    def test_manifest_and_four_examples_valid_zero_overflow(self) -> None:
        manifest_path = EXAMPLES_DIR / "manifest.json"
        self.assertTrue(manifest_path.is_file(), "manifest.json missing")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        examples = manifest.get("examples", [])
        self.assertEqual(len(examples), 4)
        self.assertEqual({e["id"] for e in examples}, self.EXPECTED_IDS)

        # Ensure no binary PNG artifacts leak into tracked examples directory
        leaked_pngs = list(EXAMPLES_DIR.rglob("*.png"))
        self.assertEqual(leaked_pngs, [], f"Unexpected PNGs in references/examples/: {leaked_pngs}")

        for ex in examples:
            with self.subTest(example=ex["id"]):
                svg_path = EXAMPLES_DIR / ex["svg"]
                script_path = EXAMPLES_DIR / ex["script"]
                self.assertTrue(svg_path.is_file(), f"Missing SVG: {svg_path}")
                self.assertTrue(script_path.is_file(), f"Missing script: {script_path}")

                res = validate_drawio_svg(svg_path)
                self.assertTrue(res["ok"], f"{ex['id']} invalid: {res}")
                self.assertTrue(res["consistent"])
                self.assertEqual(res["errors"], [])
                self.assertEqual(res["overflow_warnings"], [])
                self.assertEqual(res["svg_nodes"], res["mx_vertices"])
                self.assertEqual(res["svg_edges"], res["mx_edges"])
                self.assertGreater(res["mx_vertices"], 0)
                self.assertGreater(res["mx_edges"], 0)


class TestDrawioCLI(unittest.TestCase):
    """End-to-end tests for all non-Chrome drawio_cli.py subcommands."""

    def _run_cli(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        proc = subprocess.run(
            [sys.executable, str(CLI_PATH), *args],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if check and proc.returncode != 0:
            self.fail(f"CLI failed ({args}): rc={proc.returncode}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        return proc

    def test_cli_themes_stencils_list_search(self) -> None:
        # themes
        p_themes = self._run_cli("themes", "--json")
        themes = json.loads(p_themes.stdout)
        self.assertEqual(len(themes), 3)
        self._run_cli("themes")

        # stencils (all + single library)
        p_stencils = self._run_cli("stencils", "--json")
        stencils = json.loads(p_stencils.stdout)
        self.assertEqual(len(stencils), 22)
        p_infra = self._run_cli("stencils", "infra", "--json")
        self.assertEqual(len(json.loads(p_infra.stdout)), 8)
        self._run_cli("stencils")

        # list (all + filters)
        p_list = self._run_cli("list", "--json")
        self.assertEqual(len(json.loads(p_list.stdout)), 4)
        p_arch = self._run_cli("list", "--category", "architecture", "--json")
        self.assertEqual(len(json.loads(p_arch.stdout)), 2)
        p_dark = self._run_cli("list", "--theme", "x-dark", "--json")
        self.assertEqual([e["id"] for e in json.loads(p_dark.stdout)], ["plugin-kernel"])

        # search
        p_search = self._run_cli("search", "academic", "--json")
        self.assertEqual([e["id"] for e in json.loads(p_search.stdout)], ["paper-overview"])

    def test_cli_init_run_and_lint_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # 1. Scaffold init + execute + lint
            scaffold_py = tmp_dir / "demo_scaffold.py"
            self._run_cli("init", str(scaffold_py), "--theme", "x-dark", "--title", "CLI Init Smoke")
            self.assertTrue(scaffold_py.is_file())

            out_svg = tmp_dir / "demo_scaffold.drawio.svg"
            run_proc = subprocess.run(
                [sys.executable, str(scaffold_py), "-o", str(out_svg)],
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(run_proc.returncode, 0, run_proc.stderr)
            self.assertTrue(out_svg.is_file())

            p_lint = self._run_cli("lint", str(out_svg), "--json")
            lint_data = json.loads(p_lint.stdout)
            self.assertTrue(lint_data["ok"])
            self.assertEqual(len(lint_data["svg_results"]), 1)

            # 2. Example copy init
            copied_py = tmp_dir / "copied_example.py"
            self._run_cli("init", str(copied_py), "--example", "plugin-kernel")
            self.assertTrue(copied_py.is_file())
            self.assertIn("plugin-kernel", copied_py.read_text(encoding="utf-8"))

            # 3. Overflow failure vs --allow-overflow downgrade
            bad_svg = tmp_dir / "overflow.drawio.svg"
            d = Diagram(width=600, height=300, title="Overflow CLI Test", theme="slate-light")
            d.add_card("tiny", 60, 100, 110, 80, "超级无敌长的中文标题一定会导致宽度溢出")
            bad_svg.write_text(d.render_drawio_svg(), encoding="utf-8")

            p_fail = self._run_cli("lint", str(bad_svg), check=False)
            self.assertNotEqual(p_fail.returncode, 0)
            self.assertIn("OVERFLOW", p_fail.stdout)

            p_allow = self._run_cli("lint", str(bad_svg), "--allow-overflow")
            self.assertEqual(p_allow.returncode, 0)

    def test_cli_lint_examples_stencils_manifest(self) -> None:
        p = self._run_cli("lint", str(EXAMPLES_DIR), "--check-stencils", "--check-manifest", "--json")
        data = json.loads(p.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(len(data["stencil_results"]), 3)
        self.assertEqual(data["manifest"]["count"], 4)
        self.assertTrue(data["manifest"]["ok"])
        self.assertEqual(len(data["svg_results"]), 4)

    def test_cli_gallery_and_frontend_style_lint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "gallery"
            self._run_cli("gallery", "-o", str(out_dir), "--title", "Draw.io Gallery Unit Test")

            index_html = out_dir / "index.html"
            tokens_css = out_dir / "styles" / "tokens.css"
            gallery_css = out_dir / "styles" / "gallery.css"
            diagrams_dir = out_dir / "diagrams"

            self.assertTrue(index_html.is_file())
            self.assertTrue(tokens_css.is_file())
            self.assertTrue(gallery_css.is_file())
            self.assertEqual(len(list(diagrams_dir.glob("*.drawio.svg"))), 4)

            html_text = index_html.read_text(encoding="utf-8")
            self.assertIn("Draw.io Gallery Unit Test", html_text)
            self.assertIn("styles/tokens.css", html_text)
            self.assertIn("styles/gallery.css", html_text)
            self.assertIn("window.__DRAWIO_GALLERY_DATA__", html_text)
            self.assertIn("layered-arch", html_text)
            self.assertIn("infra/database", html_text)

            # Verify zero hardcoded visual literals via chores/frontend-style lint
            if FRONTEND_STYLE_CLI.is_file():
                fs_proc = subprocess.run(
                    [sys.executable, str(FRONTEND_STYLE_CLI), "lint", str(out_dir), "--check-js"],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(
                    fs_proc.returncode,
                    0,
                    f"frontend-style lint failed:\n{fs_proc.stdout}\n{fs_proc.stderr}",
                )


if __name__ == "__main__":
    unittest.main()
