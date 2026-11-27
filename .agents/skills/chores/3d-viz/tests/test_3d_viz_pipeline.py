"""验证 chores/3d-viz 融合后的统一 CLI、原子清单校验、X Dark 图鉴脚手架与风格护栏。"""
import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
VIZ3D = SKILL_ROOT / "scripts" / "viz3d.py"


def write_minimal_glb(path: Path, node_name: str = "TestRoot") -> int:
    gltf = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": node_name}],
        "meshes": [],
    }
    json_bytes = json.dumps(gltf).encode("utf-8")
    pad = (4 - (len(json_bytes) % 4)) % 4
    json_bytes += b" " * pad
    total_len = 12 + 8 + len(json_bytes)
    header = struct.pack("<4sII", b"glTF", 2, total_len)
    chunk_hdr = struct.pack("<I4s", len(json_bytes), b"JSON")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + chunk_hdr + json_bytes)
    return total_len


class Viz3DPipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(VIZ3D), *map(str, args)],
            capture_output=True,
            text=True,
            timeout=20,
        )

    def test_split_glb_requires_user_consent(self):
        res = self.run_cli("split-glb", "--spec", "x.json", "--assets-dir", self.root)
        self.assertEqual(res.returncode, 2)
        self.assertIn("--user-confirmed", res.stderr)

    def test_scaffold_gallery_passes_frontend_style_lint_and_js_check(self):
        web_dir = self.root / "web"
        res = self.run_cli(
            "scaffold-gallery",
            web_dir,
            "--theme", "x-dark",
            "--with-core",
            "--title", "Unit Test 3D Gallery",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((web_dir / "gallery.html").is_file())
        self.assertTrue((web_dir / "styles" / "tokens.css").is_file())
        self.assertTrue((web_dir / "styles" / "gallery.css").is_file())
        self.assertTrue((web_dir / "src" / "core" / "asset_registry.js").is_file())
        self.assertIn("Unit Test 3D Gallery", (web_dir / "gallery.html").read_text(encoding="utf-8"))

        # Must pass chores/frontend-style lint with 0 violations!
        lint_res = self.run_cli("lint", web_dir / "styles")
        self.assertEqual(lint_res.returncode, 0, lint_res.stdout + lint_res.stderr)

        # All scaffolded JS modules must pass node --check
        for jf in (web_dir / "src").rglob("*.js"):
            chk = subprocess.run(["node", "--check", str(jf)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, f"{jf}: {chk.stderr}")

    def test_manifest_sync_validates_glb_contract_and_detects_missing_node(self):
        assets_dir = self.root / "assets"
        glb = assets_dir / "props" / "cube.glb"
        sz = write_minimal_glb(glb, "Demo_Cube")
        manifest = {
            "schemaVersion": "2.0.0",
            "baseUrl": "./assets",
            "assets": {
                "props.cube": {
                    "path": "props/cube.glb",
                    "url": "./assets/props/cube.glb",
                    "bytes": sz,
                    "meshes": 0,
                    "triangles": 0,
                    "requiredNodes": ["Demo_Cube"],
                }
            },
        }
        mpath = assets_dir / "manifest.json"
        mpath.write_text(json.dumps(manifest), encoding="utf-8")

        ok_res = self.run_cli("sync", "--manifest", mpath)
        self.assertEqual(ok_res.returncode, 0, ok_res.stdout + ok_res.stderr)

        # Break contract and ensure sync catches it
        manifest["assets"]["props.cube"]["requiredNodes"] = ["Missing_Node"]
        mpath.write_text(json.dumps(manifest), encoding="utf-8")
        fail_res = self.run_cli("sync", "--manifest", mpath)
        self.assertNotEqual(fail_res.returncode, 0)
        self.assertIn("Missing_Node", fail_res.stdout)


if __name__ == "__main__":
    unittest.main()
