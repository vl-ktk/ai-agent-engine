"""WEB-18 temporary about:blank headless probe: isolation and redaction."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_headless_smoke.py")
SPEC = importlib.util.spec_from_file_location("web18_headless_smoke", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class HeadlessProbeTests(unittest.TestCase):
    def test_error_output_redacted_to_bools(self):
        flags = mod.stderr_indicators(
            b"No usable sandbox; private cookie=DO_NOT_EXPORT")
        self.assertTrue(flags["sandbox_error"])
        self.assertFalse(flags["devtools_log"])
        self.assertNotIn("DO_NOT_EXPORT", repr(flags))
        self.assertTrue(all(type(value) is bool for value in flags.values()))

    def test_only_fresh_temporary_profile_and_blank_page(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('"about:blank"', source)
        self.assertIn('"--remote-debugging-address=127.0.0.1"', source)
        self.assertIn('"--remote-debugging-port=0"', source)
        self.assertIn('"--disable-background-networking"', source)
        self.assertIn('TemporaryDirectory(prefix="ae-web18-smoke-", dir="/tmp")', source)
        for forbidden in ("owner-web18-chromium-2", "chatgpt.com",
                          "document.cookie", "Network.getCookies", ".click(",
                          '"enable"', '"restart"', '"stop"'):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
