"""Non-invasive tests for the owner-operated WEB18 Chromium login screen."""

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch


SCRIPT = (Path(__file__).resolve().parents[1]
          / "ops/admin-scripts/web18_prepare_browser_login.py")
spec = importlib.util.spec_from_file_location("web18_prepare_browser_login", SCRIPT)
login = importlib.util.module_from_spec(spec)
spec.loader.exec_module(login)


class ChromiumLoginTests(unittest.TestCase):
    def test_refuses_request_without_owner_proof(self):
        with patch.dict(login.os.environ, {}, clear=True), \
                patch.object(login, "preflight") as preflight:
            with self.assertRaisesRegex(RuntimeError, "owner request"):
                login.main()
            preflight.assert_not_called()

    def test_refuses_changed_active_controller(self):
        with patch.object(login.os, "geteuid", return_value=0), \
                patch.dict(login.os.environ, {"AE_EXPECTED_CURRENT": login.EXPECTED}), \
                patch.object(login.os, "readlink", return_value="releases/" + "b" * 40), \
                patch.object(login, "active") as active:
            with self.assertRaisesRegex(RuntimeError, "HOLD"):
                login.baseline()
            active.assert_not_called()

    def test_any_existing_cdp_or_gui_blocks_package_install(self):
        with patch.object(login, "baseline"), \
                patch.object(login, "installed", return_value=True), \
                patch.object(login.Path, "exists",
                             autospec=True,
                             side_effect=lambda path: str(path) == "/dev/tty7"), \
                patch.object(login.Path, "is_file", return_value=True), \
                patch.object(login, "port_busy", return_value=True), \
                patch.object(login, "prepare_packages") as apt:
            with self.assertRaisesRegex(RuntimeError, "HOLD"):
                login.preflight()
            apt.assert_not_called()

    def test_cdp_binding_must_be_exact_loopback(self):
        observations = (
            ("LISTEN 0 128 127.0.0.1:9222 0.0.0.0:*\n", True),
            ("LISTEN 0 128 0.0.0.0:9222 0.0.0.0:*\n", False),
            ("LISTEN 0 128 [::]:9222 [::]:*\n", False),
            ("LISTEN 0 128 127.0.0.1:9222 0.0.0.0:*\n"
             "LISTEN 0 128 [::]:9222 [::]:*\n", False),
            ("", False),
        )
        for raw, expected in observations:
            with self.subTest(raw=raw), patch.object(
                    login.subprocess, "run", return_value=Mock(stdout=raw)):
                self.assertEqual(login.loopback_only(), expected)

    def test_console_must_be_unoccupied_vt_one(self):
        for output, allowed in (("1\n", True), ("7\n", False), ("", False)):
            with self.subTest(output=output), patch.object(
                    login.subprocess, "run",
                    return_value=Mock(returncode=0, stdout=output)):
                self.assertEqual(login.guest_console_is_idle(), allowed)

    def test_resource_preflight_happens_before_apt(self):
        with patch.object(login, "baseline"), \
                patch.object(login, "installed", return_value=True), \
                patch.object(login.Path, "exists",
                             autospec=True,
                             side_effect=lambda path: str(path) == "/dev/tty7"), \
                patch.object(login.Path, "is_file", return_value=True), \
                patch.object(login, "port_busy", return_value=False), \
                patch.object(login, "active", return_value=False), \
                patch.object(login, "command", return_value=False), \
                patch.object(login.shutil, "disk_usage", return_value=Mock(free=10)), \
                patch.object(login, "prepare_packages") as apt:
            with self.assertRaisesRegex(RuntimeError, "resources"):
                login.preflight()
            apt.assert_not_called()

    def test_xauthority_lock_is_created_by_root_before_private_chown(self):
        events = []

        def execute(args):
            self.assertEqual(args[:3], ["/usr/bin/xauth", "-f", str(login.AUTH)])
            events.append("root-xauth")
            return True

        def own(path, uid, gid):
            self.assertEqual((path, uid, gid), (login.AUTH, 123, 456))
            events.append("private-chown")

        with patch.object(login.Path, "touch"), \
                patch.object(login.Path, "chmod"), \
                patch.object(login, "command", side_effect=execute), \
                patch.object(login.os, "chown", side_effect=own):
            login.configure_xauthority(123, 456)
        self.assertEqual(events, ["root-xauth", "private-chown"])


if __name__ == "__main__":
    unittest.main()
