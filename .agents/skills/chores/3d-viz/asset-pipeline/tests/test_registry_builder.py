"""验证 asset-pipeline 的单资产分片初始化与只读 registry.json v3.0.0 聚合契约。"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SUB_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_CLI = SUB_ROOT / "scripts" / "build_registry.py"
VIZ3D_CLI = SUB_ROOT.parent / "scripts" / "viz3d.py"


class RegistryBuilderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.web_dir = Path(self.tmp.name) / "web"
        (self.web_dir / "assets").mkdir(parents=True)
        (self.web_dir / "kits").mkdir(parents=True)
        (self.web_dir / "kits" / "importmap.json").write_text(
            json.dumps(
                {
                    "imports": {
                        "three": "./vendor/package/build/three.module.js",
                        "@viz3d/kit-registry": "./kits/registry/index.js",
                    }
                }
            ),
            encoding="utf-8",
        )
        self.manifest_path = self.web_dir / "assets" / "manifest.json"
        self.manifest_doc = {
            "schemaVersion": "2.0.0",
            "categories": [
                {"id": "vehicles", "name": "载具"},
                {"id": "combat", "name": "作战"},
            ],
            "assets": {
                "vehicles.demo_tank": {
                    "id": "vehicles.demo_tank",
                    "name": "演示坦克",
                    "category": "vehicles",
                    "subcategory": "tracked",
                    "path": "vehicles/demo_tank.glb",
                    "url": "./assets/vehicles/demo_tank.glb",
                    "bytes": 1024,
                    "meshes": 3,
                    "triangles": 420,
                    "requiredNodes": ["Hull", "Turret"],
                    "sourceRecipe": "modeling/recipes/demo.json",
                    "capabilities": {"badges": ["履带试驾"]},
                },
                "combat.weapons.demo": {
                    "id": "combat.weapons.demo",
                    "name": "演示武器",
                    "category": "combat",
                    "subcategory": "weapons",
                    "path": "combat/weapons/demo.glb",
                    "url": "./assets/combat/weapons/demo.glb",
                    "bytes": 512,
                    "meshes": 1,
                    "triangles": 120,
                    "requiredNodes": ["Root"],
                },
                "combat.props.demo": {
                    "id": "combat.props.demo",
                    "name": "演示道具",
                    "category": "combat",
                    "subcategory": "props",
                    "path": "combat/props/demo.glb",
                    "url": "./assets/combat/props/demo.glb",
                    "bytes": 256,
                    "meshes": 1,
                    "triangles": 64,
                    "requiredNodes": ["Prop"],
                },
            },
        }
        self.manifest_path.write_text(
            json.dumps(self.manifest_doc, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def test_bootstrap_sync_and_entry_probing_via_viz3d(self):
        # 1. Bootstrap + sync via build_registry.py
        res = subprocess.run(
            [sys.executable, str(REGISTRY_CLI), "--web-dir", str(self.web_dir), "--bootstrap", "--sync"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

        # Verify collision-free shard directories
        tank_shard = self.web_dir / "items" / "vehicles" / "demo_tank"
        self.assertTrue((tank_shard / "asset.json").is_file())
        self.assertTrue((self.web_dir / "items" / "combat" / "demo" / "asset.json").is_file())
        self.assertTrue((self.web_dir / "items" / "combat" / "props__demo" / "asset.json").is_file())

        # 2. Add showcase.js, playtest.js, composition.json to tank shard and sync via viz3d.py registry
        (tank_shard / "showcase.js").write_text("export default { id: 'vehicles.demo_tank' };\n", encoding="utf-8")
        (tank_shard / "playtest.js").write_text("export default { id: 'vehicles.demo_tank' };\n", encoding="utf-8")
        (tank_shard / "composition.json").write_text('{"version":1,"root":"r","nodes":[{"id":"r","label":"R"}]}\n', encoding="utf-8")

        res2 = subprocess.run(
            [sys.executable, str(VIZ3D_CLI), "registry", "--web-dir", str(self.web_dir), "--sync"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)

        reg = json.loads((self.web_dir / "assets" / "registry.json").read_text(encoding="utf-8"))
        self.assertEqual(reg["schema"], "viz3d.registry/3.0.0")
        self.assertEqual(reg["schemaVersion"], "3.0.0")
        self.assertTrue(reg["readOnly"])
        self.assertEqual(reg["totalAssets"], 3)
        self.assertIn("@viz3d/kit-registry", reg["importmap"]["imports"])

        by_id = {a["id"]: a for a in reg["assets"]}
        tank = by_id["vehicles.demo_tank"]
        self.assertEqual(tank["shard"], "./items/vehicles/demo_tank")
        self.assertEqual(tank["entries"]["showcase"], "./items/vehicles/demo_tank/showcase.js")
        self.assertEqual(tank["entries"]["playtest"], "./items/vehicles/demo_tank/playtest.js")
        self.assertEqual(tank["entries"]["composition"], "./items/vehicles/demo_tank/composition.json")
        self.assertEqual(tank["composition"], "./items/vehicles/demo_tank/composition.json")

        # Shard asset.json should also be updated with probed entries
        tank_shard_doc = json.loads((tank_shard / "asset.json").read_text(encoding="utf-8"))
        self.assertEqual(tank_shard_doc["entries"], tank["entries"])
        self.assertEqual(tank_shard_doc["sourceRecipe"], "modeling/recipes/demo.json")
        self.assertEqual(tank["sourceRecipe"], tank_shard_doc["sourceRecipe"])

        # Static asset has null entries
        static_item = by_id["combat.props.demo"]
        self.assertNotIn("sourceRecipe", static_item)
        self.assertIsNone(static_item["entries"]["showcase"])
        self.assertIsNone(static_item["entries"]["playtest"])

    def test_duplicate_id_and_manifest_drift_are_rejected(self):
        subprocess.run(
            [sys.executable, str(REGISTRY_CLI), "--web-dir", str(self.web_dir), "--bootstrap", "--sync"],
            check=True,
            capture_output=True,
            text=True,
        )

        # Introduce manifest drift (extra shard not in manifest)
        extra_shard = self.web_dir / "items" / "vehicles" / "extra_buggy"
        extra_shard.mkdir(parents=True)
        (extra_shard / "asset.json").write_text(
            json.dumps(
                {
                    "schema": "viz3d.asset/3.0.0",
                    "id": "vehicles.extra_buggy",
                    "name": "新增越野车",
                    "category": "vehicles",
                    "path": "vehicles/extra_buggy.glb",
                    "glb": "./assets/vehicles/extra_buggy.glb",
                }
            ),
            encoding="utf-8",
        )
        drift = subprocess.run(
            [sys.executable, str(REGISTRY_CLI), "--web-dir", str(self.web_dir), "--sync"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(drift.returncode, 2)
        self.assertIn("VERIFY FAIL", drift.stderr)

        # --no-verify allows shard-first workflows without legacy manifest
        no_verify = subprocess.run(
            [sys.executable, str(REGISTRY_CLI), "--web-dir", str(self.web_dir), "--sync", "--no-verify"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(no_verify.returncode, 0, no_verify.stderr)

        # Duplicate asset ID must fail even with --no-verify
        dup_shard = self.web_dir / "items" / "vehicles" / "dup_tank"
        dup_shard.mkdir(parents=True)
        (dup_shard / "asset.json").write_text(
            json.dumps({"schema": "viz3d.asset/3.0.0", "id": "vehicles.demo_tank", "name": "重复"}),
            encoding="utf-8",
        )
        dup = subprocess.run(
            [sys.executable, str(REGISTRY_CLI), "--web-dir", str(self.web_dir), "--sync", "--no-verify"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(dup.returncode, 0)
        self.assertIn("Duplicate asset id", dup.stderr)

    def test_bidirectional_composition_relations(self):
        # Bootstrap shards first
        subprocess.run(
            [sys.executable, str(REGISTRY_CLI), "--web-dir", str(self.web_dir), "--bootstrap", "--sync"],
            check=True,
            capture_output=True,
            text=True,
        )

        # vehicles.demo_tank (assembly) -> 2x weapon_pod (intermediate node) -> 3x combat.weapons.demo (atomic_part)
        #                               -> 1x self-ref cycle guard
        # combat.props.demo remains standalone
        tank_shard = self.web_dir / "items" / "vehicles" / "demo_tank"
        (tank_shard / "thumb.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBP")
        (tank_shard / "composition.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "root": "vehicles.demo_tank",
                    "nodes": [
                        {
                            "id": "vehicles.demo_tank",
                            "label": "演示坦克",
                            "thumbnail": "thumb.webp",
                            "children": [
                                {"slot": "pod_group", "ref": "weapon_pod", "count": 2},
                                {"slot": "self_guard", "ref": "vehicles.demo_tank", "count": 1},
                            ],
                        },
                        {
                            "id": "weapon_pod",
                            "label": "武器挂架",
                            "children": [
                                {"slot": "launcher", "ref": "combat.weapons.demo", "count": 3},
                            ],
                        },
                        {
                            "id": "combat.weapons.demo",
                            "label": "演示武器",
                        },
                    ],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        res = subprocess.run(
            [sys.executable, str(REGISTRY_CLI), "--web-dir", str(self.web_dir), "--sync"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("dependsOn=1, usedBy=1", res.stdout)

        reg = json.loads((self.web_dir / "assets" / "registry.json").read_text(encoding="utf-8"))
        by_id = {a["id"]: a for a in reg["assets"]}

        tank = by_id["vehicles.demo_tank"]
        self.assertEqual(
            tank["compositionMeta"],
            {"role": "assembly", "dependsOnCount": 1, "usedByCount": 0},
        )
        self.assertEqual(tank["dependsOn"], [{"id": "combat.weapons.demo", "count": 6}])
        self.assertEqual(tank["usedBy"], [])

        weapon = by_id["combat.weapons.demo"]
        self.assertEqual(
            weapon["compositionMeta"],
            {"role": "atomic_part", "dependsOnCount": 0, "usedByCount": 1},
        )
        self.assertEqual(weapon["dependsOn"], [])
        self.assertEqual(
            weapon["usedBy"],
            [
                {
                    "id": "vehicles.demo_tank",
                    "title": "演示坦克",
                    "category": "vehicles",
                    "count": 6,
                    "thumbnail": "./items/vehicles/demo_tank/thumb.webp",
                }
            ],
        )

        prop = by_id["combat.props.demo"]
        self.assertEqual(
            prop["compositionMeta"],
            {"role": "standalone", "dependsOnCount": 0, "usedByCount": 0},
        )
        self.assertEqual(prop["dependsOn"], [])
        self.assertEqual(prop["usedBy"], [])


if __name__ == "__main__":
    unittest.main()
