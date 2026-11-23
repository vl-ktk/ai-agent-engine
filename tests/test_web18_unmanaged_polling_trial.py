"""Offline safety checks for isolated unmanaged tunnel trial."""
from pathlib import Path
import importlib.util
import unittest

PATH = Path(__file__).resolve().parent.parent / "ops/admin-scripts/web18_unmanaged_polling_trial.py"
spec = importlib.util.spec_from_file_location("web18_unmanaged_polling_trial", PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class UnmanagedPollingTrialTests(unittest.TestCase):
    def test_only_specific_config_deltas_are_permitted(self):
        source = ("control_plane:\n  api_key: file:/private/key\n"
                  "health:\n  listen_addr: 127.0.0.1:9382\n"
                  "log:\n  file: /var/lib/ai-agent-engine/web18-mcp/tunnel/runtime.ndjson\n"
                  "cloudflared:\n  managed: true\n  path: /opt/fixed/cloudflared\n"
                  "mcp:\n  server_urls:\n    - channel: main\n")
        changed = module.private_trial_config(source, Path("/private/test"), 19383)
        self.assertIn("  managed: false", changed)
        self.assertIn("  listen_addr: 127.0.0.1:19383", changed)
        self.assertIn("  file: /private/test/runtime.ndjson", changed)
        self.assertIn("  api_key: file:/private/key", changed)
        self.assertEqual(changed.count("  managed: false"), 1)
        self.assertEqual(changed.count("    - channel: main"), 1)
        with self.assertRaises(RuntimeError):
            module.private_trial_config(changed, Path("/private/again"), 19384)

    def test_component_details_are_reduced_to_enum_fields(self):
        source = {"components": {
            "mcp": {"status": "ok", "state": "discovered",
                    "details": {"Authorization": "Bearer sk-SECRET"}},
            "control-plane": {"status": "degraded", "state": "poll_error",
                              "reason_code": "network_error",
                              "auth": "sk-SECRET"},
            "other": {"status": "ok", "secret": "sk-SECRET"}}}
        result = module.sanitized_health(source)
        self.assertEqual(result, {
            "mcp": {"status": "ok", "state": "discovered"},
            "control-plane": {"status": "degraded", "state": "poll_error",
                              "reason_code": "network_error"}})
        self.assertNotIn("SECRET", repr(result))
