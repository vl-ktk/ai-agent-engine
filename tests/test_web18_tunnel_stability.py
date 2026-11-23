"""Projection must not expose raw health, headers, keys or URLs."""
import importlib.util
from pathlib import Path
import unittest

FILE = Path(__file__).resolve().parents[1] / "ops/admin-scripts/web18_tunnel_stability.py"
spec = importlib.util.spec_from_file_location("web18_tunnel_stability", FILE)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class TunnelStabilityProjectionTests(unittest.TestCase):
    def test_only_fixed_status_fields_and_poll_success_flag(self):
        value = {"ready": True, "components": {
            "control-plane": {"status": "ok", "state": "polling",
                "details": {"last_success": "2026-11-23T11:23:45Z",
                            "consecutive_failures": 0,
                            "api_key": "sk-SECRET"}},
            "cloudflared": {"status": "disabled", "state": "disabled",
                            "secret": "sk-SECRET"},
            "other": {"key": "sk-SECRET"}}}
        result = m.project_health(value)
        self.assertEqual(result, {
            "json_valid": True, "ready": True,
            "components": {
                "control-plane": {"status": "ok", "state": "polling"},
                "cloudflared": {"status": "disabled", "state": "disabled"}},
            "successful_poll_observed": True,
            "consecutive_poll_failures": 0})
        self.assertNotIn("SECRET", repr(result))
        self.assertNotIn("2026-", repr(result))

    def test_absent_poll_success_is_not_inferred_from_ready(self):
        data = {"ready": True, "components": {
            "control-plane": {"status": "unknown", "state": "polling",
                              "details": {"consecutive_failures": 2}}}}
        projected = m.project_health(data)
        self.assertFalse(projected["successful_poll_observed"])
        self.assertEqual(projected["consecutive_poll_failures"], 2)
        self.assertFalse(m.project_health(None)["json_valid"])
