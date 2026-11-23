"""WEB-18 direct HTTPS polling configuration recovery is exact and redacted."""
import importlib.util
from pathlib import Path
import unittest

FILE = Path(__file__).resolve().parent.parent / "ops/admin-scripts/web18_direct_poll_recovery.py"
spec = importlib.util.spec_from_file_location("web18_direct_poll_recovery", FILE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Web18DirectPollTests(unittest.TestCase):
    def baseline_config(self):
        return ("config_version: 1\ncontrol_plane:\n"
                + "  tunnel_id: " + module.TUNNEL + "\n"
                + "  api_key: file:" + str(module.WORK / "runtime-key") + "\n"
                + module.EXPECTED_LINE +
                "mcp:\n  server_urls:\n    - channel: main\n"
                "      url: http://127.0.0.1:9381/mcp\n"
                "  extra_headers:\n    Authorization: "
                "file:/var/lib/ai-agent-engine/web18-mcp/upstream-authorization\n")

    def test_rewrite_only_companion_flag_no_bearer_or_endpoint_change(self):
        old = self.baseline_config()
        result = module.rewrite_config(old)
        self.assertEqual(result, old.replace(module.EXPECTED_LINE, module.DIRECT_LINE))
        self.assertEqual(result.count("managed: false"), 1)
        self.assertIn("tunnel_id: " + module.TUNNEL, result)
        self.assertIn("Authorization: file:", result)

    def test_rewrite_refuses_duplicate_and_already_patched_configs(self):
        old = self.baseline_config()
        for bad in (old + module.EXPECTED_LINE,
                    old.replace(module.EXPECTED_LINE, module.DIRECT_LINE),
                    old.replace(module.TUNNEL, "tunnel_foreign"),
                    old.replace("Authorization: file:", "Authorization: Bearer ")):
            with self.subTest(bad_type=bad[:25]):
                with self.assertRaises(RuntimeError):
                    module.rewrite_config(bad)

    def test_health_projection_drops_token_page_url_and_unknown_fields(self):
        obj = {"ready": True, "components": {
            "control-plane": {"status": "ok", "state": "polling", "reason_code": "none",
                              "api_key": "sk-SENTINEL", "url": "https://secret.example"},
            "mcp": {"status": "ok", "state": "probe_ready", "page": "SECRET_PAGE"},
            "untrusted": {"status": "ok", "password": "SECRET"}}}
        result = module.health_projection(obj)
        self.assertEqual(result, {"received": True, "ready": True,
            "components": {
                "control-plane": {"status": "ok", "state": "polling", "reason_code": "none"},
                "mcp": {"status": "ok", "state": "probe_ready"}}})
        self.assertNotIn("SENTINEL", repr(result))
        self.assertNotIn("SECRET", repr(result))
