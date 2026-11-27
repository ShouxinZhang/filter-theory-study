"""Exercise composition validation through the same CLI used to publish a catalog."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "scripts/manifest_sync.py"


def triangle_file(path, nodes=None):
    geometry = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    gltf = {
        "asset": {"version": "2.0"},
        "scenes": [{"nodes": [0]}],
        "nodes": nodes or [{"name": "Assembly", "children": [1]}, {"name": "Seat", "mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "type": "VEC3", "count": 3, "min": [0, 0, 0], "max": [1, 1, 0]}],
        "bufferViews": [{"buffer": 0, "byteLength": len(geometry)}],
        "buffers": [{"byteLength": len(geometry)}],
    }
    doc = json.dumps(gltf).encode()
    doc += b" " * (-len(doc) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(doc) + len(geometry))
                     + struct.pack("<I4s", len(doc), b"JSON") + doc
                     + struct.pack("<I4s", len(geometry), b"BIN\0") + geometry)


class CompositionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.site = Path(self.temp.name) / "web"
        self.assets = self.site / "assets"
        self.packs = self.site / "packs"
        self.assets.mkdir(parents=True)
        self.packs.mkdir()
        self.manifest = self.assets / "manifest.json"
        self.manifest.write_text(json.dumps({"assets": {"house": {"path": "house.glb", "composition": "../packs/parts.json"}}}))
        triangle_file(self.assets / "house.glb")
        triangle_file(self.assets / "seat.glb")
        self.seat = {"id": "seat", "label": "座椅", "preview": {"file": "../assets/seat.glb", "node": "Seat"}}
        self.room = {"id": "room", "label": "户型", "children": [{"slot": "living", "label": "起居室", "ref": "seat"}]}
        self.house = {"id": "house", "label": "整楼", "children": [
            {"slot": "east", "label": "东户", "ref": "room"},
            {"slot": "west", "label": "西户", "ref": "room"},
            {"slot": "showroom", "label": "展厅座椅", "ref": "seat"},
        ]}
        self.graph = {"version": 1, "root": "house", "nodes": [self.house, self.room, self.seat]}

    def verify(self, error=None):
        (self.packs / "parts.json").write_text(json.dumps(self.graph))
        result = subprocess.run([sys.executable, str(CLI), "--manifest", str(self.manifest)], capture_output=True, text=True)
        if error:
            self.assertNotEqual(0, result.returncode)
            self.assertIn(error, result.stdout)
        else:
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_shared_parts_and_repeated_placements(self):
        self.verify()
        self.seat["preview"]["node"] = "Assembly"
        self.verify()
        del self.seat["preview"]["node"]
        self.verify()

    def test_cycle(self):
        self.seat["children"] = [{"slot": "back", "label": "loop", "ref": "house"}]
        self.verify("cycle")

    def test_unknown_unreachable_duplicate(self):
        self.house["children"][0]["ref"] = "unknown"
        self.verify("Unknown prototype")
        self.house["children"][0]["ref"] = "room"
        self.graph["nodes"].append(dict(self.seat, id="unused"))
        self.verify("Unreachable")
        self.graph["nodes"][-1]["id"] = "room"
        self.verify("Duplicate prototype")

    def test_duplicate_slots_and_leaf_preview(self):
        self.house["children"][1]["slot"] = "east"
        self.verify("Duplicate instance slot")
        self.house["children"][1]["slot"] = "west"
        del self.seat["preview"]
        self.verify("requires a geometry preview")

    def test_missing_resource_and_selector(self):
        self.seat["thumbnail"] = "absent.webp"
        self.verify("absent.webp")
        del self.seat["thumbnail"]
        self.seat["preview"]["node"] = "SeatReplacement"
        self.verify("found 0")
        self.seat["preview"]["file"] = "missing.glb"
        self.verify("missing.glb")

    def test_resources_stay_within_site(self):
        for ref in ["https://example.org/m.glb", "//example.org/m.glb", "\\escape.glb", "%2e%2e/m.glb", "/a.glb"]:
            with self.subTest(ref):
                self.seat["preview"]["file"] = ref
                self.verify("relative local path")
        self.seat["preview"]["file"] = "../../outside.glb"
        self.verify("escapes site root")

    def test_default_scene_and_ambiguous_nodes(self):
        for nodes, expected in [
            ([{"name": "Seat"}, {"name": "Elsewhere", "mesh": 0}], "No geometry"),
            ([{"name": "Empty"}, {"name": "Seat", "mesh": 0}], "No geometry"),
            ([{"name": "Seat", "children": [1]}, {"name": "Seat", "mesh": 0}], "found 2"),
        ]:
            with self.subTest(nodes):
                triangle_file(self.assets / "seat.glb", nodes)
                self.verify(expected)

    def test_orphan_file(self):
        triangle_file(self.assets / "unused.glb")
        self.verify("ORPHAN GLB")


if __name__ == "__main__":
    unittest.main()
