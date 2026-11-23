"""Unit tests for WEB-18 Chromium recovery evidence without host mutations."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, skipUnless, mock
import os


@skipUnless(os.name=="posix","Linux owner diagnostic only")
class ChromiumRecoveryReadonlyTests(TestCase):
    @classmethod
    def setUpClass(cls):
        p=Path(__file__).resolve().parents[1]/"ops/admin-scripts/web18_chromium_recovery_readonly.py"
        spec=importlib.util.spec_from_file_location("web18_chromium_recovery_readonly",p)
        assert spec and spec.loader
        cls.mod=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)

    def test_journal_classifier_does_not_copy_payload(self):
        raw="secret=do-not-export Main process exited: signal 11 ProcessSingleton"
        flags=self.mod.classify_journal(raw)
        self.assertTrue(flags["systemd_exited"])
        self.assertTrue(flags["chromium_crash"])
        self.assertTrue(flags["profile_locked"])
        self.assertNotIn("secret",repr(flags))
        self.assertFalse(flags["address_in_use"])

    def test_only_exact_readonly_systemctl_calls(self):
        with self.assertRaisesRegex(ValueError,"READ_ONLY_UNIT_ALLOWLIST"):
            self.mod.systemctl("restart",self.mod.BROWSER)
        with self.assertRaisesRegex(ValueError,"READ_ONLY_UNIT_ALLOWLIST"):
            self.mod.systemctl("disable","--now",self.mod.TUNNEL)
        with self.assertRaisesRegex(ValueError,"READ_ONLY_UNIT_ALLOWLIST"):
            self.mod.systemctl("show","sshd.service")

    def test_systemd_properties_are_bounded(self):
        fake=SimpleNamespace(returncode=0,stdout=(
            "ActiveState=inactive\nSubState=dead\nResult=exit-code\n"
            "MainPID=0\nNRestarts=7\nExecMainStatus=1\n"))
        with mock.patch.object(self.mod,"systemctl",return_value=fake):
            out=self.mod.systemd_status()
        self.assertEqual(out["active_state"],"inactive")
        self.assertEqual(out["last_result"],"exit-code")
        self.assertFalse(out["main_pid_nonzero"])
        self.assertTrue(out["restarts_nonzero"])
        self.assertFalse(out["exit_status_zero"])
        self.assertNotIn("SubState",out)
