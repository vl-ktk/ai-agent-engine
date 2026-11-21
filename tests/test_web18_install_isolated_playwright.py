"""New WEB-18 Playwright install must be isolated, hash-pinned and read-only."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_install_isolated_playwright.py")
SPEC = importlib.util.spec_from_file_location("web18_install_isolated_playwright", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class IsolatedPlaywrightTests(unittest.TestCase):
    def test_pins_official_linux_wheels_and_hashes(self):
        self.assertEqual(mod.PLAYWRIGHT_SHA,
                         "58932d35f56767ab7ebcdd3d4a733bfb3e62a1a5bc43c08e28b9fa9b3e61cf33")
        self.assertEqual(mod.GREENLET[(3, 11)][1],
                         "1c20ea32a73d17b9b60e3371240e17b0068120c98a5ec01a224a7dd8c89733ba")
        self.assertEqual(set(mod.GREENLET), {(3, 11), (3, 12), (3, 13), (3, 14)})
        for file, digest in [(mod.PLAYWRIGHT, mod.PLAYWRIGHT_SHA),
                             *mod.GREENLET.values()]:
            self.assertTrue(file.endswith(".whl"))
            self.assertEqual(len(digest), 64)
            self.assertTrue(all(c in "0123456789abcdef" for c in digest))

    def test_rejects_untrusted_wheels_and_extra_payload(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            greenlet, _ = mod.GREENLET[(3, 11)]
            (base / mod.PLAYWRIGHT).write_bytes(b"playwright verified fixture")
            (base / greenlet).write_bytes(b"greenlet verified fixture")
            expected_hashes = {
                mod.PLAYWRIGHT: hashlib.sha256(b"playwright verified fixture").hexdigest(),
                greenlet: hashlib.sha256(b"greenlet verified fixture").hexdigest(),
            }
            with patch.object(mod, "PLAYWRIGHT_SHA", expected_hashes[mod.PLAYWRIGHT]), \
                    patch.dict(mod.GREENLET, {(3, 11): (greenlet, expected_hashes[greenlet])}):
                self.assertEqual(mod.checked_wheels(base, (3, 11)), expected_hashes)
                (base / greenlet).write_bytes(b"malicious")
                with self.assertRaisesRegex(RuntimeError, "SHA256"):
                    mod.checked_wheels(base, (3, 11))
                (base / greenlet).write_bytes(b"greenlet verified fixture")
                (base / "something-else.whl").write_bytes(b"untrusted")
                with self.assertRaisesRegex(RuntimeError, "unexpected"):
                    mod.checked_wheels(base, (3, 11))

    def test_rejects_unsupported_python_abi(self):
        with TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeError, "ABI"):
                mod.checked_wheels(Path(directory), (3, 9))

    def test_refuses_wrong_owner_release_before_creating_anything(self):
        browser = Mock()
        browser.baseline.side_effect = RuntimeError("release changed; HOLD")
        with patch.object(mod, "module", return_value=browser), \
                patch.object(mod.os, "geteuid", return_value=0), \
                patch.object(mod, "run") as call:
            with self.assertRaisesRegex(RuntimeError, "HOLD"):
                mod.check_preconditions("a" * 40)
            call.assert_not_called()

    def test_only_existing_cdp_contexts_are_observed(self):
        child = mod.CHILD_PROBE
        self.assertIn('connect_over_cdp("http://127.0.0.1:9222"', child)
        self.assertIn("len(b.contexts)==1", child)
        self.assertIn("with sync_playwright() as p", child)
        self.assertIn("CDPBrowserPort", child)
        for forbidden in ("new_page", "page.goto", "browser.close", "b.close",
                          "new_context", "page.content", "page.evaluate",
                          "page.fill", "page.click", "cookies(", "send.click"):
            self.assertNotIn(forbidden, child)

    def test_no_production_switch_or_restart(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('source_sha = os.environ.get("AE_SOURCE_SHA"', source)
        self.assertIn("browser.baseline()", source)
        self.assertIn("current_browser_healthy()", source)
        self.assertIn("checked_wheels(wheels", source)
        self.assertIn('"--no-index"', source)
        self.assertIn('"--no-deps"', source)
        self.assertIn('"-u", "ae-runtime"', source)
        self.assertIn("os.rename(stage, final)", source)
        self.assertIn('"browser_send": False', source)
        for forbidden in ("promote_release(", "os.replace(", "controller.restart",
                          '"systemctl", "restart"', '"systemctl", "stop"',
                          "os.unlink(ROOT / \"current\")", "playwright install chromium"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
