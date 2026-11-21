"""WEB-18 permanent browser service: no timeout, exact rollback boundary."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_persistent_chromium.py")
SPEC = importlib.util.spec_from_file_location("web18_persistent_chromium", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class PermanentBrowserTests(unittest.TestCase):
    def test_persistent_unit_keeps_private_cdp_and_no_two_hour_timeout(self):
        unit = mod.unit_text()
        self.assertIn("RuntimeMaxSec=infinity", unit)
        self.assertIn("Restart=always", unit)
        self.assertIn("RuntimeDirectory=ae-web18-chromium", unit)
        self.assertIn("PrivateTmp=no", unit)
        self.assertIn("WantedBy=multi-user.target", unit)
        self.assertIn("User=ae-runtime", unit)
        self.assertIn("--remote-debugging-address=127.0.0.1", unit)
        self.assertIn("--user-data-dir=/opt/ai-agent-engine/owner-web18-chromium-2", unit)
        self.assertNotIn("--remote-debugging-address=0.0.0.0", unit)

    def test_success_installs_only_one_unit_without_profile_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            unit_path = Path(directory) / mod.UNIT
            with patch.object(mod, "UNIT_PATH", unit_path), \
                    patch.object(mod, "preflight"), \
                    patch.object(mod, "installed_cdp", return_value=(True, False)), \
                    patch.object(mod, "baseline"), \
                    patch.object(mod, "command", return_value=True) as command, \
                    patch.dict(mod.os.environ, {"AE_REQUEST_ID": "a" * 32}):
                mod.install()
            self.assertEqual(unit_path.read_text(), mod.unit_text())
            self.assertIn("enable", command.call_args_list[1].args[0])

    def test_failed_start_removes_only_new_unit(self):
        with tempfile.TemporaryDirectory() as directory:
            unit_path = Path(directory) / mod.UNIT
            with patch.object(mod, "UNIT_PATH", unit_path), \
                    patch.object(mod, "preflight"), \
                    patch.object(mod, "command", side_effect=[True, False, True, True]) \
                    as command, \
                    patch.dict(mod.os.environ, {"AE_REQUEST_ID": "b" * 32}):
                with self.assertRaisesRegex(RuntimeError, "could not start"):
                    mod.install()
            self.assertFalse(unit_path.exists())
            self.assertEqual(command.call_args_list[2].args[0], [
                "/usr/bin/systemctl", "disable", "--now", mod.UNIT])


if __name__ == "__main__":
    unittest.main()
