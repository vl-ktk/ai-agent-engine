"""WEB-18 readiness status projection rejects raw diagnostic data."""
import importlib.util
from pathlib import Path
import unittest

TARGET = Path(__file__).resolve().parent.parent / "ops/admin-scripts/web18_tunnel_readiness_probe.py"
spec = importlib.util.spec_from_file_location("web18_tunnel_readiness_probe", TARGET)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class TunnelReadinessProjectionTests(unittest.TestCase):
    def test_projects_only_known_component_states(self):
        raw = {"ready": False, "components": {
            "mcp": {"status": "ok", "state": "probe_ready", "reason_code": "no_error",
                    "raw_request": "PRIVATE_DRAFT"},
            "control-plane": {"status": "degraded", "state": "polling", "reason_code": "transport_hold",
                              "api_key": "sk-SENTINEL"},
            "unapproved": {"status": "ok", "secret": "sk-SENTINEL"}}}
        projected = probe.project_status(raw)
        self.assertEqual(projected, {"health_received": True, "ready": False,
            "components": {"mcp": {"status": "ok", "state": "probe_ready", "reason_code": "no_error"},
                           "control-plane": {"status": "degraded", "state": "polling",
                                             "reason_code": "transport_hold"}}})
        self.assertNotIn("PRIVATE_DRAFT", repr(projected))
        self.assertNotIn("SENTINEL", repr(projected))

    def test_rejects_freeform_status_and_raw_errors(self):
        src = {"ready": "true", "components": {
            "cloudflared": {"status": "private-key-secret", "state": "https://secret.example/x",
                            "reason_code": "Bearer secret", "log": "SECRET"} }}
        self.assertEqual(probe.project_status(src),
                         {"health_received": True, "ready": False,
                          "components": {"cloudflared": {"status": "unknown"}}})
        self.assertFalse(probe.project_status(None)["health_received"])
