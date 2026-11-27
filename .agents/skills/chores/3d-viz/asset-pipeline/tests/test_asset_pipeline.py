"""验证 asset-pipeline 子技能的 manifest_sync 校验与 split-glb 授权护栏。"""
import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SUB_ROOT = Path(__file__).resolve().parents[1]
SYNC_CLI = SUB_ROOT / "scripts" / "manifest_sync.py"
VIZ3D_CLI = SUB_ROOT.parent / "scripts" / "viz3d.py"


def write_minimal_glb(path: Path, node_name: str = "TestRoot") -> int:
    gltf = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": node_name}],
        "meshes": [],
    }
    json_bytes = json.dumps(gltf).encode("utf-8")
    json_bytes += b" " * ((4 - (len(json_bytes) % 4)) % 4)
    total_len = 12 + 8 + len(json_bytes)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        struct.pack("<4sII", b"glTF", 2, total_len)
        + struct.pack("<I4s", len(json_bytes), b"JSON")
        + json_bytes
    )
    return total_len


class AssetPipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_split_glb_requires_consent_via_viz3d(self):
        res = subprocess.run(
            [sys.executable, str(VIZ3D_CLI), "split-glb", "--spec", "x.json", "--assets-dir", str(self.root)],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(res.returncode, 2)
        self.assertIn("--user-confirmed", res.stderr)

    def test_manifest_sync_passes_and_catches_missing_node(self):
        assets_dir = self.root / "assets"
        sz = write_minimal_glb(assets_dir / "props" / "cube.glb", "Demo_Cube")
        mpath = assets_dir / "manifest.json"
        doc = {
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
        mpath.write_text(json.dumps(doc), encoding="utf-8")
        ok = subprocess.run([sys.executable, str(SYNC_CLI), "--manifest", str(mpath)], capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

        doc["assets"]["props.cube"]["requiredNodes"] = ["Missing_Node"]
        mpath.write_text(json.dumps(doc), encoding="utf-8")
        bad = subprocess.run([sys.executable, str(SYNC_CLI), "--manifest", str(mpath)], capture_output=True, text=True)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("Missing_Node", bad.stdout)


if __name__ == "__main__":
    unittest.main()
