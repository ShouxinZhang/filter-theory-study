#!/usr/bin/env python3
"""chores/frontend-style 回归测试：内置资产自检、脚手架生成、JS 桥接语法与 lint 门禁。"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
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
        self.assertEqual(fs.lint_directory(SKILL_DIR / "assets" / "core"), [])
        self.assertEqual(fs.lint_directory(SKILL_DIR / "assets" / "layouts"), [])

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
            self.assertEqual(fs.lint_directory(out_dir, check_js=True), [])

            # 注入非法字面量应被精准拦截
            (out_dir / "css" / "20_components.css").write_text(".bad { color: #123456; border-radius: 8px; }\n", encoding="utf-8")
            (out_dir / "js" / "renderer.js").write_text('ctx.fillStyle = "#ff00ff";\n', encoding="utf-8")
            errs = fs.lint_directory(out_dir, check_js=True)
            self.assertEqual(len(errs), 2)


if __name__ == "__main__":
    unittest.main()
