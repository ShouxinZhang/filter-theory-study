"""验证 web-gallery 子技能生成的四层正交 X Dark 图鉴/试玩宿主通过 lint、语法、importmap 与零硬编码门禁。"""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SUB_ROOT = Path(__file__).resolve().parents[1]
SCAFFOLD_CLI = SUB_ROOT / "scripts" / "scaffold_gallery.py"
FS_LINT_CLI = SUB_ROOT.parents[1] / "frontend-style" / "scripts" / "frontend_style.py"
TPL_ROOT = SUB_ROOT / "assets" / "templates"
TPL_GAL = TPL_ROOT / "gallery-x-dark"
TPL_KITS = TPL_ROOT / "kits"

FORBIDDEN_HOST_TOKENS = re.compile(
    r"\b("
    r"jihuan|palace-tour|taihe-tour|building-tour|terrace_house|cloud_palace|taihe_hall|orbital-scene|core-fx|"
    r"tank_controller|biped_controller|uav_controller|turret_controller|chess_world|range_stage|"
    r"m1a1|m777|peashooter|commando|athletic_humanoid|desert_eagle|ak47|heavy_uav_h8|electric_field_truck|creatures\.jue"
    r")\b",
    re.IGNORECASE,
)

FORBIDDEN_KIT_REVERSE_DEPS = re.compile(
    r"(src/gallery|src/playtest|resources/jihuan|architecture-packs/)",
    re.IGNORECASE,
)


def extract_html_importmap(html_path: Path) -> dict:
    text = html_path.read_text(encoding="utf-8")
    m = re.search(r'<script\s+type="importmap">\s*(\{.*?\})\s*</script>', text, re.DOTALL)
    if not m:
        raise AssertionError(f"Missing <script type='importmap'> in {html_path}")
    return json.loads(m.group(1))


class WebGalleryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_scaffold_gallery_passes_frontend_style_lint_and_js_syntax(self):
        web_dir = self.root / "web"
        res = subprocess.run(
            [sys.executable, str(SCAFFOLD_CLI), str(web_dir), "--theme", "x-dark", "--with-core", "--title", "Test 3D"],
            capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((web_dir / "gallery.html").is_file())
        self.assertTrue((web_dir / "playtest.html").is_file())
        self.assertTrue((web_dir / "styles" / "tokens.css").is_file())
        self.assertTrue((web_dir / "styles" / "gallery.css").is_file())
        self.assertTrue((web_dir / "styles" / "playtest.css").is_file())
        self.assertTrue((web_dir / "src" / "gallery" / "gallery_host.js").is_file())
        self.assertTrue((web_dir / "src" / "playtest" / "playtest_host.js").is_file())
        self.assertTrue((web_dir / "src" / "core" / "asset_registry.js").is_file())
        self.assertTrue((web_dir / "kits" / "importmap.json").is_file())

        lint = subprocess.run([sys.executable, str(FS_LINT_CLI), "lint", str(web_dir / "styles")], capture_output=True, text=True)
        self.assertEqual(lint.returncode, 0, lint.stdout + lint.stderr)

        js_files = list((web_dir / "src").rglob("*.js")) + list((web_dir / "kits").rglob("*.js"))
        self.assertGreaterEqual(len(js_files), 15)
        for jf in js_files:
            chk = subprocess.run(["node", "--check", str(jf)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, f"{jf}: {chk.stderr}")

    def test_hosts_have_zero_concrete_asset_hardcoding_and_kits_no_reverse_deps(self):
        host_files = [
            TPL_GAL / "src" / "gallery" / "gallery_host.js",
            TPL_GAL / "src" / "gallery" / "composition_panel.js",
            TPL_GAL / "src" / "playtest" / "playtest_host.js",
        ]
        for hf in host_files:
            self.assertTrue(hf.is_file(), f"Missing template host file: {hf}")
            content = hf.read_text(encoding="utf-8")
            hits = FORBIDDEN_HOST_TOKENS.findall(content)
            self.assertEqual(hits, [], f"Hardcoded concrete asset/legacy controller token in {hf.name}: {hits}")

        for kf in sorted(TPL_KITS.rglob("*.js")):
            content = kf.read_text(encoding="utf-8")
            rev_hits = FORBIDDEN_KIT_REVERSE_DEPS.findall(content)
            self.assertEqual(rev_hits, [], f"Reverse host/asset dependency in {kf}: {rev_hits}")

    def test_html_importmaps_match_kits_importmap(self):
        expected = json.loads((TPL_KITS / "importmap.json").read_text(encoding="utf-8"))
        for page in ("gallery.html", "playtest.html"):
            actual = extract_html_importmap(TPL_GAL / page)
            self.assertEqual(actual, expected, f"Importmap mismatch in template {page}")


if __name__ == "__main__":
    unittest.main()
