"""WEB-18 owner-profile direct probe remains guarded and no-send."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_existing_profile_probe.py")
SPEC = importlib.util.spec_from_file_location("web18_existing_profile_probe", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class ExistingProfileProbeTests(unittest.TestCase):
    def test_unreachable_cdp_is_not_success(self):
        with patch.object(mod.http.client, "HTTPConnection",
                          side_effect=ConnectionRefusedError):
            self.assertFalse(mod.cdp_ready())

    def test_no_send_and_no_profile_export(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('persistent.preflight()', source)
        self.assertIn('persistent.recover_expired_singleton()', source)
        self.assertIn('persistent.baseline()', source)
        self.assertIn('"about:blank"', source)
        self.assertIn('"--remote-debugging-address=127.0.0.1"', source)
        self.assertIn('"--remote-debugging-port=9222"', source)
        self.assertIn('"browser_send": False', source)
        self.assertIn('"existing_profile_data_exported": False', source)
        for forbidden in ('"https://chatgpt.com', '"start"', '"restart"',
                          '"enable"', '"disable"', "document.cookie",
                          "Network.getCookies", ".click("):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
