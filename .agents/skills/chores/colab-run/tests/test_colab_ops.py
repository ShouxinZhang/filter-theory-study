"""Unit tests for chores/colab-run/scripts/colab_ops.py."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
import colab_ops  # noqa: E402


class ColabOpsTest(unittest.TestCase):
    def test_sync_drive_upsert_and_zero_local_footprint(self):
        with tempfile.TemporaryDirectory() as td:
            state_file = Path(td) / "state.json"
            created_tmp_files: list[Path] = []

            def fake_run(cmd, **kwargs):
                if cmd[1:4] == ["--auth", "adc", "download"]:
                    dst = Path(cmd[-1])
                    dst.write_bytes(b"ckpt-bytes-123")
                    created_tmp_files.append(dst)
                    return mock.Mock(returncode=0, stdout="", stderr="")
                if cmd[0:3] == [colab_ops.GDRIVE_BIN, "mutate", "upload"]:
                    return mock.Mock(returncode=0, stdout="Uploaded: f (ID: FILE_ID_001)\n", stderr="")
                if cmd[0:3] == [colab_ops.GDRIVE_BIN, "mutate", "update"]:
                    return mock.Mock(returncode=0, stdout="Updated\n", stderr="")
                raise AssertionError(f"Unexpected cmd: {cmd}")

            with mock.patch("subprocess.run", side_effect=fake_run) as mrun:
                rc1 = colab_ops.main([
                    "sync-drive", "-s", "exp1",
                    "--drive-folder-id", "FOLDER_X",
                    "--state-file", str(state_file),
                    "--remote-paths", "/content/runs/task1/checkpoint.pt",
                ])
                self.assertEqual(rc1, 0)
                st = json.loads(state_file.read_text(encoding="utf-8"))
                self.assertEqual(st["/content/runs/task1/checkpoint.pt"]["id"], "FILE_ID_001")
                # Second sync must call update in-place rather than upload
                rc2 = colab_ops.main([
                    "sync-drive", "-s", "exp1",
                    "--drive-folder-id", "FOLDER_X",
                    "--state-file", str(state_file),
                    "--remote-paths", "/content/runs/task1/checkpoint.pt",
                ])
                self.assertEqual(rc2, 0)
                cmds = [call.args[0] for call in mrun.call_args_list]
                self.assertTrue(any(c[:3] == [colab_ops.GDRIVE_BIN, "mutate", "upload"] for c in cmds))
                self.assertTrue(any(c[:4] == [colab_ops.GDRIVE_BIN, "mutate", "update", "FILE_ID_001"] for c in cmds))
                # Verify zero local temp files remain
                for p in created_tmp_files:
                    self.assertFalse(p.exists())
                    self.assertFalse(p.parent.exists())

    def test_restore_drive_cleans_temp_and_uploads(self):
        with tempfile.TemporaryDirectory() as td:
            state_file = Path(td) / "state.json"
            state_file.write_text(json.dumps({
                "/content/runs/t1/checkpoint.pt": {"id": "FID_1", "remote_path": "/content/runs/t1/checkpoint.pt"}
            }), encoding="utf-8")
            seen_tmps: list[Path] = []

            def fake_run(cmd, **kwargs):
                if cmd[:3] == [colab_ops.GDRIVE_BIN, "readonly", "download"]:
                    dst = Path(cmd[-1])
                    dst.write_bytes(b"restored")
                    seen_tmps.append(dst)
                return mock.Mock(returncode=0, stdout="", stderr="")

            with mock.patch("subprocess.run", side_effect=fake_run) as mrun:
                rc = colab_ops.main(["restore-drive", "-s", "exp1", "--state-file", str(state_file)])
                self.assertEqual(rc, 0)
                cmds = [call.args[0] for call in mrun.call_args_list]
                self.assertTrue(any(c[1:4] == ["--auth", "adc", "upload"] for c in cmds))
                for p in seen_tmps:
                    self.assertFalse(p.exists())
                    self.assertFalse(p.parent.exists())

    def test_status_parses_json_payload(self):
        out = 'COLAB_STATUS_JSON:{"gpu": "RTX PRO 6000, 90%, 10000 MiB", "tasks": {"t1": {"pid": 42, "alive": true}}}\n'
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=0, stdout=out, stderr="")):
            self.assertEqual(colab_ops.main(["status", "-s", "exp1", "--pids-json", "/content/pids.json"]), 0)


if __name__ == "__main__":
    unittest.main()
