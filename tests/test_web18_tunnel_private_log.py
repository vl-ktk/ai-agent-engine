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
        self.assertEqual(result["level_counts"], {"error": 2, "warn": 1, "info": 0})
        self.assertNotIn("SENTINEL", repr(result))
        self.assertNotIn("/private", repr(result))
        self.assertFalse(any(isinstance(v, list) for v in result.values()))

    def test_cloudflared_start_exit_failure_classified_independently(self):
        lines = [
            json.dumps({"severity": "INFO", "message": "starting cloudflared"}),
            json.dumps({"level": "WARNING", "message": "cloudflared exited unexpectedly"}),
            json.dumps({"lvl": "ERROR", "message": "failed to start cloudflared",
                        "config": "/super/private", "key": "sk-SENTINEL"}),
        ]
        result = module.categorize(lines)
        self.assertEqual(result["cloudflared_event_counts"],
                         {"failure": 1, "exit": 1, "start": 1, "other": 0})
        self.assertEqual(result["level_counts"], {"error": 1, "warn": 1, "info": 1})
        self.assertEqual(result["recognized_level_fields"], 3)
        self.assertNotIn("SENTINEL", repr(result))
        self.assertNotIn("/super/private", repr(result))

    def test_fixed_official_cloudflared_causes_are_token_free(self):
        lines = [
            json.dumps({"level": "ERROR", "error":
                        "cloudflared: managed runtime credentials request returned HTTP 404; "
                        "verify Cloudflare provisioning. sk-SENSITIVE_KEY"}),
            json.dumps({"level": "error", "error":
                        "cloudflared: start bundled executable: access denied /private/path"}),
            json.dumps({"level": "error", "error":
                        "cloudflared: readiness did not succeed before timeout: context deadline exceeded"}),
            json.dumps({"level": "error", "error":
                        "cloudflared: fetch managed runtime credentials failed"}),
        ]
        result = module.categorize(lines)
        self.assertEqual(result["precise_supervisor_error_codes"], {
            "MANAGED_RUNTIME_HTTP_404": 1,
            "COMPANION_EXEC_FAILED": 1,
            "COMPANION_READINESS_TIMEOUT": 1,
            "MANAGED_RUNTIME_FETCH_FAILED": 1,
        })
        self.assertNotIn("SENSITIVE_KEY", repr(result))
        self.assertNotIn("/private/path", repr(result))

    def test_tolerates_malformed_log_without_leaking_text(self):
        result = module.categorize(["garbage sk-SENTINEL", "not json"])
        self.assertEqual(result["lines_sampled"], 2)
        self.assertEqual(result["category_counts"], {})
        self.assertNotIn("SENTINEL", repr(result))
