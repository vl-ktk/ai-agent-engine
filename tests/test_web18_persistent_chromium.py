"""WEB-18 permanent browser service: no timeout, exact rollback boundary."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import errno
import socket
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
        self.assertIn("AE_WEB18_BROWSER_REV=web18-persistent-v1", unit)
        self.assertIn("Restart=always", unit)
        self.assertIn("RuntimeDirectory=ae-web18-chromium", unit)
        self.assertIn("PrivateTmp=no", unit)
        self.assertIn("WantedBy=multi-user.target", unit)
        self.assertIn("User=ae-runtime", unit)
        self.assertIn("Environment=USER=ae-runtime", unit)
        self.assertIn("Environment=LOGNAME=ae-runtime", unit)
        self.assertIn("--disable-gpu", unit)
        self.assertNotIn("NoNewPrivileges=yes", unit)
        self.assertNotIn("RestrictSUIDSGID=yes", unit)
        self.assertNotIn("CapabilityBoundingSet=", unit)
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

    def test_recover_only_dead_lock_and_preserve_socket_and_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / "profile"
            profile.mkdir()
            proc = Path(directory) / "proc"
            proc.mkdir()
            lock = profile / "SingletonLock"
            lock.symlink_to(socket.gethostname() + "-999999999")
            sock = profile / "SingletonSocket"
            sock.symlink_to("/tmp/web18-test-no-listener")
            important = profile / "Cookies"
            important.write_text("keep private profile intact")
            with patch.object(mod, "PROFILE", profile), \
                    patch.object(mod, "PROC", proc), \
                    patch.object(mod, "preflight"), \
                    patch.object(mod.os, "kill", side_effect=ProcessLookupError), \
                    patch.object(mod.socket, "socket") as open_socket:
                open_socket.return_value.__enter__.return_value.connect_ex.return_value = errno.ENOENT
                self.assertTrue(mod.recover_expired_singleton())
            self.assertFalse(lock.is_symlink())
            self.assertTrue(sock.is_symlink())
            self.assertEqual(important.read_text(), "keep private profile intact")

    def test_reject_lock_with_running_pid(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory)
            lock = profile / "SingletonLock"
            lock.symlink_to(socket.gethostname() + "-999999999")
            with patch.object(mod, "PROFILE", profile), \
                    patch.object(mod.os, "kill", return_value=None):
                with self.assertRaisesRegex(RuntimeError, "PID may still be active"):
                    mod.recover_expired_singleton()
            self.assertTrue(lock.is_symlink())

    def test_reject_socket_with_active_listener(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / "profile"
            profile.mkdir()
            proc = Path(directory) / "proc"
            proc.mkdir()
            lock = profile / "SingletonLock"
            lock.symlink_to(socket.gethostname() + "-999999999")
            (profile / "SingletonSocket").symlink_to("/tmp/web18-listener")
            with patch.object(mod, "PROFILE", profile), \
                    patch.object(mod, "PROC", proc), \
                    patch.object(mod.os, "kill", side_effect=ProcessLookupError), \
                    patch.object(mod.socket, "socket") as open_socket:
                open_socket.return_value.__enter__.return_value.connect_ex.return_value = 0
                with self.assertRaisesRegex(RuntimeError, "might be live"):
                    mod.recover_expired_singleton()
            self.assertTrue(lock.is_symlink())

    def test_health_failure_diagnostics_are_only_boolean_flags(self):
        with patch.object(mod, "active", return_value=False), \
                patch.object(mod, "port_busy", return_value=False), \
                patch.object(mod, "installed_cdp", return_value=(False, False)), \
                patch.object(mod.subprocess, "run") as run, \
                patch.object(mod.http.client, "HTTPConnection",
                             side_effect=ConnectionRefusedError):
            run.return_value.returncode = 0
            run.return_value.stdout = (
                "ActiveState=failed\nResult=exit-code\nMainPID=0\n"
                "ExecMainStatus=1\nNRestarts=2\n")
            result = mod.health_failure_diagnostics()
        self.assertFalse(result["unit_active"])
        self.assertFalse(result["port_9222_reachable"])
        self.assertTrue(result["systemd_result_exit_code"])
        self.assertTrue(result["systemd_restarted_at_least_once"])
        self.assertFalse(result["cdp_version_http_200"])
        self.assertTrue(all(type(v) is bool for v in result.values()))


if __name__ == "__main__":
    unittest.main()
