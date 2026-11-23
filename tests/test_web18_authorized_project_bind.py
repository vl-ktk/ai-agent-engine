"""Owner-authorized exact ChatGPT Project policy and readback: offline tests."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

LINUX = sys.platform.startswith("linux")
if LINUX:
    FILE = (Path(__file__).resolve().parents[1] /
            "ops/admin-scripts/web18_authorized_project_bind.py")
    SPEC = importlib.util.spec_from_file_location(
        "web18_authorized_project_bind", FILE)
    assert SPEC is not None and SPEC.loader is not None
    mod = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(mod)


@unittest.skipUnless(LINUX, "Linux owner-admin runtime")
class OwnerProjectBindTests(unittest.TestCase):
    def cfg(self, state):
        return {
            "database": str(state / "tasks.sqlite"),
            "workspaces": str(state / "workspaces"),
            "browser_leases": str(state / "browser-leases"),
            "owner_id": "vl-ktk", "project_id": "ai-agent-engine",
            "worker_id": "web18-browser",
            "allowed_hosts": ["example.com", "www.iana.org", "github.com"],
            "allowed_url_prefixes": [
                "https://example.com/",
                "https://www.iana.org/help/example-domains",
                "https://www.iana.org/domains/example",
                "https://github.com/vl-ktk/ai-agent-engine",
            ],
            "cdp_endpoint": "http://127.0.0.1:9222",
            "port": 9381, "grant_seconds": 3600,
        }

    def test_only_one_exact_project_origin_prefix_added(self):
        conf = self.cfg(Path("/var/lib/ai-agent-engine/web18-mcp"))
        initial = json.dumps(conf, sort_keys=True)
        chat = mod.PROJECT_PREFIX + "c/12345678-1234-1234-1234-123456789abc"
        output = mod.scoped_config(conf, chat)
        self.assertEqual(output["allowed_hosts"][:-1], conf["allowed_hosts"])
        self.assertEqual(output["allowed_url_prefixes"][:-1],
                         conf["allowed_url_prefixes"])
        self.assertEqual(output["allowed_hosts"][-1], "chatgpt.com")
        self.assertEqual(output["allowed_url_prefixes"][-1],
                         mod.PROJECT_PREFIX)
        self.assertNotIn("https://chatgpt.com/", output["allowed_url_prefixes"])
        self.assertEqual(json.dumps(conf, sort_keys=True), initial)

    def test_no_root_or_foreign_chat_scope(self):
        conf = self.cfg(Path("/var/lib/ai-agent-engine/web18-mcp"))
        for bad in (
            "https://chatgpt.com/",
            "https://chatgpt.com/c/12345678-1234-1234-1234-123456789abc",
            "https://chatgpt.com/g/g-p-other/c/abc",
            "https://evil.example/g/" + mod.PROJECT_SLUG + "/c/abc",
        ):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(RuntimeError, "OWNER_URL_SCOPE_HOLD"):
                    mod.scoped_config(conf, bad)

    def test_private_config_requires_exact_identity_and_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            cfg = self.cfg(state)
            path = state / "config.json"
            path.write_text(json.dumps(cfg), encoding="utf-8")
            path.chmod(0o600)
            account = SimpleNamespace(pw_uid=os.geteuid(), pw_gid=os.getegid())
            with (mock.patch.object(mod, "CONFIG", path),
                  mock.patch.object(mod, "STATE", state),
                  mock.patch.object(mod.pwd, "getpwnam", return_value=account)):
                data, parsed, owner = mod.private_config()
                self.assertEqual(parsed, cfg)
                self.assertEqual(owner, account)
                self.assertEqual(json.loads(data), cfg)
                path.chmod(0o644)
                with self.assertRaisesRegex(RuntimeError,
                                            "OWNER_PRIVATE_CONFIG_HOLD"):
                    mod.private_config()

    def test_db_readback_exact_chat_and_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            url = mod.PROJECT_PREFIX + "c/12345678-1234-1234-1234-123456789abc"
            with sqlite3.connect(state / "tasks.sqlite") as db:
                db.execute("""CREATE TABLE ae_chatgpt_routes
                    (owner_id TEXT, project_id TEXT, agent_id TEXT,
                     chatgpt_project_id TEXT, direct_url TEXT, revision INTEGER)""")
                db.execute("INSERT INTO ae_chatgpt_routes VALUES (?,?,?,?,?,?)",
                           ("vl-ktk", "ai-agent-engine", "gpt1",
                            mod.PROJECT_ID, url, 1))
            with mock.patch.object(mod, "STATE", state):
                self.assertTrue(mod.routes_verified(url))
                self.assertFalse(mod.routes_verified(url + "-wrong"))
                with sqlite3.connect(state / "tasks.sqlite") as db:
                    db.execute("""INSERT INTO ae_chatgpt_routes
                        VALUES (?,?,?,?,?,?)""",
                        ("vl-ktk", "ai-agent-engine", "gpt2",
                         mod.PROJECT_ID, url, 1))
                self.assertFalse(mod.routes_verified(url))

    def test_binder_is_not_an_mcp_send_and_uses_existing_writer(self):
        self.assertIn("bind_private_owner_project_chat", mod.ONE_SHOT_BIND)
        self.assertIn("SQLiteTaskStore(config[\"database\"])", mod.ONE_SHOT_BIND)
        self.assertNotIn("message_send(", mod.ONE_SHOT_BIND)
        self.assertNotIn("browser_click(", mod.ONE_SHOT_BIND)
        self.assertNotIn("browser_fill(", mod.ONE_SHOT_BIND)
        self.assertNotIn("browser_press(", mod.ONE_SHOT_BIND)
        self.assertIn("status", mod.MCP_PROBE)
        self.assertNotIn("message_send(", mod.MCP_PROBE)


if __name__ == "__main__":
    unittest.main()
