"""WEB-18 failed Chromium service investigation never returns raw logs."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from unittest.mock import patch
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_chromium_failure_triage.py")
SPEC = importlib.util.spec_from_file_location("web18_chromium_failure_triage", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class FailureTriageTest(unittest.TestCase):
    def test_known_failure_signals_only(self):
        text = ("FATAL: profile appears to be in use; SingletonLock "
                "and no usable sandbox; private token=SECRET")
        result = mod.classify(text)
        self.assertTrue(result["profile_lock"])
        self.assertTrue(result["sandbox_failure"])
        self.assertFalse(result["chromium_devtools_started"])
        self.assertNotIn("SECRET", repr(result))
        self.assertTrue(all(type(value) is bool for value in result.values()))

    def test_hardcoded_unit_and_no_mutating_actions(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("ae-web18-chromium.service", source)
        for forbidden in ("document.cookie", "Network.getCookies",
                          '"restart"', '"start"', '"stop"', '"disable"',
                          "Path.unlink", "os.remove", "os.rename", ".click("):
            self.assertNotIn(forbidden, source)

    def test_unowned_stale_lock_does_not_claim_profile_in_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp)
            (profile / "SingletonLock").symlink_to("other-host-4294967")
            (profile / "SingletonSocket").symlink_to("/tmp/missing-web18-socket")
            result = mod.singleton_status(profile)
        self.assertEqual(result, {
            "lock_target_same_host_valid": False,
            "lock_pid_running": False,
            "lock_pid_uses_profile": False,
            "singleton_socket_target_live": False,
        })

    def test_same_host_lock_identity_does_not_export_process_args(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp)
            (profile / "SingletonLock").symlink_to("localhost-4321")
            with patch.object(mod.socket, "gethostname", return_value="localhost"):
                result = mod.singleton_status(profile)
        self.assertTrue(result["lock_target_same_host_valid"])
        self.assertFalse(result["lock_pid_uses_profile"])
        self.assertEqual(set(result), {
            "lock_target_same_host_valid", "lock_pid_running",
            "lock_pid_uses_profile", "singleton_socket_target_live",
        })
        self.assertTrue(all(type(value) is bool for value in result.values()))


if __name__ == "__main__":
    unittest.main()
