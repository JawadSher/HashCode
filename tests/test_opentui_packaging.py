import os
from pathlib import Path
import tempfile
import unittest
import zipfile

from coding_agent import opentui_launcher


class OpenTuiPackagingTests(unittest.TestCase):
    def test_bun_assets_are_pinned_and_x64_hash_matches_documented_release(self):
        self.assertEqual(opentui_launcher.BUN_VERSION, "1.5.0")
        self.assertEqual(
            opentui_launcher.BUN_ASSETS["x64"][1],
            "a0d14cdac6a3b97cb232fa0786fd371f2634241067e3e6b7f0ed73dcb3054511",
        )
        self.assertEqual(
            opentui_launcher.BUN_ASSETS["arm64"][1],
            "57487677cf4310a3770b6eab8758611cb267a40b50df5f13eefd0bcdff2e42c5",
        )

    def test_packaged_frontend_assets_are_discoverable_in_source_checkout(self):
        frontend = opentui_launcher.packaged_frontend()
        self.assertTrue((frontend / "package.json").is_file())
        self.assertTrue((frontend / "package-lock.json").is_file())
        self.assertTrue((frontend / "src" / "main.tsx").is_file())

    def test_prepare_frontend_copies_source_to_isolated_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            prepared = opentui_launcher.prepare_frontend(Path(temp))
            self.assertTrue((prepared / "package.json").is_file())
            self.assertTrue((prepared / "package-lock.json").is_file())
            self.assertTrue((prepared / "src" / "main.tsx").is_file())
            self.assertNotEqual(prepared, opentui_launcher.packaged_frontend())

    def test_built_wheel_contains_frontend_and_launcher(self):
        dist = Path(__file__).resolve().parents[1] / "dist"
        wheels = list(dist.glob("hashcode_cli-*.whl"))
        if not wheels:
            self.skipTest("wheel not built")
        with zipfile.ZipFile(wheels[-1]) as wheel:
            names = set(wheel.namelist())
        self.assertIn("coding_agent/opentui_launcher.py", names)
        self.assertIn("coding_agent/opentui_ui/package.json", names)
        self.assertIn("coding_agent/opentui_ui/package-lock.json", names)
        self.assertIn("coding_agent/opentui_ui/src/main.tsx", names)


if __name__ == "__main__":
    unittest.main()
