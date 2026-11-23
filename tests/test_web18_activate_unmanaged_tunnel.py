"""Guarded WEB-18 tunnel promotion: exact config delta and health redaction."""
import importlib.util
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parent.parent / "ops/admin-scripts/web18_activate_unmanaged_tunnel.py"
spec = importlib.util.spec_from_file_location("web18_activate_unmanaged_tunnel", PATH)
promote = importlib.util.module_from_spec(spec)
spec.loader.exec_module(promote)


class TunnelConfigPromotionTests(unittest.TestCase):
    def test_exact_managed_flag_replacement_preserves_file_refs(self):
        source = (b"control_plane:\n  api_key: file:/private/secret\n"
                  b"cloudflared:\n  managed: true\n  path: /opt/fixed/cloudflared\n"
                  b"mcp:\n  extra_headers:\n    Authorization: file:/private/upstream\n")
        changed = promote.patched_config(source)
        self.assertEqual(changed, source.replace(
            b"cloudflared:\n  managed: true\n",
            b"cloudflared:\n  managed: false\n"))
        with self.assertRaises(RuntimeError):
            promote.patched_config(changed)
        with self.assertRaises(RuntimeError):
            promote.patched_config(source + b"cloudflared:\n  managed: true\n")

    def test_health_report_contains_no_credential_or_details(self):
        source = {"components": {
            "control-plane": {"state": "polling", "status": "unknown",
                              "details": {"runtime_key": "sk-DO_NOT_PRINT"}},
            "cloudflared": {"state": "disabled", "status": "disabled"},
            "mcp": {"state": "not_observed", "reason_code": "same_child_evidence_unavailable",
                    "details": {"draft": "SECRET"}},
            "unexpected": {"secret": "SECRET"}}}
        safe = promote._project_health(source)
        self.assertEqual(safe["control-plane"], {"state": "polling", "status": "unknown"})
        self.assertEqual(safe["cloudflared"], {"state": "disabled", "status": "disabled"})
        self.assertNotIn("SECRET", repr(safe))
        self.assertNotIn("DO_NOT_PRINT", repr(safe))
