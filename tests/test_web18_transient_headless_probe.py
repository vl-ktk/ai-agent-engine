"""WEB-18 transient systemd comparison is bounded and nonpersistent."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_transient_headless_probe.py")
SPEC = importlib.util.spec_from_file_location("web18_transient_headless_probe", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class TransientProbeTests(unittest.TestCase):
    def test_transient_only_and_exact_cleanup(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('"--property=RuntimeMaxSec=45s"', source)
        self.assertIn('"--uid=ae-runtime"', source)
        self.assertIn('"--remote-debugging-address=127.0.0.1"', source)
        self.assertIn('"about:blank"', source)
        self.assertIn('"stop", unit', source)
        self.assertIn('"persistent_unit_installed": False', source)
        self.assertIn('browser.preflight()', source)
        self.assertIn('browser.baseline()', source)
        for forbidden in ('"enable"', '"disable"', '"restart"',
                          "document.cookie", "Network.getCookies",
                          "https://chatgpt.com", ".click("):
            self.assertNotIn(forbidden, source)

    def test_transient_command_does_not_use_shell(self):
        with patch.object(mod.subprocess, "run") as run:
            run.return_value.returncode = 0
            self.assertTrue(mod.command(["/usr/bin/systemctl", "is-active", "x"]))
        self.assertEqual(run.call_args.kwargs["stdin"], mod.subprocess.DEVNULL)
        self.assertFalse(run.call_args.kwargs["check"])


if __name__ == "__main__":
    unittest.main()
