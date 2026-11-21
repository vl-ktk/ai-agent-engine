"""The boot unit must not disturb a live authenticated WEB-18 browser."""

from __future__ import annotations

import importlib.util
import contextlib
import io
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_install_reboot_autostart.py")
SPEC = importlib.util.spec_from_file_location("web18_install_reboot_autostart", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class BootAutostartTests(unittest.TestCase):
    def test_boot_unit_invokes_proven_gui_unlimited(self):
        content = mod.unit_text("a" * 32)
        self.assertIn("Type=oneshot", content)
        self.assertIn("RemainAfterExit=yes", content)
        self.assertIn("RuntimeMaxSec=infinity", content)
        self.assertIn("Restart=on-failure", content)
        self.assertIn("WantedBy=multi-user.target", content)
        self.assertIn("ExecStart=/usr/bin/python3 -I -u ", content)
        self.assertIn("/web18_unlimited_gui.py", content)
        self.assertIn("Environment=AE_REQUEST_ID=" + "a" * 32, content)
        self.assertIn("Environment=AE_EXPECTED_CURRENT=" + mod.EXPECTED, content)
        self.assertNotIn("RuntimeMaxSec=7200", content)

    def test_boot_request_id_is_validated(self):
        for invalid in ("abc", "A" * 32, "x" * 32, "a" * 40):
            with self.assertRaises(ValueError):
                mod.unit_text(invalid)

    def test_source_copy_is_bounded_and_authenticated(self):
        self.assertEqual(set(mod.PINNED_FILES), {
            "web18_unlimited_gui.py", "web18_persistent_chromium.py",
            "web18_prepare_browser_login.py"})
        source = SOURCE.read_text(encoding="utf-8")
        for required in ("browser.baseline()", "current_browser_healthy()",
                         "write_exclusive", "matching_file", "CODE_DIR.rmdir()",
                         "parent.lstat()", "stat.S_ISDIR",
                         '"enable", UNIT', '"is-enabled", "--quiet", UNIT',
                         '"/usr/bin/systemd-analyze", "verify"',
                         '"actual_reboot_tested": False'):
            self.assertIn(required, source)
        self.assertNotIn('"--now"', source)
        self.assertNotIn('"start", UNIT', source)
        self.assertNotIn('"restart", UNIT', source)
        self.assertNotIn('"stop", UNIT', source)

    def test_writes_exclusive_file_and_validates_hash(self):
        with tempfile.TemporaryDirectory() as dirname:
            target = Path(dirname) / "new.py"
            mod.write_exclusive(target, b"safe Python source\n", 0o644)
            self.assertTrue(mod.matching_file(target, b"safe Python source\n"))
            self.assertFalse(mod.matching_file(target, b"different"))
            with self.assertRaises(FileExistsError):
                mod.write_exclusive(target, b"overwrite", 0o644)
            self.assertEqual(target.read_bytes(), b"safe Python source\n")

    def test_boot_revision_and_exact_live_service_ids(self):
        self.assertEqual(len(mod.LIVE_UNITS), 3)
        self.assertTrue(all(re.fullmatch(
            r"aeweb18-unlimited-48d59141-[a-z]+\.service", unit)
                            for unit in mod.LIVE_UNITS))

    def test_disposable_install_enables_only_and_keeps_browser_untouched(self):
        with tempfile.TemporaryDirectory() as parent:
            root = Path(parent)
            calls = []

            def mocked_command(args, timeout=30):
                calls.append(args)
                return "is-active" not in args

            with (patch.object(mod, "CODE_DIR", root / "pinned-code"),
                  patch.object(mod, "UNIT_PATH", root / mod.UNIT),
                  patch.object(mod, "preflight"),
                  patch.object(mod, "current_browser_healthy", return_value=True),
                  patch.object(mod, "module", return_value=SimpleNamespace(
                      baseline=lambda: None)),
                  patch.object(mod, "command", side_effect=mocked_command),
                  patch.object(mod.secrets, "token_hex", return_value="b" * 32)):
                with contextlib.redirect_stdout(io.StringIO()):
                    mod.install()
                self.assertTrue((root / mod.UNIT).is_file())
                self.assertTrue((root / "pinned-code" /
                                 "web18_unlimited_gui.py").is_file())
                self.assertTrue(any("enable" in args for args in calls))
                self.assertFalse(any("start" in args or "stop" in args
                                     or "restart" in args for args in calls))

    def test_disposable_failed_enable_removes_own_artifacts(self):
        with tempfile.TemporaryDirectory() as parent:
            root = Path(parent)

            def mocked_command(args, timeout=30):
                return "enable" not in args

            with (patch.object(mod, "CODE_DIR", root / "pinned-code"),
                  patch.object(mod, "UNIT_PATH", root / mod.UNIT),
                  patch.object(mod, "preflight"),
                  patch.object(mod, "current_browser_healthy", return_value=True),
                  patch.object(mod, "module", return_value=SimpleNamespace(
                      baseline=lambda: None)),
                  patch.object(mod, "command", side_effect=mocked_command)):
                with self.assertRaisesRegex(RuntimeError, "enable failed"):
                    mod.install()
                self.assertFalse((root / mod.UNIT).exists())
                self.assertFalse((root / "pinned-code").exists())


if __name__ == "__main__":
    unittest.main()
