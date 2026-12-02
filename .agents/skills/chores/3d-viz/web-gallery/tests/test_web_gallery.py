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
DEPS_CLI = SUB_ROOT / "scripts" / "check_world_deps.py"
FS_ROOT = SUB_ROOT.parents[1] / "frontend-style"
FS_LINT_CLI = FS_ROOT / "scripts" / "frontend_style.py"
TPL_ROOT = SUB_ROOT / "assets" / "templates"
TPL_GAL = TPL_ROOT / "gallery-x-dark"
TPL_KITS = TPL_ROOT / "kits"

FORBIDDEN_CHEAP_UNICODE = re.compile(r"[←→↑↓↗△⌃]")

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
        self.assertTrue((web_dir / "styles" / "components.css").is_file())
        self.assertTrue((web_dir / "styles" / "gallery.css").is_file())
        self.assertTrue((web_dir / "styles" / "playtest.css").is_file())
        self.assertTrue((web_dir / "icons" / "fs-icon.js").is_file())
        self.assertTrue((web_dir / "src" / "gallery" / "gallery_host.js").is_file())
        self.assertTrue((web_dir / "src" / "gallery" / "rig_xray_overlay.js").is_file())
        self.assertTrue((web_dir / "src" / "playtest" / "playtest_host.js").is_file())
        self.assertTrue((web_dir / "src" / "core" / "asset_registry.js").is_file())
        self.assertTrue((web_dir / "kits" / "importmap.json").is_file())
        self.assertTrue((web_dir / "kits" / "biped-parkour" / "anim_fsm.js").is_file())
        self.assertTrue((web_dir / "kits" / "anim-library" / "index.js").is_file())
        self.assertTrue((web_dir / "kits" / "materials" / "index.js").is_file())
        self.assertTrue((web_dir / "kits" / "terrain-biomes" / "index.js").is_file())
        self.assertTrue((web_dir / "kits" / "world-sim" / "index.js").is_file())
        self.assertTrue((web_dir / "kits" / "world-sim" / "contracts.js").is_file())

        # Single source of truth: directly copied from sibling chores/frontend-style
        self.assertEqual(
            (web_dir / "styles" / "components.css").read_text(encoding="utf-8"),
            (FS_ROOT / "assets" / "core" / "components.css").read_text(encoding="utf-8"),
        )
        self.assertEqual(
            (web_dir / "icons" / "fs-icon.js").read_text(encoding="utf-8"),
            (FS_ROOT / "assets" / "icons" / "fs-icon.js").read_text(encoding="utf-8"),
        )

        # Full directory CSS + JS lint with --check-js must pass with 0 violations
        lint = subprocess.run(
            [sys.executable, str(FS_LINT_CLI), "lint", "--check-js", str(web_dir)],
            capture_output=True, text=True,
        )
        self.assertEqual(lint.returncode, 0, lint.stdout + lint.stderr)

        # Every --fs-* token referenced by scaffolded CSS must be defined in styles/tokens.css
        defined_tokens = set(
            re.findall(r"(--fs-[a-z0-9-]+)\s*:", (web_dir / "styles" / "tokens.css").read_text(encoding="utf-8"))
        )
        for css_name in ("components.css", "gallery.css", "playtest.css"):
            used_tokens = set(
                re.findall(r"var\((--fs-[a-z0-9-]+)", (web_dir / "styles" / css_name).read_text(encoding="utf-8"))
            )
            missing_tokens = sorted(used_tokens - defined_tokens)
            self.assertEqual(missing_tokens, [], f"Undefined CSS tokens in {css_name}: {missing_tokens}")

        js_files = (
            [web_dir / "icons" / "fs-icon.js"]
            + list((web_dir / "src").rglob("*.js"))
            + list((web_dir / "kits").rglob("*.js"))
        )
        self.assertGreaterEqual(len(js_files), 16)
        for jf in js_files:
            chk = subprocess.run(["node", "--check", str(jf)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, f"{jf}: {chk.stderr}")

        # Verify every referenced <fs-icon> name exists in icons/fs-icon.js ICONS registry
        icon_check = subprocess.run(
            [
                "node",
                "--input-type=module",
                "-e",
                (
                    f"import {{ ICONS }} from {json.dumps((web_dir / 'icons' / 'fs-icon.js').as_uri())};"
                    "console.log(JSON.stringify(Object.keys(ICONS)));"
                ),
            ],
            capture_output=True, text=True,
        )
        self.assertEqual(icon_check.returncode, 0, icon_check.stderr)
        valid_icons = set(json.loads(icon_check.stdout))
        self.assertGreaterEqual(len(valid_icons), 48)
        referenced_icons = set()
        for src_file in [web_dir / "gallery.html", web_dir / "playtest.html"] + list((web_dir / "src").rglob("*.js")):
            txt = src_file.read_text(encoding="utf-8")
            referenced_icons.update(re.findall(r'<fs-icon[^>]*\bname="([a-z0-9-]+)"', txt))
            referenced_icons.update(re.findall(r"createFsIcon\(\s*['\"]([a-z0-9-]+)['\"]", txt))
            referenced_icons.update(re.findall(r"setAttribute\(\s*['\"]name['\"]\s*,\s*['\"]([a-z0-9-]+)['\"]", txt))
        self.assertTrue(referenced_icons, "Expected scaffolded gallery/playtest to reference <fs-icon> icons")
        unknown_icons = sorted(referenced_icons - valid_icons)
        self.assertEqual(unknown_icons, [], f"Unknown <fs-icon> names: {unknown_icons}")

    def test_templates_and_scaffold_have_zero_cheap_unicode_symbols(self):
        # No duplicated SVG icon files inside web-gallery (single source of truth in frontend-style)
        self.assertEqual(list(SUB_ROOT.rglob("*.svg")), [])

        template_files = sorted(TPL_GAL.glob("*.html")) + sorted((TPL_GAL / "src").rglob("*.js"))
        self.assertGreaterEqual(len(template_files), 8)
        for tf in template_files:
            content = tf.read_text(encoding="utf-8")
            hits = FORBIDDEN_CHEAP_UNICODE.findall(content)
            self.assertEqual(hits, [], f"Forbidden cheap Unicode arrow/triangle in {tf.relative_to(TPL_GAL)}: {hits}")

        web_dir = self.root / "web-unicode-check"
        res = subprocess.run(
            [sys.executable, str(SCAFFOLD_CLI), str(web_dir), "--theme", "x-dark"],
            capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        for page in ("gallery.html", "playtest.html"):
            html = (web_dir / page).read_text(encoding="utf-8")
            hits = FORBIDDEN_CHEAP_UNICODE.findall(html)
            self.assertEqual(hits, [], f"Forbidden cheap Unicode arrow/triangle in scaffolded {page}: {hits}")
            self.assertIn("./styles/components.css", html)
            self.assertIn("./icons/fs-icon.js", html)
            self.assertIn("fs-icon-btn", html)
            self.assertIn("data-fs-tooltip=", html)

    def test_hosts_have_zero_concrete_asset_hardcoding_and_kits_no_reverse_deps(self):
        host_files = [
            TPL_GAL / "src" / "gallery" / "gallery_host.js",
            TPL_GAL / "src" / "gallery" / "studio_viewer.js",
            TPL_GAL / "src" / "gallery" / "inspector_panel.js",
            TPL_GAL / "src" / "gallery" / "composition_panel.js",
            TPL_GAL / "src" / "playtest" / "playtest_host.js",
        ]
        for hf in host_files:
            self.assertTrue(hf.is_file(), f"Missing template host file: {hf}")
            content = hf.read_text(encoding="utf-8")
            hits = FORBIDDEN_HOST_TOKENS.findall(content)
            self.assertEqual(hits, [], f"Hardcoded concrete asset/legacy controller token in {hf.name}: {hits}")

        anim_fsm_tpl = TPL_KITS / "biped-parkour" / "anim_fsm.js"
        self.assertTrue(anim_fsm_tpl.is_file(), f"Missing template kit file: {anim_fsm_tpl}")
        self.assertIn("LayeredBipedAnimFSM", anim_fsm_tpl.read_text(encoding="utf-8"))

        anim_lib_tpl = TPL_KITS / "anim-library" / "index.js"
        self.assertTrue(anim_lib_tpl.is_file(), f"Missing template kit file: {anim_lib_tpl}")
        anim_lib_src = anim_lib_tpl.read_text(encoding="utf-8")
        for sym in ("fetchAnimRegistry", "buildBoneNameIndex", "retargetClipToRoot", "loadRigAnimations", "mergeAnimationClips"):
            self.assertIn(sym, anim_lib_src)

        mat_lib_tpl = TPL_KITS / "materials" / "index.js"
        self.assertTrue(mat_lib_tpl.is_file(), f"Missing template kit file: {mat_lib_tpl}")
        mat_lib_src = mat_lib_tpl.read_text(encoding="utf-8")
        for sym in (
            "loadMaterialRegistry",
            "getSharedMaterial",
            "inspectModelMaterialSlots",
            "applyMaterialOverride",
            "applyThemePreset",
            "resetMaterialOverrides",
            "exportMaterialOverrides",
            "importMaterialOverrides",
        ):
            self.assertIn(sym, mat_lib_src)

        for kf in sorted(TPL_KITS.rglob("*.js")):
            content = kf.read_text(encoding="utf-8")
            rev_hits = FORBIDDEN_KIT_REVERSE_DEPS.findall(content)
            self.assertEqual(rev_hits, [], f"Reverse host/asset dependency in {kf}: {rev_hits}")

    def test_html_importmaps_match_kits_importmap(self):
        expected = json.loads((TPL_KITS / "importmap.json").read_text(encoding="utf-8"))
        self.assertEqual(expected["imports"].get("@viz3d/kit-anim-library"), "./kits/anim-library/index.js")
        self.assertEqual(expected["imports"].get("@viz3d/kit-materials"), "./kits/materials/index.js")
        self.assertEqual(expected["imports"].get("@viz3d/kit-terrain-biomes"), "./kits/terrain-biomes/index.js")
        self.assertEqual(expected["imports"].get("@viz3d/kit-world-sim"), "./kits/world-sim/index.js")
        for page in ("gallery.html", "playtest.html"):
            actual = extract_html_importmap(TPL_GAL / page)
            self.assertEqual(actual, expected, f"Importmap mismatch in template {page}")

    def test_check_world_deps_passes_templates_and_catches_all_three_rules(self):
        res_ok = subprocess.run(
            [sys.executable, str(DEPS_CLI), str(TPL_ROOT)],
            capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(res_ok.returncode, 0, res_ok.stdout + res_ok.stderr)

        # Synthetic negative test: violate all 3 rules simultaneously
        bad_dir = self.root / "bad-world-deps"
        (bad_dir / "kits" / "world-sim").mkdir(parents=True)
        (bad_dir / "kits" / "physics").mkdir(parents=True)
        (bad_dir / "kits" / "terrain-biomes").mkdir(parents=True)
        (bad_dir / "worlds" / "demo").mkdir(parents=True)
        (bad_dir / "kits" / "world-sim" / "index.js").write_text(
            "import '@viz3d/kit-physics';\n", encoding="utf-8"
        )
        (bad_dir / "kits" / "physics" / "index.js").write_text(
            "import '../terrain-biomes/index.js';\n", encoding="utf-8"
        )
        (bad_dir / "kits" / "terrain-biomes" / "index.js").write_text(
            "export const x = 1;\n", encoding="utf-8"
        )
        (bad_dir / "worlds" / "demo" / "a.js").write_text(
            "import './b.js';\n", encoding="utf-8"
        )
        (bad_dir / "worlds" / "demo" / "b.js").write_text(
            "import './a.js';\n", encoding="utf-8"
        )

        res_bad = subprocess.run(
            [sys.executable, str(DEPS_CLI), str(bad_dir), "--json"],
            capture_output=True, text=True, timeout=20,
        )
        self.assertNotEqual(res_bad.returncode, 0)
        report = json.loads(res_bad.stdout)
        rules = {v["rule"] for v in report["violations"]}
        self.assertIn("L0_NO_UPWARD_DEP", rules)
        self.assertIn("L1_NO_LATERAL_DEP", rules)
        self.assertIn("DAG_NO_CYCLE", rules)


if __name__ == "__main__":
    unittest.main()
