"""WEB-18 private log classifier returns bounded categories only."""
import importlib.util
import json
from pathlib import Path
import unittest

FILE = Path(__file__).resolve().parent.parent / "ops/admin-scripts/web18_tunnel_private_log.py"
spec = importlib.util.spec_from_file_location("web18_tunnel_private_log", FILE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class TunnelRuntimeLogTests(unittest.TestCase):
    def test_secrets_and_paths_never_leave_categorizer(self):
        lines = [
            json.dumps({"level": "error", "msg": "cloudflared failed to start",
                        "key": "sk-SENTINEL", "path": "/private/secret"}),
            json.dumps({"level": "error", "msg": "permission denied",
                        "token": "sk-SENTINEL"}),
            json.dumps({"level": "warn", "msg": "control-plane disconnected",
                        "header": "Bearer SENTINEL"}),
        ]
        result = module.categorize(lines)
        self.assertEqual(result["category_counts"],
                         {"CLOUDFLARED": 1, "FILE_ACCESS": 1,
                          "TUNNEL_CONTROL_PLANE": 1})
        self.assertEqual(result["level_counts"], {"error": 2, "warn": 1, "info": 0, "debug": 0})
        self.assertNotIn("SENTINEL", repr(result))
        self.assertNotIn("/private", repr(result))
        self.assertFalse(any(isinstance(v, list) for v in result.values()))


    def test_uppercase_slog_levels_and_exact_managed_404(self):
        rows = [
            json.dumps({"level": "ERROR", "msg": "cloudflared supervisor",
                        "error": "cloudflared: managed runtime credentials request returned HTTP 404; verify that this tunnel was created with managed Cloudflare provisioning",
                        "api_key": "sk-SENTINEL"}),
            json.dumps({"level": "INFO", "msg": "bundled cloudflared started",
                        "runtime_token": "sk-SENTINEL"}),
            json.dumps({"level": "WARN", "msg": "cloudflared output",
                        "message": "private data"}),
        ]
        result = module.categorize(rows)
        self.assertEqual(result["level_counts"], {
            "error": 1, "warn": 1, "info": 1, "debug": 0})
        self.assertEqual(result["cause_codes"], {"MANAGED_404": 1})
        self.assertEqual(result["recent_event_codes"],
                         ["CHILD_STARTED", "CHILD_STDOUT_LOGGED"])
        self.assertNotIn("SENTINEL", repr(result))
        self.assertNotIn("private data", repr(result))

    def test_tolerates_malformed_log_without_leaking_text(self):
        result = module.categorize(["garbage sk-SENTINEL", "not json"])
        self.assertEqual(result["lines_sampled"], 2)
        self.assertEqual(result["category_counts"], {})
        self.assertNotIn("SENTINEL", repr(result))
