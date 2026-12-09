import os
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import graph  # noqa: E402


class TestGraphLauncher(unittest.TestCase):
    def test_needs_build_detects_missing_and_stale_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp)
            src_dir = app_dir / "src"
            src_dir.mkdir(parents=True)
            (app_dir / "Cargo.toml").write_text("[package]\nname='demo'\n", encoding="utf-8")
            rs_file = src_dir / "main.rs"
            rs_file.write_text("fn main() {}\n", encoding="utf-8")

            bin_path = app_dir / "target" / "release" / graph.BIN_NAME
            self.assertTrue(graph.needs_build(app_dir, bin_path))

            bin_path.parent.mkdir(parents=True)
            bin_path.write_bytes(b"fake-bin")
            newer = rs_file.stat().st_mtime + 10.0
            os.utime(bin_path, (newer, newer))
            self.assertFalse(graph.needs_build(app_dir, bin_path))

            even_newer = newer + 10.0
            vendored = app_dir / "vendor" / "winit" / "src" / "window.rs"
            vendored.parent.mkdir(parents=True)
            (vendored.parent.parent / "Cargo.toml").touch()
            vendored.touch()
            os.utime(vendored, (even_newer, even_newer))
            self.assertTrue(graph.needs_build(app_dir, bin_path))

            os.utime(vendored, (newer, newer))
            os.utime(rs_file, (even_newer, even_newer))
            self.assertTrue(graph.needs_build(app_dir, bin_path))


if __name__ == "__main__":
    unittest.main()
