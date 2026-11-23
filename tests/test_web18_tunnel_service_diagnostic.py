"""WEB-18 guard: journal diagnostics never return source contents."""
from pathlib import Path
import importlib.util
import json
import unittest

SPEC = importlib.util.spec_from_file_location(
    "web18_journal_diagnostic",
    Path(__file__).resolve().parent.parent / "ops/admin-scripts/web18_tunnel_service_diagnostic.py",
)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class TunnelServiceDiagnosticTests(unittest.TestCase):
    def test_journal_projection_is_bounded_and_never_contains_secrets(self):
        payload = "\n".join(json.dumps({"MESSAGE": message}) for message in (
            "Cloudflared error: permission denied sk-SENSITIVE",
            "Main process exited, status=1 FAILURE; URL https://private.example/path",
            "api key missing from file:/private/key",
        )).encode()
        result = module.classify_journal(payload)
        self.assertTrue(result["log_available"])
        self.assertEqual(result["message_count"], 3)
        self.assertIn("file_permission", result["categories"])
        self.assertIn("cloudflared", result["categories"])
        self.assertNotIn("SENSITIVE", repr(result))
        self.assertNotIn("private.example", repr(result))
        self.assertNotIn("/private/key", repr(result))

    def test_hostile_unbounded_output_denied(self):
        self.assertFalse(module.classify_journal(b"x"*160001)["log_available"])
        self.assertEqual(module.classify_message("Bearer secret"*4000), ())
        self.assertEqual(module.validated_systemd_properties(
            "ActiveState=inactive\nSubState=dead\n"
            "ExecMainStatus=1\nEnvironment=SECRET\n"
            "Result=exit-code\n").get("properties"),
            {"ActiveState": "inactive", "SubState": "dead",
             "ExecMainStatus": 1, "Result": "exit-code"})
