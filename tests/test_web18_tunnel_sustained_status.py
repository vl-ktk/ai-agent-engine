"""Official control-plane health last_success projection retains no secrets."""
from pathlib import Path
import importlib.util
import unittest

PATH = Path(__file__).resolve().parent.parent / "ops/admin-scripts/web18_tunnel_sustained_status.py"
spec = importlib.util.spec_from_file_location("web18_tunnel_sustained_status", PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class SustainedTunnelHealthTests(unittest.TestCase):
    def test_poll_success_is_real_receipt_not_only_polling_state(self):
        base = {"schema_version": 1, "component": "control-plane",
                "status": "unknown", "state": "polling",
                "details": {"last_attempt": "2026-11-23T11:00:00Z",
                            "api_key": "sk-SENTINEL"}}
        self.assertFalse(mod.project_health(base)["poll_success"])
        self.assertTrue(mod.project_health(base)["poll_attempted"])
        base["details"]["last_success"] = "2026-11-23T11:00:06Z"
        base["status"] = "ok"
        self.assertTrue(mod.project_health(base)["poll_success"])
        self.assertNotIn("SENTINEL", repr(mod.project_health(base)))

    def test_failure_code_filtered_and_secret_never_leaks(self):
        payload = {"schema_version": 1, "component": "control-plane",
                   "status": "degraded", "state": "backoff",
                   "reason_code": "http_error", "details": {
                       "last_error": "2026-11-23T11:01:00Z",
                       "failure_category": "http_error", "http_status": 403,
                       "consecutive_failures": 4,
                       "secret_body": "sk-PRIVATE"}}
        safe = mod.project_health(payload)
        self.assertEqual(safe["http_status"], 403)
        self.assertEqual(safe["consecutive_failures"], 4)
        self.assertFalse(safe["poll_success"])
        self.assertNotIn("PRIVATE", repr(safe))
