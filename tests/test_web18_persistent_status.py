"""WEB-18 read-only permanent browser status proof."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_persistent_status.py")
SPEC = importlib.util.spec_from_file_location("web18_persistent_status", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class PersistentStatusTests(unittest.TestCase):
    def test_readonly_verification_and_no_browser_mutations(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('"is-enabled"', source)
        self.assertIn('"is-active"', source)
        self.assertIn('"RuntimeMaxSec=infinity"', source)
        self.assertIn('"AE_WEB18_BROWSER_REV=web18-persistent-v1"', source)
        self.assertIn('"Restart=always"', source)
        self.assertIn('"browser_send": False', source)
        for forbidden in ('"start"', '"restart"', '"stop"', '"enable"',
                          '"disable"', "document.cookie", "Network.getCookies",
                          ".unlink()", ".click("):
            self.assertNotIn(forbidden, source)

    def test_status_tool_checks_exact_unit(self):
        with patch.object(mod.subprocess, "run") as run:
            run.return_value.returncode = 0
            self.assertTrue(mod.quiet_systemctl("is-active", mod.UNIT))
        self.assertEqual(run.call_args.args[0], [
            "/usr/bin/systemctl", "is-active", "--quiet", mod.UNIT])


if __name__ == "__main__":
    unittest.main()
