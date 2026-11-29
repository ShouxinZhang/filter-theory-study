"""验证独立纯骨骼动画库 build_anim_registry.py、viz3d.py anims、validate_anim_glb 与骨名映射契约。"""
from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urljoin

SUB_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SUB_ROOT / "scripts"
ANIM_REG_CLI = SCRIPTS_DIR / "build_anim_registry.py"
VIZ3D_CLI = SUB_ROOT.parent / "scripts" / "viz3d.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from export_anim_clip import validate_anim_glb  # noqa: E402
from retarget_bvh_to_rig import resolve_bone_mapping  # noqa: E402


def write_anim_glb(
    path: Path,
    clip_name: str,
    bones: list[str] | None = None,
    with_mesh: bool = False,
    loop_closed: bool = True,
    inject_nan: bool = False,
) -> int:
    """Write a minimal valid glTF 2.0 binary (.anim.glb) with FLOAT keyframe buffers."""
    bones = bones or ["Root", "Pelvis"]
    times = [0.0, 0.5, 1.0]
    rot_end = (0.0, 0.0, 0.0, 1.0) if loop_closed else (0.0, 0.70710678, 0.0, 0.70710678)
    rot_mid = (float("nan"), 0.0, 0.0, 1.0) if inject_nan else (0.0, 0.25881904, 0.0, 0.96592583)
    rots = [(0.0, 0.0, 0.0, 1.0), rot_mid, rot_end]

    bin_chunks = bytearray()
    t_off = len(bin_chunks)
    for t in times:
        bin_chunks.extend(struct.pack("<f", t))
    t_len = len(bin_chunks) - t_off

    r_off = len(bin_chunks)
    for q in rots:
        bin_chunks.extend(struct.pack("<4f", *q))
    r_len = len(bin_chunks) - r_off

    while len(bin_chunks) % 4 != 0:
        bin_chunks.append(0)

    nodes = [{"name": b} for b in bones]
    channels = []
    samplers = []
    for idx in range(len(bones)):
        samplers.append({"input": 0, "output": 1, "interpolation": "LINEAR"})
        channels.append({"sampler": idx, "target": {"node": idx, "path": "rotation"}})

    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": nodes,
        "meshes": [{"name": "ForbiddenMesh", "primitives": []}] if with_mesh else [],
        "buffers": [{"byteLength": len(bin_chunks)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": t_off, "byteLength": t_len},
            {"buffer": 0, "byteOffset": r_off, "byteLength": r_len},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": len(times),
                "type": "SCALAR",
                "min": [0.0],
                "max": [1.0],
            },
            {
                "bufferView": 1,
                "componentType": 5126,
                "count": len(rots),
                "type": "VEC4",
            },
        ],
        "animations": [{"name": clip_name, "channels": channels, "samplers": samplers}],
    }
    json_bytes = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    json_bytes += b" " * (-len(json_bytes) % 4)
    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_chunks)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        struct.pack("<4sII", b"glTF", 2, total_len)
        + struct.pack("<I4s", len(json_bytes), b"JSON")
        + json_bytes
        + struct.pack("<I4s", len(bin_chunks), b"BIN\x00")
        + bytes(bin_chunks)
    )
    return total_len


def write_ref_character_glb(path: Path, joint_names: list[str]) -> None:
    doc = {
        "asset": {"version": "2.0"},
        "nodes": [{"name": n} for n in joint_names],
        "skins": [{"joints": list(range(len(joint_names)))}],
    }
    json_bytes = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    json_bytes += b" " * (-len(json_bytes) % 4)
    total_len = 12 + 8 + len(json_bytes)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        struct.pack("<4sII", b"glTF", 2, total_len)
        + struct.pack("<I4s", len(json_bytes), b"JSON")
        + json_bytes
    )


class AnimRegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.web_dir = Path(self.tmp.name) / "web"
        self.rig_dir = self.web_dir / "animations" / "humanoid-87"
        self.clips_dir = self.rig_dir / "clips"
        self.clips_dir.mkdir(parents=True)

        (self.rig_dir / "rig_spec.json").write_text(
            json.dumps({"schema": "viz3d.rig-spec/1.0", "standard": "UE5-Manny-87", "boneCount": 87}),
            encoding="utf-8",
        )

    def _add_clip(
        self,
        clip_id: str,
        clip_name: str,
        *,
        ref_speed: float = 0.0,
        file_field: str | None = None,
        glb_clip_name: str | None = None,
        with_mesh: bool = False,
    ) -> Path:
        glb_path = self.clips_dir / f"{clip_id}.anim.glb"
        write_anim_glb(glb_path, glb_clip_name or clip_name, with_mesh=with_mesh)
        meta = {
            "schema": "viz3d.anim-clip/1.0",
            "id": clip_id,
            "name": clip_name,
            "label": f"{clip_name} Label",
            "file": file_field or glb_path.name,
            "duration": 1.0,
            "fps": 30,
            "loop": True,
            "layer": "base",
            "refSpeed": ref_speed,
            "overrideEmbedded": True,
            "tags": ["locomotion"],
        }
        (self.clips_dir / f"{clip_id}.anim.json").write_text(
            json.dumps(meta, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return glb_path

    def test_build_verify_and_viz3d_anims_relative_paths(self):
        run_glb = self._add_clip("run", "Run", ref_speed=5.2, file_field="./humanoid-87/clips/run.anim.glb")
        walk_glb = self._add_clip("walk", "Walk", ref_speed=1.65)
        idle_glb = self._add_clip("idle", "Idle", ref_speed=0.0)
        vault_glb = self._add_clip("vault", "Vault", ref_speed=3.0)

        res = subprocess.run(
            [sys.executable, str(ANIM_REG_CLI), "--web-dir", str(self.web_dir), "--verify"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

        reg_path = self.web_dir / "animations" / "registry.json"
        self.assertTrue(reg_path.is_file())
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        self.assertEqual(reg["schema"], "viz3d.anim-registry/1.0")
        self.assertTrue(reg["readOnly"])

        rig = reg["rigs"]["humanoid-87"]
        self.assertEqual(rig["standard"], "UE5-Manny-87")
        self.assertEqual(rig["boneCount"], 87)
        # Must be relative to animations/ (NO double animations/animations/ prefix!)
        self.assertEqual(rig["spec"], "./humanoid-87/rig_spec.json")
        self.assertEqual(
            urljoin("http://127.0.0.1/animations/registry.json", rig["spec"]),
            "http://127.0.0.1/animations/humanoid-87/rig_spec.json",
        )

        # Canonical order: idle, walk, run, then alphabetical
        self.assertEqual([c["id"] for c in rig["clips"]], ["idle", "walk", "run", "vault"])

        expected_glbs = {"idle": idle_glb, "walk": walk_glb, "run": run_glb, "vault": vault_glb}
        for clip in rig["clips"]:
            cid = clip["id"]
            self.assertFalse(clip["file"].startswith("./animations/"), f"Double prefix risk: {clip['file']}")
            self.assertEqual(clip["file"], f"./humanoid-87/clips/{cid}.anim.glb")
            self.assertEqual(
                urljoin("http://127.0.0.1/animations/registry.json", clip["file"]),
                f"http://127.0.0.1/animations/humanoid-87/clips/{cid}.anim.glb",
            )
            glb_file = expected_glbs[cid]
            self.assertEqual(clip["bytes"], glb_file.stat().st_size)
            self.assertEqual(clip["rev"], hashlib.sha256(glb_file.read_bytes()).hexdigest()[:12])

        by_id = {c["id"]: c for c in rig["clips"]}
        self.assertAlmostEqual(by_id["walk"]["refSpeed"], 1.65)
        self.assertAlmostEqual(by_id["run"]["refSpeed"], 5.2)

        # Invoke through top-level viz3d.py anims (--check must not overwrite registry.json)
        before_text = reg_path.read_text(encoding="utf-8")
        chk = subprocess.run(
            [sys.executable, str(VIZ3D_CLI), "anims", "--web-dir", str(self.web_dir), "--check"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)
        self.assertEqual(reg_path.read_text(encoding="utf-8"), before_text)

        # Legacy --web-root alias remains supported
        alias = subprocess.run(
            [sys.executable, str(VIZ3D_CLI), "anims", "--web-root", str(self.web_dir), "--verify"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(alias.returncode, 0, alias.stdout + alias.stderr)

    def test_verify_rejects_meshes_clip_mismatch_budget_and_duplicates(self):
        # 1. Mesh inside .anim.glb must fail
        self._add_clip("bad_mesh", "BadMesh", with_mesh=True)
        res_mesh = subprocess.run(
            [sys.executable, str(ANIM_REG_CLI), "--web-dir", str(self.web_dir), "--verify"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(res_mesh.returncode, 0)
        self.assertIn("Expected 0 meshes", res_mesh.stderr)
        (self.clips_dir / "bad_mesh.anim.json").unlink()
        (self.clips_dir / "bad_mesh.anim.glb").unlink()

        # 2. Mismatched clip name inside GLB must fail
        self._add_clip("walk", "Walk", glb_clip_name="WrongName")
        res_name = subprocess.run(
            [sys.executable, str(ANIM_REG_CLI), "--web-dir", str(self.web_dir), "--verify"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(res_name.returncode, 0)
        self.assertIn("not found in GLB animations", res_name.stderr)

        # Fix clip name and test --max-bytes budget enforcement
        self._add_clip("walk", "Walk")
        res_budget = subprocess.run(
            [sys.executable, str(ANIM_REG_CLI), "--web-dir", str(self.web_dir), "--verify", "--max-bytes", "64"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(res_budget.returncode, 0)
        self.assertIn("exceeds 64 byte budget", res_budget.stderr)

        # 3. Duplicate clip name across two sidecars must fail
        self._add_clip("walk_dup", "Walk")
        res_dup = subprocess.run(
            [sys.executable, str(ANIM_REG_CLI), "--web-dir", str(self.web_dir), "--verify"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(res_dup.returncode, 0)
        self.assertIn("Duplicate clip name", res_dup.stderr)

    def test_validate_anim_glb_and_retarget_bone_mapping(self):
        bones = ["Root", "Pelvis", "Spine01"]
        ok_glb = self.clips_dir / "clean.anim.glb"
        ref_glb = self.web_dir / "assets" / "char.glb"
        write_anim_glb(ok_glb, "Walk", bones=bones, loop_closed=True)
        write_ref_character_glb(ref_glb, bones + ["Head"])

        val = validate_anim_glb(
            glb_path=ok_glb,
            expected_clip_name="Walk",
            expected_bones=bones,
            expect_loop=True,
            ref_glb_path=ref_glb,
        )
        self.assertEqual(val["meshes"], 0)
        self.assertEqual(val["bones"], 3)
        self.assertEqual(val["nanCount"], 0)
        self.assertEqual(val["refParity"]["matchedJoints"], 3)

        # Open loop must fail when expect_loop=True
        open_glb = self.clips_dir / "open.anim.glb"
        write_anim_glb(open_glb, "Walk", bones=bones, loop_closed=False)
        with self.assertRaisesRegex(RuntimeError, "Loop closure error"):
            validate_anim_glb(open_glb, "Walk", bones, expect_loop=True)

        # NaN buffer values must fail
        nan_glb = self.clips_dir / "nan.anim.glb"
        write_anim_glb(nan_glb, "Walk", bones=bones, inject_nan=True)
        with self.assertRaisesRegex(RuntimeError, "NaN/Inf"):
            validate_anim_glb(nan_glb, "Walk", bones, expect_loop=False)

        # Bone mapping presets (Mixamo + CMU)
        mixamo_map = resolve_bone_mapping(
            ["mixamorig:Hips", "mixamorig:Spine", "mixamorig:LeftUpLeg", "mixamorig:RightFoot"],
            preset="auto",
        )
        self.assertEqual(mixamo_map["Pelvis"], "mixamorig:Hips")
        self.assertEqual(mixamo_map["Thigh.L"], "mixamorig:LeftUpLeg")
        self.assertEqual(mixamo_map["Foot.R"], "mixamorig:RightFoot")

        cmu_map = resolve_bone_mapping(["Hips", "LowerBack", "lThigh", "rShin", "lFoot"], preset="cmu")
        self.assertEqual(cmu_map["Pelvis"], "Hips")
        self.assertEqual(cmu_map["Spine01"], "LowerBack")
        self.assertEqual(cmu_map["Thigh.L"], "lThigh")
        self.assertEqual(cmu_map["Shin.R"], "rShin")


if __name__ == "__main__":
    unittest.main()
