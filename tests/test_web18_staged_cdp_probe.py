"""The staged real-CDP probe is an unprivileged read-only connection test."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_staged_cdp_probe.py")
SPEC = importlib.util.spec_from_file_location("web18_staged_cdp_probe", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class StagedCdpProbeTests(unittest.TestCase):
    def test_accepts_only_fixed_boolean_child_result(self):
        message = ('WEB18_CHILD {"adapter_import":true,"playwright_available":false,'
                   '"cdp_attached":false,"one_browser_context":false}\n')
        self.assertEqual(mod.parse_child(message), {
            "adapter_import": True, "playwright_available": False,
            "cdp_attached": False, "one_browser_context": False})
        for invalid in ("private " + message, message + "another line\n",
                        'WEB18_CHILD {"cdp_attached":true}',
                        message.replace('"cdp_attached":false',
                                        '"cdp_attached":"false"')):
            with self.assertRaises(ValueError):
                mod.parse_child(invalid)

    def test_attaches_without_creating_or_closing_pages(self):
        child = mod.CHILD_PROBE
        self.assertIn('connect_over_cdp("http://127.0.0.1:9222"', child)
        self.assertIn("p.stop()", child)
        self.assertIn('find_spec("playwright")', child)
        for forbidden in ("new_page", "page.goto", "browser.close", "b.close",
                          "Page.navigate", "Network.getCookies", "document.cookie",
                          "send.click", "composer.fill", "Target.createTarget"):
            self.assertNotIn(forbidden, child)

    def test_pins_exact_release_and_controller(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("browser.baseline()", source)
        self.assertIn("installer.current_browser_healthy()", source)
        self.assertIn('"-u", "ae-runtime"', source)
        self.assertIn('"browser_send": False', source)
        for forbidden in ('"--now"', '"restart"', '"enable"', '"stop"',
                          '"pip"', '"install"', '"chvt"', '"apt-get"'):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
