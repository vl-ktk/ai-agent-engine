"""Synthetic checks for the one-tab private owner Project/Chat URL verifier."""
from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest import mock


FILE = Path(__file__).resolve().parents[1] / "ops/admin-scripts/web18_verify_owner_chat_url.py"
SPEC = importlib.util.spec_from_file_location("web18_verify_owner_chat_url", FILE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)

TEST_ID = "12345678-1234-1234-1234-123456789abc"
PROJECT = ("https://chatgpt.com" + mod.PROJECT_PREFIX
           + "/project?utm_source=chatgpt.com")
CHAT = "https://chatgpt.com" + mod.PROJECT_PREFIX + "/c/" + TEST_ID
BODY = json.dumps({"intent": "WEB18_OWNER_VERIFY_URLS",
                   "project_url": PROJECT, "chat_url": CHAT})


class OwnerChatLinkTests(unittest.TestCase):
    def validated(self, raw=BODY):
        with mock.patch.object(mod, "EXPECTED_CHAT_ID_SHA256",
                               hashlib.sha256(TEST_ID.encode()).hexdigest()):
            return mod.validate_owner_urls(raw)

    def test_only_exact_owner_project_and_private_chat(self):
        self.assertEqual(self.validated(), (PROJECT, CHAT))
        self.assertNotIn("6b042701-2388", FILE.read_text(encoding="utf-8"))
        self.assertNotIn("6b042701-2388", mod.MESSAGE_REQUEST_ID)
        self.assertEqual(len(mod.EXPECTED_CHAT_ID_SHA256), 64)

    def test_rejects_external_share_wrong_project_or_unapproved_chat(self):
        invalid = (
            {"chat_url": CHAT.replace("chatgpt.com", "chatgpt.com.evil")},
            {"chat_url": CHAT.replace(mod.PROJECT_ID, "g-p-other")},
            {"chat_url": CHAT.replace("/g/", "/share/")},
            {"chat_url": CHAT + "?utm_source=chatgpt.com"},
            {"chat_url": CHAT + "/"},
            {"chat_url": CHAT.replace(TEST_ID, "11111111-1111-1111-1111-111111111111")},
            {"project_url": PROJECT.replace("utm_source=chatgpt.com", "utm_source=else")},
            {"project_url": PROJECT.replace("https://", "http://")},
            {"project_url": PROJECT + "#fragment"},
            {"intent": "ARBITRARY_BROWSER_ACTION"},
            {"other": "extra"},
        )
        for changes in invalid:
            with self.subTest(changes=tuple(changes)):
                data=json.loads(BODY)
                data.update(changes)
                with self.assertRaisesRegex(RuntimeError, "OWNER_URL_PAYLOAD_INVALID"):
                    self.validated(json.dumps(data))
        with self.assertRaisesRegex(RuntimeError, "OWNER_URL_PAYLOAD_INVALID"):
            self.validated("bad json")

    def test_read_from_existing_private_db_query_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"tasks.sqlite"
            with sqlite3.connect(path) as db:
                db.execute("""CREATE TABLE ae_agent_messages (
                    message_id TEXT,request_id TEXT,body TEXT,sender_id TEXT,
                    recipient_id TEXT,kind TEXT,expires_at REAL,acked_at REAL)""")
                db.execute("INSERT INTO ae_agent_messages VALUES (?,?,?,?,?,?,?,?)",
                    (mod.MESSAGE_ID,mod.MESSAGE_REQUEST_ID,BODY,"gpt1","gpt2",
                     "notice",time.time()+3600,None))
            with (mock.patch.object(mod, "DB", path),
                  mock.patch.object(mod, "EXPECTED_CHAT_ID_SHA256",
                                    hashlib.sha256(TEST_ID.encode()).hexdigest())):
                self.assertEqual(mod.read_owner_urls(), (PROJECT, CHAT))
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM ae_agent_messages").fetchone()[0],1)
                db.execute("UPDATE ae_agent_messages SET acked_at=1")
            with mock.patch.object(mod, "DB", path):
                with self.assertRaisesRegex(RuntimeError, "OWNER_NOTICE_NOT_AVAILABLE"):
                    mod.read_owner_urls()

    def test_one_new_tab_and_no_original_changes(self):
        home={"id":"home-tab-1","type":"page","url":"https://chatgpt.com/"}
        project={"id":"project-tab-1","type":"page",
                 "url":PROJECT.replace("?utm_source=chatgpt.com","")}
        chat={"id":"new-tab-1","type":"page","url":CHAT}
        batches=iter([[home,project], [home,project], [home,project,chat]])
        ui=mock.Mock()
        ui.local_pages.side_effect=lambda:next(batches)
        route=mock.Mock()
        route.target_project_url.side_effect=lambda x:x==project["url"]
        def local_module(name):
            if name=="web18_verify_browser_session":return ui
            if name=="web18_live_tab_route":return route
            raise AssertionError(name)
        out=StringIO()
        with (mock.patch.object(mod,"baseline") as baseline,
              mock.patch.object(mod,"module",side_effect=local_module),
              mock.patch.object(mod,"read_owner_urls",return_value=(PROJECT,CHAT)),
              mock.patch.object(mod,"ui_ready",return_value=True),
              mock.patch.object(mod,"open_one_chat_tab",return_value="new-tab-1") as opened,
              redirect_stdout(out)):
            mod.main()
        self.assertEqual(opened.call_count,1)
        self.assertEqual(opened.call_args.args,(CHAT,))
        self.assertGreaterEqual(baseline.call_count,2)
        result=json.loads(out.getvalue().split(" ",1)[1])
        self.assertEqual(result["status"],"OWNER_PROJECT_CHAT_URL_EDITOR_VERIFIED")
        self.assertTrue(result["original_tabs_preserved"])
        self.assertTrue(result["exact_chat_url_verified"])
        self.assertTrue(result["chat_tab_opened"])
        self.assertFalse(result["browser_send"])
        self.assertFalse(result["private_links_exported"])
        self.assertNotIn(CHAT, str(result))

    def test_no_project_proof_prevents_any_tab_creation(self):
        home={"id":"home-tab-1","type":"page","url":"https://chatgpt.com/"}
        helper=mock.Mock()
        helper.local_pages.return_value=[home]
        route=mock.Mock()
        route.target_project_url.return_value=False
        def local_module(name):
            return {"web18_verify_browser_session":helper,
                    "web18_live_tab_route":route}[name]
        with (mock.patch.object(mod,"baseline"),
              mock.patch.object(mod,"module",side_effect=local_module),
              mock.patch.object(mod,"read_owner_urls",return_value=(PROJECT,CHAT)),
              mock.patch.object(mod,"open_one_chat_tab") as open_new):
            with self.assertRaisesRegex(RuntimeError,"OWNER_PROJECT_EDITOR_NOT_VERIFIED"):
                mod.main()
            open_new.assert_not_called()

    def test_preflight_refuses_bad_owner_before_browser(self):
        with mock.patch.object(mod.os,"geteuid",return_value=1000):
            with self.assertRaisesRegex(RuntimeError,"OWNER_RELEASE_PIN_HOLD"):
                mod.baseline()

    def test_one_new_tab_verifies_single_response_without_send(self):
        class Response:
            status=200
            def read(self,n):
                return json.dumps({"id":"new-tab-verified-1",
                                   "type":"page","url":CHAT}).encode()
        class Connection:
            def __init__(self):
                self.requests=[]
            def request(self,method,target):
                self.requests.append((method,target))
            def getresponse(self):
                return Response()
            def close(self):
                pass
        conn=Connection()
        with mock.patch.object(mod.http.client,"HTTPConnection",return_value=conn):
            result=mod.open_one_chat_tab(CHAT)
        self.assertEqual(result,"new-tab-verified-1")
        self.assertEqual(len(conn.requests),1)
        self.assertEqual(conn.requests[0][0],"PUT")
        self.assertIn("/json/new?",conn.requests[0][1])
        self.assertNotIn("send",conn.requests[0][1])


if __name__=="__main__":
    unittest.main()
