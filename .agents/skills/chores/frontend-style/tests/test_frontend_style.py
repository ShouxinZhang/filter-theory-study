#!/usr/bin/env python3
"""chores/frontend-style 回归测试：内置资产自检、48 枚图标规范与构建、图鉴生成、脚手架、JS 桥接与 lint 门禁。"""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import frontend_style as fs  # noqa: E402


class FrontendStyleTests(unittest.TestCase):
    def test_builtin_themes_and_layouts_present(self):
        themes = dict(fs.list_themes())
        self.assertIn("x-dark", themes)
        self.assertEqual(themes["x-dark"].get("mode"), "dark")
        layouts = fs.list_layouts()
        self.assertIn("stage-drawer", layouts)
        self.assertIn("x-three-col", layouts)

    def test_builtin_core_and_layouts_have_zero_literals(self):
        self.assertEqual(fs.lint_directory(SKILL_DIR / "assets" / "core", check_js=True), [])
        self.assertEqual(fs.lint_directory(SKILL_DIR / "assets" / "layouts", check_js=True), [])
        self.assertEqual(fs.lint_directory(SKILL_DIR / "references" / "templates" / "icons-gallery", check_js=True), [])

    def test_components_css_contains_icon_and_tooltip_primitives(self):
        css = (SKILL_DIR / "assets" / "core" / "components.css").read_text(encoding="utf-8")
        for selector in (
            ".fs-icon",
            ".fs-icon-btn",
            ".fs-icon-btn--sm",
            ".fs-icon-btn--lg",
            ".fs-icon-btn--round",
            ".fs-icon-btn--solid",
            ".fs-icon-btn--ghost",
            "[data-fs-tooltip]",
            ".is-tooltip-open",
            ".fs-kbd",
        ):
            self.assertIn(selector, css)

    def test_48_svgs_match_catalog_and_optical_spec(self):
        catalog, elements_map, errors = fs.parse_and_validate_icons()
        self.assertEqual(errors, [])
        self.assertEqual(catalog["style"], "chatgpt-minimal")
        self.assertEqual(catalog["viewBox"], "0 0 24 24")
        self.assertEqual(catalog["strokeWidth"], 1.75)
        self.assertEqual(len(catalog["icons"]), 48)
        self.assertEqual(len(elements_map), 48)

        nav_icons = [ic for ic in catalog["icons"] if ic["category"] == "navigation"]
        self.assertEqual(len(nav_icons), 10)
        self.assertTrue(all(ic.get("navIconOnly") is True for ic in nav_icons))

    @unittest.skipUnless(shutil.which("node"), "需要 node 校验 theme_bridge.js")
    def test_theme_bridge_syntax_and_token_reading(self):
        bridge = SKILL_DIR / "assets" / "core" / "theme_bridge.js"
        subprocess.run(["node", "--check", str(bridge)], check=True)
        script = f"""
const fs = require("fs");
const vm = require("vm");
const code = fs.readFileSync({str(bridge)!r}, "utf8");
const vars = {{
  "--fs-bg": "#000000",
  "--fs-canvas-bg": "#000000",
  "--fs-canvas-accent": "#1d9bf0",
  "--fs-canvas-glow-blur": "3",
  "--fs-canvas-crt-default": "0",
}};
const win = {{
  document: {{ documentElement: {{}} }},
  getComputedStyle: () => ({{ getPropertyValue: (k) => vars[k] || "" }}),
}};
win.window = win;
vm.runInNewContext(code, win);
const t = win.FrontendStyleTheme.readTokens();
console.log(JSON.stringify({{ bg: t.surface.bg, accent: t.canvas.accent, glow: t.canvas.glowBlur, crt: t.canvas.crtDefault }}));
"""
        out = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True).stdout
        self.assertIn('"bg":"#000000"', out)
        self.assertIn('"accent":"#1d9bf0"', out)
        self.assertIn('"glow":3', out)
        self.assertIn('"crt":false', out)

    def test_icons_build_deterministic_and_artifacts_valid(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc1 = fs.main(["icons", "build"])
        self.assertEqual(rc1, 0)
        snap1 = (
            fs.ICONS_MANIFEST.read_bytes(),
            fs.ICONS_SPRITE.read_bytes(),
            fs.ICONS_JS.read_bytes(),
        )
        with contextlib.redirect_stdout(buf):
            rc2 = fs.main(["icons", "build"])
        self.assertEqual(rc2, 0)
        snap2 = (
            fs.ICONS_MANIFEST.read_bytes(),
            fs.ICONS_SPRITE.read_bytes(),
            fs.ICONS_JS.read_bytes(),
        )
        self.assertEqual(snap1, snap2, "icons build 输出必须严格确定性")

        manifest = json.loads(fs.ICONS_MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(manifest["totalIcons"], 48)
        self.assertEqual(len(manifest["categories"]), 6)

        sprite_root = ET.fromstring(fs.ICONS_SPRITE.read_text(encoding="utf-8"))
        symbols = [el for el in sprite_root if el.tag.endswith("symbol")]
        self.assertEqual(len(symbols), 48)
        self.assertIn("fs-icon-arrow-left", {s.attrib.get("id") for s in symbols})

        js_text = fs.ICONS_JS.read_text(encoding="utf-8")
        self.assertNotIn("innerHTML", js_text)
        self.assertEqual(fs.lint_directory(fs.ICONS_JS, check_js=True), [])

    @unittest.skipUnless(shutil.which("node"), "需要 node 校验 fs-icon.js ESM 运行时")
    def test_fs_icon_js_esm_syntax_and_runtime(self):
        subprocess.run(["node", "--check", str(fs.ICONS_JS)], check=True)
        icon_url = fs.ICONS_JS.resolve().as_uri()
        script = f"""
import {{ ICONS, listIcons, getIconSvg, createIcon }} from {icon_url!r};
if (listIcons().length !== 48) throw new Error("expected 48 icons");
if (!ICONS["arrow-left"] || !ICONS["cube-3d"]) throw new Error("missing icons");
const svgStr = getIconSvg("arrow-left", {{ size: 20, strokeWidth: 1.75, label: "返回主模拟器" }});
if (!svgStr.includes('width="20"') || !svgStr.includes('aria-label="返回主模拟器"')) {{
  throw new Error("unexpected svg output: " + svgStr);
}}
if (getIconSvg("does-not-exist") !== "") throw new Error("unknown icon should return empty string");
// 模拟最小 DOM 验证 createIcon 无 innerHTML
const makeEl = (tag) => ({{
  tag,
  attrs: {{}},
  children: [],
  setAttribute(k, v) {{ this.attrs[k] = v; }},
  appendChild(c) {{ this.children.push(c); }},
}});
globalThis.document = {{ createElementNS: (_ns, tag) => makeEl(tag) }};
const el = createIcon("info", {{ size: 16, className: "demo-ic" }});
if (el.tag !== "svg" || el.attrs.width !== "16" || el.children.length !== 3) {{
  throw new Error("createIcon DOM mismatch");
}}
console.log(JSON.stringify({{ total: listIcons().length, infoChildren: el.children.length }}));
"""
        out = subprocess.run(["node", "--input-type=module", "-e", script], check=True, capture_output=True, text=True).stdout
        self.assertIn('"total":48', out)
        self.assertIn('"infoChildren":3', out)

    def test_icons_list_cli(self):
        out_json = io.StringIO()
        with contextlib.redirect_stdout(out_json):
            rc = fs.main(["icons", "list", "--category", "navigation", "--json"])
        self.assertEqual(rc, 0)
        data = json.loads(out_json.getvalue())
        self.assertEqual(data["totalIcons"], 10)
        self.assertEqual(data["category"], "navigation")

        err_buf = io.StringIO()
        with contextlib.redirect_stderr(err_buf):
            rc_bad = fs.main(["icons", "list", "--category", "unknown-cat"])
        self.assertEqual(rc_bad, 2)

    def test_icons_gallery_output_and_lint(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "gallery"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = fs.main(["icons", "gallery", "-o", str(out_dir)])
            self.assertEqual(rc, 0)
            for rel in (
                "index.html",
                "styles/tokens.css",
                "styles/components.css",
                "styles/gallery.css",
                "icons/fs-icon.js",
                "icons/sprite.svg",
                "icons/manifest.json",
                "scripts/gallery.js",
                "scripts/gallery-data.js",
            ):
                self.assertTrue((out_dir / rel).is_file(), f"缺少图鉴产物：{rel}")

            html = (out_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn("data-fs-tooltip=", html)
            self.assertIn("demo-tooltips=1", html)
            self.assertIn("fs-icon-btn", html)
            self.assertEqual(fs.lint_directory(out_dir, check_js=True), [])

            if shutil.which("node"):
                for js_rel in ("icons/fs-icon.js", "scripts/gallery.js", "scripts/gallery-data.js"):
                    subprocess.run(["node", "--check", str(out_dir / js_rel)], check=True)

    def test_scaffold_passes_lint_and_detects_leaked_literals(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "demo"
            rc = fs.main(["scaffold", str(out_dir), "--theme", "x-dark", "--layout", "stage-drawer", "--title", "Demo"])
            self.assertEqual(rc, 0)
            self.assertTrue((out_dir / "index.html").is_file())
            self.assertTrue((out_dir / "css" / "00_tokens.css").is_file())
            self.assertTrue((out_dir / "css" / "10_layout.css").is_file())
            self.assertTrue((out_dir / "css" / "20_components.css").is_file())
            self.assertTrue((out_dir / "js" / "theme_bridge.js").is_file())
            self.assertTrue((out_dir / "icons" / "fs-icon.js").is_file())
            self.assertEqual(fs.lint_directory(out_dir, check_js=True), [])

            # 注入非法字面量应被精准拦截
            (out_dir / "css" / "20_components.css").write_text(".bad { color: #123456; border-radius: 8px; }\n", encoding="utf-8")
            (out_dir / "js" / "renderer.js").write_text('ctx.fillStyle = "#ff00ff";\n', encoding="utf-8")
            errs = fs.lint_directory(out_dir, check_js=True)
            self.assertEqual(len(errs), 2)


if __name__ == "__main__":
    unittest.main()
