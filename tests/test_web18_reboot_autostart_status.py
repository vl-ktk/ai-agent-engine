"""WEB-18 boot status inspects only known units and pinned source files."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_reboot_autostart_status.py")
SPEC = importlib.util.spec_from_file_location("web18_reboot_autostart_status", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class RebootStatusTests(unittest.TestCase):
    def test_allowlisted_readonly_systemctl_calls(self):
        with patch.object(mod.subprocess, "run") as proc:
            proc.return_value.returncode = 0
            self.assertTrue(mod.quiet_systemctl("is-enabled", "test.service"))
        self.assertEqual(proc.call_args.args[0], [
            "/usr/bin/systemctl", "is-enabled", "--quiet", "test.service"])
        with self.assertRaises(ValueError):
            mod.quiet_systemctl("stop", "test.service")

    def test_status_never_sends_or_modifies_browser(self):
        source = SOURCE.read_text(encoding="utf-8")
        for expected in ('"actual_reboot_tested": False',
                         '"original_unlimited_gui_healthy"',
                         '"unit_enabled_for_reboot"',
                         '"pinned_source_files_match"',
                         "browser.baseline()", "installer.current_browser_healthy()"):
            self.assertIn(expected, source)
        for forbidden in ('"start"', '"stop"', '"restart"', '"enable"',
                          '"disable"', "document.cookie", ".click(",
                          "Network.getCookies", "Page.navigate"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
