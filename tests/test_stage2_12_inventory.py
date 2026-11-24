"""Host inventory validation, without Netcup, credentials or process changes."""
import os
from pathlib import Path
import runpy
import stat
import unittest
from types import SimpleNamespace
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "ops/admin-scripts/stage2_12_readonly_inventory.py"
SHA = "a" * 40
ADDON = "b" * 40


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.fn = runpy.run_path(str(SCRIPT))["inspect"]
        self.scope = self.fn.__globals__
        self.config = SimpleNamespace(
            lstat=lambda: SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_nlink=1, st_size=200),
            read_text=lambda **kw: '{"owner_id":"vl-ktk","project_id":"ai-agent-engine","worker_id":"web18-browser","secret":"do-not-export"}',
            __str__=lambda: "unused")
        self.original_config = self.scope["CONFIG"]

    def call(self, targets=None, status=None, argv=None, root=0):
        config = self.config
        # Keep the real fixed path; only mock its filesystem operations.
        with patch.dict(os.environ, {"AE_EXPECTED_CURRENT": SHA, "AE_REQUEST_ID": "c" * 32}), \
             patch.dict(self.scope, {"tunnel_summary": lambda: {"private_config_readable": False}}), \
             patch("os.geteuid", return_value=root, create=True), \
             patch("os.readlink", side_effect=targets or ["releases/"+SHA, "releases/"+ADDON]*2), \
             patch("subprocess.run", return_value=SimpleNamespace(stdout=status or "ActiveState=active\nMainPID=123\nUser=ae-runtime\n")) as command, \
             patch.object(Path, "lstat", side_effect=config.lstat), \
             patch.object(Path, "read_text", side_effect=config.read_text), \
             patch.object(Path, "read_bytes", return_value=argv or (
                 b"python\0-I\0-m\0ai_agent_engine.browser_runtime\0--config\0"
                 + str(self.original_config).encode() + b"\0--token-file\0private\0")):
            result = self.fn()
            self.assertEqual(command.call_count, 1)
            return result

    def test_sanitized_inventory(self):
        result = self.call()
        self.assertEqual(result["addon_sha"], ADDON)
        self.assertTrue(result["configured_scope_matches"])
        self.assertTrue(result["process_config_argument_matches"])
        self.assertNotIn("do-not-export", repr(result))
        self.assertFalse(result["runtime_changed"])

    def test_release_drift_holds(self):
        with self.assertRaisesRegex(RuntimeError, "RELEASE_CHANGED"):
            self.call(targets=["releases/"+SHA, "releases/"+ADDON, "releases/"+SHA, "releases/"+SHA])

    def test_wrong_process_not_attested(self):
        self.assertFalse(self.call(argv=b"python\0other\0")["process_config_argument_matches"])

    def test_foreign_scope_not_attested(self):
        self.config.read_text = lambda **kw: '{"owner_id":"other"}'
        self.assertFalse(self.call()["configured_scope_matches"])

    def test_insecure_metadata_does_not_read_config(self):
        self.config.lstat = lambda: SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_nlink=1, st_size=200)
        self.config.read_text = lambda **kw: self.fail("unsafe config read")
        result = self.call()
        self.assertFalse(result["private_config_metadata"])
        self.assertFalse(result["configured_scope_matches"])

    def test_nonowner_holds(self):
        with self.assertRaisesRegex(RuntimeError, "OWNER_ADMIN"):
            self.call(root=1)

    def test_tunnel_shape_only_known_lines_no_credentials(self):
        classify = self.scope['classify_tunnel_config']
        source = ('mcp:\n  server_urls:\n    - channel: main\n'
                  '      url: http://127.0.0.1:9381/mcp\n  extra_headers:\n'
                  '    Authorization: file:/var/lib/ai-agent-engine/web18-mcp/upstream-authorization\n'
                  'api_key: private-value-must-not-export\n')
        result = classify(source)
        self.assertTrue(result['known_main_channel_only'])
        self.assertTrue(result['known_static_owner_header_line'])
        self.assertNotIn('private-value', repr(result))
        self.assertNotIn('9381', repr(result))
        self.assertFalse(classify(source+'    - channel: another\n')['known_main_channel_only'])
        self.assertFalse(classify('Authorization: secret\n')['known_static_owner_header_line'])


if __name__ == "__main__":
    unittest.main()
