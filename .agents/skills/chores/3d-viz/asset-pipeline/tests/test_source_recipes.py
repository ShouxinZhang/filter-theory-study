"""从外部 CLI 验证源码登记、依赖遍历、旧条目兼容和产物校验。"""
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "scripts/source_recipes.py"


class WheelPilotTests(unittest.TestCase):
    def test_registered_dependencies_match_wheel_imports(self):
        # Detect new implementation dependencies before reverse lookups become stale.
        root = next(p for p in CLI.parents if (p / "modeling/registry.json").is_file())
        index = json.loads((root / "modeling/registry.json").read_text())
        modules = {key: value for key, value in index["modules"].items()
                   if Path(value["path"]).parent == Path("modeling/wheel17")}
        by_name = {Path(value["path"]).stem: key for key, value in modules.items()}
        self.assertTrue(by_name)
        for key, module in modules.items():
            with self.subTest(module=key):
                tree = ast.parse((root / module["path"]).read_text())
                imports = {by_name[node.module] for node in ast.walk(tree)
                           if isinstance(node, ast.ImportFrom) and node.level == 1}
                self.assertEqual(imports, set(module["dependsOn"]))


class SourceRecipeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "repo"
        model = self.root / "modeling"
        model.mkdir(parents=True)
        self.registry = {"schema": "viz3d.sources/1", "modules": {}, "recipes": {}}
        self.inputs = {}
        for key, depends_on in [("shape", []), ("rubber", ["shape"]), ("rim", ["shape"])]:
            path = "modeling/" + key + ".py"
            (self.root / path).touch()
            self.registry["modules"][key] = {"role": "geometry", "path": path, "dependsOn": depends_on}
        for kind in ("rubber", "rim"):
            asset = "vehicles." + kind
            entrypoint = self.registry["modules"][kind]["path"]
            self.registry["recipes"][asset] = "modeling/" + kind + ".json"
            self.inputs[asset] = {
                "assetId": asset, "entrypoint": entrypoint, "modules": [kind],
                "argv": ["python3", entrypoint, "{output}"], "release": "v1", "units": "m",
                "parameters": {}, "environment": {"python": "3"},
                "output": {"file": kind + ".glb", "sha256": hashlib.sha256(kind.encode()).hexdigest()},
            }

    def cli(self, *args, error=None):
        (self.root / "modeling/registry.json").write_text(json.dumps(self.registry))
        for key, recipe in self.inputs.items():
            (self.root / self.registry["recipes"][key]).write_text(json.dumps(recipe))
        result = subprocess.run(
            [sys.executable, str(CLI), "--root", str(self.root), *map(str, args)], capture_output=True, text=True,
        )
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def test_lookup_legacy_and_reverse(self):
        self.assertEqual(self.cli("check"), {"modules": 3, "recipes": 2, "valid": True})
        self.assertFalse(self.cli("asset", "vehicles.legacy")["registered"])
        self.assertEqual([m["id"] for m in self.cli("asset", "vehicles.rubber")["modules"]], ["shape", "rubber"])
        self.assertEqual(self.cli("consumers", "rubber")["assets"], ["vehicles.rubber"])
        self.assertEqual(self.cli("consumers", "shape")["assets"], ["vehicles.rim", "vehicles.rubber"])

    def test_unknown_dependency_and_cycle(self):
        self.registry["modules"]["shape"]["dependsOn"] = ["missing"]
        self.cli("check", error="未登记的模块 missing")
        self.registry["modules"]["shape"]["dependsOn"] = ["rim"]
        self.cli("check", error="循环")

    def test_escape_or_missing_input(self):
        self.registry["modules"]["rubber"]["path"] = "../outside.py"
        self.cli("check", error="相对路径")
        self.registry["modules"]["rubber"]["path"] = "modeling/missing.py"
        self.cli("check", error="找不到文件")

    def test_recipe_identity_and_entry(self):
        self.inputs["vehicles.rubber"]["assetId"] = "vehicles.other"
        self.cli("check", error="assetId 不匹配")
        self.inputs["vehicles.rubber"]["assetId"] = "vehicles.rubber"
        self.inputs["vehicles.rubber"]["entrypoint"] = "modeling/rim.py"
        self.cli("check", error="入口文件")

    def test_verify_sha_and_symlink_escape(self):
        self.cli("verify", "vehicles.legacy", self.root, error="尚未登记")
        self.cli("verify", "vehicles.rubber", self.root, error="找不到文件")
        artifact = self.root / "rubber.glb"
        artifact.write_bytes(b"rubber")
        self.assertTrue(self.cli("verify", "vehicles.rubber", self.root)["digestMatches"])
        artifact.write_bytes(b"altered")
        self.cli("verify", "vehicles.rubber", self.root, error="SHA-256 不匹配")
        outside = self.root.parent / artifact.name
        artifact.rename(outside)
        artifact.symlink_to(outside)
        self.cli("verify", "vehicles.rubber", self.root, error="越出根目录")


if __name__ == "__main__":
    unittest.main()
