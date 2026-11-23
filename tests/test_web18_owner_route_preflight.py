"""Synthetic checks for the read-only Netcup route-bind preflight."""
from contextlib import redirect_stdout
from io import StringIO
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

PATH = Path(__file__).resolve().parents[1] / "ops/admin-scripts/web18_owner_route_preflight.py"
SPEC = importlib.util.spec_from_file_location("web18_owner_route_preflight", PATH)
assert SPEC is not None and SPEC.loader is not None
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)

PROJECT_URL = "https://chatgpt.com/g/g-p-synthetic/project"
CHAT_URL = "https://chatgpt.com/g/g-p-synthetic/c/12345678-1234-1234-1234-123456789abc"
PAGES = [{"url": PROJECT_URL}, {"url": CHAT_URL}]


class PreflightTests(unittest.TestCase):
    def verifier(self, ready=True):
        def route_module(name):
            if name == "web18_live_tab_route":
                return SimpleNamespace(target_project_url=lambda url: url == PROJECT_URL)
            if name == "web18_verify_browser_session":
                return SimpleNamespace()
            raise AssertionError(name)
        return SimpleNamespace(module=route_module,
                               ui_ready=lambda helper, page: ready)

    def cfg(self):
        return {"allowed_hosts": ["chatgpt.com"],
                "allowed_url_prefixes": ["https://chatgpt.com/g/g-p-synthetic/"]}

    def test_exact_project_and_chat_readiness(self):
        with mock.patch.object(mod, "service_active", return_value=True):
            result = mod.evaluate(self.cfg(), (PROJECT_URL, CHAT_URL), PAGES,
                                  self.verifier())
        self.assertTrue(result["project_tab_ready"])
        self.assertTrue(result["chat_tab_ready"])
        self.assertTrue(result["chatgpt_policy_ready"])
        self.assertTrue(result["addon_active"])
        self.assertTrue(result["tunnel_active"])
        self.assertEqual(result["tab_count"], 2)

    def test_missing_chat_policy_or_editor_holds(self):
        with mock.patch.object(mod, "service_active", return_value=True):
            no_policy = mod.evaluate({"allowed_hosts": ["github.com"],
                                      "allowed_url_prefixes": ["https://github.com/"]},
                                     (PROJECT_URL, CHAT_URL), PAGES, self.verifier())
            missing_chat = mod.evaluate(self.cfg(), (PROJECT_URL, CHAT_URL),
                                        PAGES[:1], self.verifier())
            challenge = mod.evaluate(self.cfg(), (PROJECT_URL, CHAT_URL),
                                     PAGES, self.verifier(False))
        self.assertFalse(no_policy["chatgpt_policy_ready"])
        self.assertFalse(missing_chat["chat_tab_ready"])
        self.assertFalse(challenge["project_tab_ready"])

    def test_pinned_ack_private_db_and_pending_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            with sqlite3.connect(state / "tasks.sqlite") as db:
                db.execute("""CREATE TABLE ae_agent_messages (
                    message_id TEXT,request_id TEXT,body TEXT,sender_id TEXT,
                    recipient_id TEXT,kind TEXT,acked_at REAL)""")
                db.execute("INSERT INTO ae_agent_messages VALUES (?,?,?,?,?,?,?)",
                           ("msg1", "req1", "private", "gpt1", "gpt2", "notice", 12.5))
            owner = SimpleNamespace(MESSAGE_ID="msg1", MESSAGE_REQUEST_ID="req1",
                                    validate_owner_urls=lambda body:
                                    (PROJECT_URL, CHAT_URL) if body == "private"
                                    else (_ for _ in ()).throw(ValueError()))
            with (mock.patch.object(mod, "STATE", state),
                  mock.patch.object(mod, "module", return_value=owner)):
                self.assertEqual(mod.pinned_ack(), (PROJECT_URL, CHAT_URL))
                with sqlite3.connect(state / "tasks.sqlite") as db:
                    db.execute("UPDATE ae_agent_messages SET acked_at=NULL")
                with self.assertRaisesRegex(RuntimeError, "OWNER_PINNED_ACK_HOLD"):
                    mod.pinned_ack()

    def test_main_reports_only_bools_not_urls(self):
        helper = SimpleNamespace(local_pages=lambda: PAGES)
        verify = self.verifier()
        def loader(name):
            if name == "web18_verify_owner_chat_url":
                return verify
            if name == "web18_verify_browser_session":
                return helper
            raise AssertionError(name)
        output = StringIO()
        with (mock.patch.object(mod, "baseline"),
              mock.patch.object(mod, "pinned_ack", return_value=(PROJECT_URL, CHAT_URL)),
              mock.patch.object(mod, "owner_config", return_value=self.cfg()),
              mock.patch.object(mod, "module", side_effect=loader),
              mock.patch.object(mod, "service_active", return_value=True),
              redirect_stdout(output)):
            result = mod.main()
        self.assertEqual(result["status"], "OWNER_ROUTE_BIND_PREFLIGHT_PASS")
        self.assertNotIn(CHAT_URL, output.getvalue())
        self.assertNotIn(PROJECT_URL, output.getvalue())
        self.assertFalse(result["services_changed"])
        self.assertFalse(result["browser_send"])

if __name__ == "__main__":
    unittest.main()
