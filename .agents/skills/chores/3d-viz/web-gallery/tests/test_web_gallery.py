"""验证 web-gallery 子技能生成的 X Dark 图鉴通过 frontend-style lint 与 node --check。"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SUB_ROOT = Path(__file__).resolve().parents[1]
SCAFFOLD_CLI = SUB_ROOT / "scripts" / "scaffold_gallery.py"
FS_LINT_CLI = SUB_ROOT.parents[1] / "frontend-style" / "scripts" / "frontend_style.py"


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
        self.assertTrue((web_dir / "styles" / "tokens.css").is_file())
        self.assertTrue((web_dir / "styles" / "gallery.css").is_file())
        self.assertTrue((web_dir / "src" / "core" / "asset_registry.js").is_file())

        lint = subprocess.run([sys.executable, str(FS_LINT_CLI), "lint", str(web_dir / "styles")], capture_output=True, text=True)
        self.assertEqual(lint.returncode, 0, lint.stdout + lint.stderr)

        for jf in (web_dir / "src").rglob("*.js"):
            chk = subprocess.run(["node", "--check", str(jf)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, f"{jf}: {chk.stderr}")


if __name__ == "__main__":
    unittest.main()
