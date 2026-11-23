"""Tests for fail-closed tunnel config promotion without server access."""
import importlib.util
from pathlib import Path
import unittest

SRC = Path(__file__).resolve().parents[1] / "ops/admin-scripts/web18_promote_unmanaged_tunnel.py"
spec = importlib.util.spec_from_file_location("web18_promote_unmanaged_tunnel", SRC)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class TunnelPromotionTests(unittest.TestCase):
    def test_only_one_config_field_changes(self):
        before = (b"control_plane:\n  api_key: file:/private/owner-key\n"
                  b"cloudflared:\n  managed: true\n  path: /opt/valid/cloudflared\n"
                  b"mcp:\n  extra_headers:\n    Authorization: file:/private/upstream\n")
        after = m.apply_unmanaged(before)
        self.assertEqual(after, before.replace(b"  managed: true", b"  managed: false"))
        self.assertEqual(after.count(b"Authorization: file:/private/upstream"), 1)
        with self.assertRaises(RuntimeError):
            m.apply_unmanaged(after)
        with self.assertRaises(RuntimeError):
            m.apply_unmanaged(before + b"cloudflared:\n  managed: true\n")

    def test_requires_ready_and_cloudflared_disabled_and_polling(self):
        good = {"ready": True, "components": {
            "cloudflared": {"status": "disabled", "state": "disabled"},
            "control-plane": {"status": "unknown", "state": "polling"}}}
        self.assertTrue(m._ready_and_disabled(good))
        for changed in [
            {"ready": False, "components": good["components"]},
            {"ready": True, "components": {
                "cloudflared": {"status": "ok", "state": "ready"},
                "control-plane": {"state": "polling"}}},
            {"ready": True, "components": {
                "cloudflared": {"status": "disabled", "state": "disabled"},
                "control-plane": {"state": "poll_error"}}},
        ]:
            self.assertFalse(m._ready_and_disabled(changed))
