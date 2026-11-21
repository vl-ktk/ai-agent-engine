"""WEB-18 private Chromium status is bounded and strictly read only."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / "ops/admin-scripts/web18_gui_status.py"
SPEC = importlib.util.spec_from_file_location("web18_gui_status", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class GUIStatusTests(unittest.TestCase):
    def test_single_allowlisted_systemd_unit(self):
        output = "\n".join(("ActiveState=inactive", "SubState=dead", "Result=timeout",
                            "RuntimeMaxUSec=2h", ""))
        with patch.object(mod.subprocess, "run", return_value=SimpleNamespace(
                returncode=0, stdout=output)) as call:
            observed = mod.unit_status(mod.GUI[0])
        self.assertTrue(observed["result_timeout"])
        self.assertTrue(observed["inactive"])
        self.assertEqual(call.call_args.args[0][:3], [
            "/usr/bin/systemctl", "show", mod.GUI[0]])
        with self.assertRaises(ValueError):
            mod.unit_status("ssh.service")

    def test_private_unit_values_never_echoed(self):
        with patch.object(mod.subprocess, "run", return_value=SimpleNamespace(
                returncode=0, stdout=("ActiveState=inactive\nSubState=dead\n"
                                          "Result=private session text\n"
                                          "RuntimeMaxUSec=2h\n"))):
            observed = mod.unit_status(mod.GUI[0])
            self.assertEqual(set(observed), {"active", "inactive", "failed",
                                             "result_timeout", "result_success",
                                             "runtime_bounded"})
            self.assertTrue(all(type(v) is bool for v in observed.values()))
            self.assertNotIn("private", repr(observed))

    def test_no_browser_or_service_mutation(self):
        source = SOURCE.read_text(encoding="utf-8")
        for forbidden in ("systemctl\", \"start", "systemctl\", \"restart",
                          "systemctl\", \"stop", "Page.navigate", "Input.insertText",
                          "Network.getCookies", "document.cookie", ".click("):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
