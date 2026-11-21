"""WEB-18 unlimited graphical Chromium preserves original tested GUI route."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import stat
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_unlimited_gui.py")
SPEC = importlib.util.spec_from_file_location("web18_unlimited_gui", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class UnlimitedGuiTests(unittest.TestCase):
    def test_launch_has_no_two_hour_timeout_and_keeps_local_cdp(self):
        with patch.object(mod, "command", return_value=True) as run:
            mod.start_unit("aeweb18-test", ["/usr/bin/chromium"],
                           user="ae-runtime", env={"DISPLAY": ":18"})
        args = run.call_args.args[0]
        self.assertIn("--property=RuntimeMaxSec=infinity", args)
        self.assertIn("--property=Restart=always", args)
        self.assertIn("--uid=ae-runtime", args)
        self.assertIn("--setenv=DISPLAY=:18", args)
        self.assertNotIn("--property=RuntimeMaxSec=7200", args)

    def test_effective_runtime_max_is_confirmed_by_systemd(self):
        with patch.object(mod.subprocess, "run", return_value=CompletedProcess(
                args=[], returncode=0, stdout="infinity\n")) as run:
            self.assertTrue(mod.unit_unlimited("private-xorg.service"))
        self.assertEqual(run.call_args.args[0], [
            "/usr/bin/systemctl", "show", "private-xorg.service",
            "--property=RuntimeMaxUSec", "--value"])
        with patch.object(mod.subprocess, "run", return_value=CompletedProcess(
                args=[], returncode=0, stdout="2h\n")):
            self.assertFalse(mod.unit_unlimited("private-xorg.service"))

    def test_systemd_failure_diagnostics_only_boolean_values(self):
        status = ("ActiveState=failed\nResult=exit-code\nMainPID=0\n"
                  "ExecMainStatus=1\nNRestarts=2\n")
        with patch.object(mod.subprocess, "run", return_value=CompletedProcess(
                args=[], returncode=0, stdout=status)):
            flags = mod.systemd_flags("private-chromium.service")
        self.assertTrue(flags["failed"])
        self.assertTrue(flags["restarted"])
        self.assertTrue(flags["result_exit_code"])
        self.assertEqual(flags["exit_status"], 1)
        self.assertTrue(all(type(value) is bool for key, value in flags.items()
                            if key != "exit_status"))

    def test_x11_probe_is_read_only_and_unprivileged(self):
        with patch.object(mod.Path, "is_file", return_value=True):
            with patch.object(mod, "command", return_value=True) as called:
                self.assertEqual(mod.x11_accessible({"DISPLAY": ":18"}),
                                 (True, True))
        args = called.call_args.args[0]
        self.assertEqual(args[:5], ["/usr/sbin/runuser", "-u", "ae-runtime",
                                    "--", "/usr/bin/env"])
        self.assertIn("DISPLAY=:18", args)
        self.assertEqual(args[-2:], ["/usr/bin/xset", "q"])
        with patch.object(mod.Path, "is_file", return_value=True):
            with patch.object(mod, "command", return_value=True) as called:
                self.assertEqual(mod.x11_accessible(
                    {"DISPLAY": ":18"}, unprivileged=False), (True, True))
        self.assertEqual(called.call_args.args[0][:3], [
            "/usr/bin/env", "DISPLAY=:18", "/usr/bin/xset"])

    def test_cookie_file_check_does_not_read_contents(self):
        with patch.object(mod, "command", return_value=False) as called:
            self.assertFalse(mod.x11_auth_readable(Path("/run/private/Xauthority")))
        self.assertEqual(called.call_args.args[0], [
            "/usr/sbin/runuser", "-u", "ae-runtime", "--",
            "/usr/bin/test", "-r", "/run/private/Xauthority"])

    def test_runtime_parent_is_traversable_despite_owner_umask(self):
        with tempfile.TemporaryDirectory() as parent:
            runtime = Path(parent) / "private-xorg-parent"
            old_umask = os.umask(0o077)
            try:
                mod.prepare_runtime_dir(runtime)
                self.assertEqual(stat.S_IMODE(runtime.stat().st_mode), 0o755)
            finally:
                os.umask(old_umask)

    def test_browser_launch_matches_previous_gui_and_is_bounded(self):
        source = SOURCE.read_text(encoding="utf-8")
        for required in ('"/usr/lib/xorg/Xorg"', '"/usr/bin/openbox"',
                         '"/usr/bin/dbus-run-session"', '"--new-window"',
                         '"--remote-debugging-address=127.0.0.1"',
                         '"--remote-debugging-port=9222"',
                         '"-nolisten", "tcp"', '"browser_send": False',
                         'browser.preflight()', 'browser.baseline()',
                         'browser.recover_expired_singleton()',
                         'for unit in reversed(started)', '"start_on_reboot": False'):
            self.assertIn(required, source)
        for forbidden in ("document.cookie", "Network.getCookies", ".click(",
                          "--remote-debugging-address=0.0.0.0", '"apt-get"',
                          '"chvt"', '"enable"', '"restart"'):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
